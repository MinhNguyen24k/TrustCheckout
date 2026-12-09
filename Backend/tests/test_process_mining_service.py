"""Process Mining pure-function tests (Phase 8, Workflow 7).

DFG, variants, bottlenecks and conformance are tested directly on
in-memory Event objects — no HTTP, no database — so the exact
arithmetic is pinned here and the API tests only have to prove the
wiring (auth, scope, filters). The 4-case log below is the small log
used to probe PM4Py: a perfect funnel, a jump straight to Order
Completed, an out-of-order case, and a case with a repeated first
step (self-loop).
"""

from __future__ import annotations

import uuid
from datetime import datetime

import pytest

from app.models.data import Event
from app.services.process_mining_service import (
    analyse_bottlenecks,
    build_traces,
    check_conformance,
    discover_dfg,
    discover_variants,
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


def _four_case_events() -> list[Event]:
    return [
        _ev("c1", "Product Viewed", _at(10, 0)),
        _ev("c1", "Added to Cart", _at(10, 2)),
        _ev("c1", "Checkout Started", _at(10, 5)),
        _ev("c1", "Payment Initiated", _at(10, 7)),
        _ev("c1", "Order Completed", _at(10, 10)),
        _ev("c2", "Product Viewed", _at(11, 0)),
        _ev("c2", "Order Completed", _at(11, 20)),
        _ev("c3", "Product Viewed", _at(12, 0)),
        _ev("c3", "Checkout Started", _at(12, 3)),
        _ev("c3", "Added to Cart", _at(12, 4)),
        _ev("c4", "Product Viewed", _at(13, 0)),
        _ev("c4", "Product Viewed", _at(13, 1)),
        _ev("c4", "Added to Cart", _at(13, 2)),
    ]


def _traces():
    return build_traces(_four_case_events(), None)


def test_build_traces_groups_by_case_without_timeout():
    traces = _traces()
    assert len(traces) == 4
    assert [t.case_id for t in traces] == ["c1", "c2", "c3", "c4"]
    assert [t.event_count for t in traces] == [5, 2, 3, 3]
    assert traces[0].activities == [
        "Product Viewed",
        "Added to Cart",
        "Checkout Started",
        "Payment Initiated",
        "Order Completed",
    ]


def test_build_traces_splits_on_timeout_like_phase7():
    events = [
        _ev("s1", "Product Viewed", _at(10, 0)),
        _ev("s1", "Added to Cart", _at(10, 5)),
        _ev("s1", "Product Viewed", _at(12, 0)),
    ]
    traces = build_traces(events, 30)
    assert len(traces) == 2
    assert traces[0].trace_key == "s1"
    assert traces[1].trace_key == "s1#1"
    assert traces[1].event_count == 1
    # No timeout: the same case stays one trace, however long it spans.
    assert len(build_traces(events, None)) == 1


def test_dfg_exact_edges_start_end_and_self_loop():
    dfg = discover_dfg(_traces())
    edges = {(e["from_activity"], e["to_activity"]): e["count"] for e in dfg["edges"]}
    assert edges == {
        ("Product Viewed", "Added to Cart"): 2,
        ("Added to Cart", "Checkout Started"): 1,
        ("Checkout Started", "Payment Initiated"): 1,
        ("Payment Initiated", "Order Completed"): 1,
        ("Product Viewed", "Order Completed"): 1,
        ("Product Viewed", "Checkout Started"): 1,
        ("Checkout Started", "Added to Cart"): 1,
        ("Product Viewed", "Product Viewed"): 1,  # consecutive duplicate: self-loop
    }
    assert dfg["start_activities"] == [{"activity": "Product Viewed", "traces": 4}]
    end = {e["activity"]: e["traces"] for e in dfg["end_activities"]}
    assert end == {"Order Completed": 2, "Added to Cart": 2}
    activities = {a["activity"]: a for a in dfg["activities"]}
    assert activities["Product Viewed"] == {
        "activity": "Product Viewed",
        "events": 5,
        "traces": 4,
        "start_traces": 4,
        "end_traces": 0,
    }
    assert activities["Order Completed"]["events"] == 2
    assert activities["Order Completed"]["traces"] == 2


def test_variants_exact_sequences_and_counts():
    variants = discover_variants(_traces())
    assert len(variants) == 4
    by_sequence = {tuple(v["activities"]): v for v in variants}
    assert (
        by_sequence[
            (
                "Product Viewed",
                "Added to Cart",
                "Checkout Started",
                "Payment Initiated",
                "Order Completed",
            )
        ]["trace_count"]
        == 1
    )
    assert by_sequence[("Product Viewed", "Order Completed")]["trace_keys"] == ["c2"]
    assert by_sequence[("Product Viewed", "Checkout Started", "Added to Cart")]["trace_count"] == 1
    # The repeated first step is part of the variant, not deduplicated.
    assert by_sequence[("Product Viewed", "Product Viewed", "Added to Cart")]["trace_keys"] == [
        "c4"
    ]
    assert all(v["percentage"] == pytest.approx(0.25) for v in variants)


def test_bottlenecks_median_mean_and_ranking():
    bottlenecks = analyse_bottlenecks(_traces())
    assert bottlenecks["total_transitions"] == 9
    ranked = [(t["from_activity"], t["to_activity"]) for t in bottlenecks["transitions"]]
    # Slowest first: the 20-minute jump PV → OC, then the three
    # 180-second transitions in alphabetical tie-break order, then
    # the 120-second CS → PI, the 90-second PV → AC (median of 120
    # and 60), then the 60-second transitions.
    assert ranked == [
        ("Product Viewed", "Order Completed"),
        ("Added to Cart", "Checkout Started"),
        ("Payment Initiated", "Order Completed"),
        ("Product Viewed", "Checkout Started"),
        ("Checkout Started", "Payment Initiated"),
        ("Product Viewed", "Added to Cart"),
        ("Checkout Started", "Added to Cart"),
        ("Product Viewed", "Product Viewed"),
    ]
    assert bottlenecks["slowest_transition"]["median_seconds"] == 1200.0
    pv_ac = next(
        t
        for t in bottlenecks["transitions"]
        if (t["from_activity"], t["to_activity"]) == ("Product Viewed", "Added to Cart")
    )
    assert pv_ac == {
        "from_activity": "Product Viewed",
        "to_activity": "Added to Cart",
        "count": 2,
        "median_seconds": 90.0,  # gaps 120s (c1) and 60s (c4)
        "mean_seconds": 90.0,
        "min_seconds": 60.0,
        "max_seconds": 120.0,
        "total_seconds": 180.0,
        "share_of_total_wait": 180.0 / 2160.0,
    }
    pv_pv = next(
        t
        for t in bottlenecks["transitions"]
        if (t["from_activity"], t["to_activity"]) == ("Product Viewed", "Product Viewed")
    )
    assert pv_pv["count"] == 1 and pv_pv["median_seconds"] == 60.0


def test_conformance_perfect_jump_out_of_order_and_repeated():
    conformance = check_conformance(_traces())
    assert conformance["total_cases"] == 4
    assert conformance["conforming_cases"] == 1
    assert conformance["non_conforming_cases"] == 3
    # Overall fitness is the mean of the per-case token-replay fitness.
    assert conformance["overall_fitness"] == pytest.approx((1.0 + 2 / 3 + 0.5 + 0.5) / 4)
    by_case = {c["case_id"]: c for c in conformance["cases"]}
    assert by_case["c1"]["fitness"] == 1.0
    assert by_case["c1"]["conforming"] is True
    assert by_case["c1"]["deviations"] == []
    # Jump straight to Order Completed: fitness 2/3, three missing steps.
    assert by_case["c2"]["fitness"] == pytest.approx(2 / 3)
    assert [d["activity"] for d in by_case["c2"]["deviations"]] == [
        "Added to Cart",
        "Checkout Started",
        "Payment Initiated",
    ]
    assert all(d["type"] == "missing_step" for d in by_case["c2"]["deviations"])
    # Out-of-order: Checkout Started jumped ahead of Added to Cart.
    assert by_case["c3"]["fitness"] == pytest.approx(0.5)
    types = {(d["type"], d["activity"]) for d in by_case["c3"]["deviations"]}
    assert ("out_of_order", "Checkout Started") in types
    assert ("missing_step", "Payment Initiated") in types
    assert ("missing_step", "Order Completed") in types
    # Repeated first step: a deviation, not a conforming trace.
    assert by_case["c4"]["fitness"] == pytest.approx(0.5)
    assert ("repeated_activity", "Product Viewed") in {
        (d["type"], d["activity"]) for d in by_case["c4"]["deviations"]
    }
    assert [c["case_id"] for c in conformance["non_conforming"]] == ["c2", "c3", "c4"]


def test_empty_traces_return_empty_results_not_fabricated():
    assert discover_dfg([]) == {
        "activities": [],
        "edges": [],
        "start_activities": [],
        "end_activities": [],
    }
    assert discover_variants([]) == []
    bottlenecks = analyse_bottlenecks([])
    assert bottlenecks == {
        "transitions": [],
        "slowest_transition": None,
        "by_total_wait": [],
        "biggest_total_transition": None,
        "total_wait_seconds": 0.0,
        "total_transitions": 0,
    }
    conformance = check_conformance([])
    assert conformance["overall_fitness"] is None
    assert conformance["total_cases"] == 0
    assert conformance["cases"] == []
    assert conformance["non_conforming"] == []
    assert build_traces([], None) == []


def test_lifecycle_conformance_and_insights():
    from app.services.process_mining_service import (
        analyse_anomalies,
        analyse_resources,
        build_insights,
    )

    steps = [
        "Product Viewed",
        "Added to Cart",
        "Checkout Started",
        "Payment Initiated",
        "Order Completed",
        "Order Confirmed",
        "Order Packed",
        "Order Shipped",
        "Order Delivered",
    ]
    events = []
    for i, step in enumerate(steps):
        e = _ev("o1", step, _at(10, i * 5))
        e.resource = "An" if i < 7 else "Binh"
        e.attributes = {"resource_role": "Kho"} if i >= 5 else {}
        events.append(e)
    # Vietnamese activity names normalize into the lifecycle.
    events.append(_ev("o2", "xem sản phẩm", _at(11, 0)))
    events.append(_ev("o2", "hoàn tiền", _at(12, 0)))
    traces = build_traces(events, None)
    assert traces[1].activities == ["Product Viewed", "Refund Completed"]
    conformance = check_conformance(traces)
    assert conformance["reference_model"]["name"] == "canonical_order_lifecycle"
    assert conformance["reference_model"]["steps"][-1] == "Order Delivered"
    by_case = {c["case_id"]: c for c in conformance["cases"]}
    assert by_case["o1"]["conforming"] is True
    bottlenecks = analyse_bottlenecks(traces)
    assert bottlenecks["total_wait_seconds"] > 0
    assert bottlenecks["biggest_total_transition"]["share_of_total_wait"] is not None
    resources = analyse_resources(traces)
    assert resources["has_resource_data"] is True
    assert resources["handovers"][0]["from_resource"] == "An"
    anomalies = analyse_anomalies(traces, conformance)
    insights = build_insights(traces, bottlenecks, conformance, resources, anomalies, [])
    assert insights["verdict"] in {"good", "watch", "poor"}
