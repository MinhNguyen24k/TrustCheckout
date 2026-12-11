"""Customer Journey pure-function tests (Phase 7, Workflow 6).

Sessionization, ordered-funnel counting, rates, drop-offs and medians
are tested directly on in-memory Event objects — no HTTP, no database
— so the exact arithmetic is pinned here and the API tests only have
to prove the wiring (auth, scope, filters).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from app.models.data import Event
from app.services.journey_service import (
    activity_counts,
    compute_funnel,
    sessionize,
)


def _ev(case: str, activity: str, ts: str, event_id: str | None = None) -> Event:
    return Event(
        organization_id=uuid.uuid4(),
        dataset_id=uuid.uuid4(),
        website_id=uuid.uuid4(),
        event_id=event_id or f"{case}-{activity}-{ts}",
        case_id=case,
        activity=activity,
        timestamp=datetime.fromisoformat(ts.replace("Z", "+00:00")),
    )


def _at(hour: int, minute: int = 0) -> str:
    return f"2026-11-02T{hour:02d}:{minute:02d}:00Z"


def test_sessionize_splits_on_timeout_and_indexes_sessions():
    events = [
        _ev("s1", "Product Viewed", _at(10, 0)),
        _ev("s1", "Added to Cart", _at(10, 5)),
        _ev("s1", "Product Viewed", _at(12, 0)),
        _ev("s1", "Added to Cart", _at(12, 5)),
    ]
    sessions = sessionize(events, 30)
    assert len(sessions) == 2
    assert sessions[0].session_index == 0
    assert sessions[0].event_count == 2
    assert sessions[1].session_index == 1
    assert sessions[1].event_count == 2
    assert sessions[1].started_at == datetime(2026, 11, 2, 12, 0, tzinfo=UTC)


def test_sessionize_gap_exactly_equal_to_timeout_stays_in_session():
    # The rule is "gap exceeds the timeout splits"; a gap of exactly
    # 30 minutes with a 30-minute timeout is still one session.
    events = [_ev("s1", "Product Viewed", _at(10, 0)), _ev("s1", "Added to Cart", _at(10, 30))]
    sessions = sessionize(events, 30)
    assert len(sessions) == 1
    assert sessions[0].event_count == 2


def test_sessionize_never_spans_cases():
    events = [
        _ev("a", "Product Viewed", _at(10, 0)),
        _ev("b", "Product Viewed", _at(10, 1)),
        _ev("a", "Added to Cart", _at(10, 2)),
    ]
    sessions = sessionize(events, 30)
    assert len(sessions) == 2
    assert {s.case_id for s in sessions} == {"a", "b"}


def _ten_case_events() -> list[Event]:
    """The 10-case funnel used by the API tests too: reached counts
    Product Viewed 10, Added to Cart 8, Checkout Started 6,
    Payment Initiated 4, Order Completed 2."""
    plan = {
        "c01": [
            ("Product Viewed", 10, 0),
            ("Added to Cart", 10, 2),
            ("Checkout Started", 10, 5),
            ("Payment Initiated", 10, 7),
            ("Order Completed", 10, 10),
        ],
        "c02": [
            ("Product Viewed", 11, 0),
            ("Added to Cart", 11, 1),
            ("Checkout Started", 11, 3),
            ("Payment Initiated", 11, 4),
        ],
        "c03": [("Product Viewed", 12, 0), ("Added to Cart", 12, 3), ("Checkout Started", 12, 4)],
        "c04": [("Product Viewed", 13, 0), ("Added to Cart", 13, 5)],
        "c05": [("Product Viewed", 14, 0)],
        "c06": [
            ("Product Viewed", 15, 0),
            ("Added to Cart", 15, 2),
            ("Checkout Started", 15, 5),
            ("Payment Initiated", 15, 7),
            ("Order Completed", 15, 8),
        ],
        "c07": [("Product Viewed", 16, 0), ("Added to Cart", 16, 1), ("Checkout Started", 16, 3)],
        "c08": [("Product Viewed", 17, 0), ("Added to Cart", 17, 4)],
        "c09": [("Product Viewed", 18, 0)],
        "c10": [
            ("Product Viewed", 19, 0),
            ("Added to Cart", 19, 3),
            ("Checkout Started", 19, 4),
            ("Payment Initiated", 19, 5),
        ],
    }
    return [
        _ev(case, activity, _at(hour, minute), event_id=f"{case}-{i}")
        for case, steps in plan.items()
        for i, (activity, hour, minute) in enumerate(steps)
    ]


def test_funnel_exact_counts_rates_and_dropoffs():
    funnel = compute_funnel(sessionize(_ten_case_events(), 30))
    assert funnel["total_sessions"] == 10
    reached = [s["sessions_reached"] for s in funnel["steps"]]
    assert reached == [10, 8, 6, 4, 2]
    steps = funnel["steps"]
    # Step 1 has no previous step: no step conversion, overall = 1.0.
    assert steps[0]["conversion_from_previous"] is None
    assert steps[0]["dropoff_sessions"] is None
    assert steps[0]["overall_conversion"] == 1.0
    assert steps[1]["conversion_from_previous"] == 0.8
    assert steps[2]["conversion_from_previous"] == 0.75
    assert steps[3]["conversion_from_previous"] == 4 / 6
    assert steps[4]["conversion_from_previous"] == 0.5
    assert steps[4]["overall_conversion"] == 0.2
    assert [s["dropoff_sessions"] for s in steps[1:]] == [2, 2, 2, 2]
    assert steps[1]["dropoff_rate"] == 0.2
    assert steps[4]["dropoff_rate"] == 0.5


def test_funnel_median_times_and_checkout_duration():
    funnel = compute_funnel(sessionize(_ten_case_events(), 30))
    medians = [t["median_seconds"] for t in funnel["time_between_steps"]]
    assert medians == [150.0, 120.0, 90.0, 120.0]
    assert funnel["durations"]["median_session_duration_seconds"] == 270.0
    assert funnel["durations"]["median_checkout_duration_seconds"] == 240.0


def test_funnel_top_abandonment_is_earliest_on_a_tie():
    # Every step loses exactly 2 sessions, so the earliest step wins.
    funnel = compute_funnel(sessionize(_ten_case_events(), 30))
    assert funnel["abandonment"]["top_abandonment_step"] == "Added to Cart"
    assert funnel["abandonment"]["steps"][0]["sessions_abandoned"] == 2
    assert funnel["abandonment"]["steps"][0]["abandonment_rate"] == 0.2


def test_funnel_empty_scope_has_zeros_and_null_rates():
    funnel = compute_funnel([])
    assert funnel["total_sessions"] == 0
    assert [s["sessions_reached"] for s in funnel["steps"]] == [0, 0, 0, 0, 0]
    assert all(s["conversion_from_previous"] is None for s in funnel["steps"])
    assert all(s["overall_conversion"] is None for s in funnel["steps"])
    assert all(t["median_seconds"] is None for t in funnel["time_between_steps"])
    assert funnel["abandonment"]["top_abandonment_step"] is None
    assert funnel["durations"]["median_session_duration_seconds"] is None
    assert funnel["durations"]["median_checkout_duration_seconds"] is None


def test_funnel_jump_straight_to_order_counts_only_first_step():
    events = [
        _ev("j1", "Product Viewed", _at(10, 0)),
        _ev("j1", "Order Completed", _at(10, 5)),
    ]
    sessions = sessionize(events, 30)
    funnel = compute_funnel(sessions)
    assert [s["sessions_reached"] for s in funnel["steps"]] == [1, 0, 0, 0, 0]
    # Unordered counts still show the order happened — the funnel
    # deliberately does not, because the steps were skipped.
    counts = activity_counts(events, sessions)
    assert counts["Order Completed"] == {"sessions": 1, "events": 1}


def test_funnel_step_before_its_predecessor_does_not_count():
    # Order Completed at 10:00, before Product Viewed at 10:05: the
    # session reaches Product Viewed and Added to Cart, then stops —
    # the early Order Completed cannot count for step 5.
    events = [
        _ev("o1", "Order Completed", _at(10, 0)),
        _ev("o1", "Product Viewed", _at(10, 5)),
        _ev("o1", "Added to Cart", _at(10, 6)),
    ]
    sessions = sessionize(events, 30)
    assert sessions[0].funnel_steps_reached() == 2
    funnel = compute_funnel(sessions)
    assert [s["sessions_reached"] for s in funnel["steps"]] == [1, 1, 0, 0, 0]


def test_funnel_duplicate_step_events_count_once_per_session():
    events = [
        _ev("d1", "Product Viewed", _at(10, 0), "e1"),
        _ev("d1", "Product Viewed", _at(10, 1), "e2"),
        _ev("d1", "Added to Cart", _at(10, 2), "e3"),
        _ev("d1", "Added to Cart", _at(10, 3), "e4"),
    ]
    sessions = sessionize(events, 30)
    funnel = compute_funnel(sessions)
    assert [s["sessions_reached"] for s in funnel["steps"]] == [1, 1, 0, 0, 0]
    counts = activity_counts(events, sessions)
    assert counts["Product Viewed"] == {"sessions": 1, "events": 2}


def test_median_session_ignores_majority_single_event_sessions():
    # Batch 26.77 live case: most sessions are one isolated lifecycle
    # event, which used to drag the median to 0 seconds.
    events = [_ev(f"lone{i}", "Order Shipped", _at(10, i)) for i in range(7)]
    events += [
        _ev("a", "Product Viewed", _at(10, 0)),
        _ev("a", "Added to Cart", _at(10, 5)),
        _ev("b", "Product Viewed", _at(11, 0)),
        _ev("b", "Added to Cart", _at(11, 10)),
        _ev("c", "Product Viewed", _at(12, 0)),
        _ev("c", "Added to Cart", _at(12, 20)),
    ]
    funnel = compute_funnel(sessionize(events, 30))
    assert funnel["total_sessions"] == 10
    assert funnel["durations"]["median_session_duration_seconds"] == 600.0
    assert funnel["durations"]["measured_sessions"] == 3
    assert funnel["durations"]["single_event_sessions"] == 7
    # Funnel and conversion still count every session.
    assert [s["sessions_reached"] for s in funnel["steps"]] == [3, 3, 0, 0, 0]
    assert funnel["steps"][0]["overall_conversion"] == 0.3


def test_median_session_null_when_every_session_is_single_event():
    events = [_ev(f"lone{i}", "Product Viewed", _at(10, i)) for i in range(4)]
    funnel = compute_funnel(sessionize(events, 30))
    assert funnel["durations"]["median_session_duration_seconds"] is None
    assert funnel["durations"]["measured_sessions"] == 0
    assert funnel["durations"]["single_event_sessions"] == 4
