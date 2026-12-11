"""Customer Journey Analytics — Phase 7, Workflow 6.

Computes, from the validated events Phase 4 imports, a reproducible
checkout funnel. Nothing here is cached in a table (no new model, no
migration): every request re-reads the stored events and recomputes,
so a funnel can always be reproduced from the dataset it cites.

Definitions (see ``docs/phase7/DECISIONS.md`` for the rationale):

* **Sessionization.** Events are grouped by ``case_id`` (a process
  case / session in the source system, not necessarily a real customer
  identity) and ordered by timestamp. A new session starts when the
  gap since the previous event in the same case exceeds
  ``session_timeout_minutes`` (default 30, ``JOURNEY_SESSION_TIMEOUT_MINUTES``,
  overridable per request). Sessions never span cases.
* **Ordered funnel.** The canonical checkout funnel is
  Product Viewed → Added to Cart → Checkout Started → Payment
  Initiated → Order Completed. A session counts for a step only if it
  reached every previous step *earlier in the same session* (first
  occurrence of each step, in timestamp order). A session that jumps
  straight to Order Completed therefore counts for Product Viewed
  only — it is visible in ``activity_counts`` (which is unordered),
  not in the funnel. Duplicate events for the same step in one
  session count once.
* **Rates.** ``conversion_from_previous`` for step *i* is
  ``reached[i] / reached[i-1]``; ``overall_conversion`` is
  ``reached[i] / total_sessions``. Both are ``null`` when the
  denominator is 0 (an empty scope has no rate, not a 0% rate).
  ``dropoff_sessions`` is ``reached[i-1] - reached[i]``.
* **Times.** Medians are computed over the sessions that reached both
  steps, in order, as seconds between the first occurrences.
  ``median_checkout_duration_seconds`` is Checkout Started →
  Order Completed. Every median is ``null`` when no session qualifies.
  ``median_session_duration_seconds`` covers only sessions with at
  least two events (batch 26.77): a single-event session has no
  measurable duration (first == last event), and 30-minute
  splitting isolates post-purchase lifecycle events hours or days
  apart, so including those zeros dragged the live median to
  0 seconds. ``measured_sessions`` / ``single_event_sessions``
  expose the basis. Funnel counts and conversion still use every
  session, unchanged.
"""

from __future__ import annotations

import statistics
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.data import Dataset, Event
from app.services import data_service, website_service

# The canonical checkout funnel (master prompt, Workflow 6). The
# example numbers in the brief (2,000 → 1,200 → 900 → 700 → 550) are
# illustrative only and are never used here — every count below comes
# from stored events.
FUNNEL_STEPS: tuple[str, ...] = (
    "Product Viewed",
    "Added to Cart",
    "Checkout Started",
    "Payment Initiated",
    "Order Completed",
)

DEFAULT_SESSION_TIMEOUT_MINUTES = 30


def _as_utc(value: datetime) -> datetime:
    """SQLite returns naive datetimes; PostgreSQL aware ones. Treat a
    naive value as UTC so arithmetic is correct on both."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@dataclass
class JourneySession:
    """One session: a maximal run of one case's events with no gap
    longer than the session timeout."""

    case_id: str
    session_index: int  # 0-based, in start order, within the case
    started_at: datetime
    ended_at: datetime
    events: list[Event] = field(default_factory=list)

    @property
    def duration_seconds(self) -> float:
        return (_as_utc(self.ended_at) - _as_utc(self.started_at)).total_seconds()

    @property
    def event_count(self) -> int:
        return len(self.events)

    @property
    def activities(self) -> list[str]:
        """Distinct activities in first-occurrence order."""
        seen: list[str] = []
        for event in self.events:
            if event.activity not in seen:
                seen.append(event.activity)
        return seen

    def first_occurrence(self, activity: str) -> datetime | None:
        for event in self.events:
            if event.activity == activity:
                return _as_utc(event.timestamp)
        return None

    def funnel_steps_reached(self) -> int:
        """How many consecutive funnel steps this session reached, in
        order. 0 means it never even viewed a product."""
        reached = 0
        cursor: datetime | None = None
        for step in FUNNEL_STEPS:
            first = self.first_occurrence(step)
            if first is None or (cursor is not None and first < cursor):
                return reached
            reached += 1
            cursor = first
        return reached

    @property
    def completed(self) -> bool:
        return self.funnel_steps_reached() == len(FUNNEL_STEPS)


def sessionize(events: list[Event], timeout_minutes: int) -> list[JourneySession]:
    """Split ordered events into sessions. ``events`` may arrive in any
    order; they are grouped by case and sorted by (timestamp, event_id)
    first, so equal timestamps have a deterministic order."""
    if timeout_minutes < 1:
        raise ValueError("session_timeout_minutes must be at least 1")
    by_case: dict[str, list[Event]] = {}
    for event in events:
        by_case.setdefault(event.case_id, []).append(event)

    sessions: list[JourneySession] = []
    for case_id in sorted(by_case):
        ordered = sorted(by_case[case_id], key=lambda e: (_as_utc(e.timestamp), e.event_id))
        current: JourneySession | None = None
        for event in ordered:
            at = _as_utc(event.timestamp)
            if current is None:
                current = JourneySession(
                    case_id=case_id,
                    session_index=len([s for s in sessions if s.case_id == case_id]),
                    started_at=at,
                    ended_at=at,
                    events=[event],
                )
                continue
            gap = (at - _as_utc(current.ended_at)).total_seconds()
            if gap > timeout_minutes * 60:
                sessions.append(current)
                current = JourneySession(
                    case_id=case_id,
                    session_index=len([s for s in sessions if s.case_id == case_id]),
                    started_at=at,
                    ended_at=at,
                    events=[event],
                )
            else:
                current.events.append(event)
                if at > _as_utc(current.ended_at):
                    current.ended_at = at
        if current is not None:
            sessions.append(current)
    return sessions


def _median_seconds(values: list[float]) -> float | None:
    if not values:
        return None
    return float(statistics.median(values))


def _rate(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return numerator / denominator


def compute_funnel(sessions: list[JourneySession]) -> dict:
    """Funnel metrics over already-sessionized sessions. Pure function:
    no database, no I/O — unit-tested directly."""
    total_sessions = len(sessions)
    reached = [0] * len(FUNNEL_STEPS)
    for session in sessions:
        for i in range(session.funnel_steps_reached()):
            reached[i] += 1

    steps: list[dict] = []
    for i, activity in enumerate(FUNNEL_STEPS):
        previous = reached[i - 1] if i > 0 else None
        steps.append(
            {
                "step": i + 1,
                "activity": activity,
                "sessions_reached": reached[i],
                "conversion_from_previous": (
                    _rate(reached[i], previous) if previous is not None else None
                ),
                "overall_conversion": _rate(reached[i], total_sessions),
                "dropoff_sessions": (previous - reached[i] if previous is not None else None),
                "dropoff_rate": (
                    _rate(previous - reached[i], previous) if previous is not None else None
                ),
            }
        )

    # Median seconds between adjacent funnel steps, over the sessions
    # that reached both steps in order.
    time_between: list[dict] = []
    for i in range(1, len(FUNNEL_STEPS)):
        gaps: list[float] = []
        for session in sessions:
            if session.funnel_steps_reached() < i + 1:
                continue
            start = session.first_occurrence(FUNNEL_STEPS[i - 1])
            end = session.first_occurrence(FUNNEL_STEPS[i])
            if start is not None and end is not None:
                gaps.append((end - start).total_seconds())
        time_between.append(
            {
                "from_activity": FUNNEL_STEPS[i - 1],
                "to_activity": FUNNEL_STEPS[i],
                "median_seconds": _median_seconds(gaps),
                "sessions": len(gaps),
            }
        )

    # Abandonment: sessions that reached step i-1 but never reached
    # step i, in order. The top stage is the earliest step on a tie,
    # so the answer is deterministic.
    abandonment_steps: list[dict] = []
    for i in range(1, len(FUNNEL_STEPS)):
        abandoned = reached[i - 1] - reached[i]
        abandonment_steps.append(
            {
                "step": i + 1,
                "activity": FUNNEL_STEPS[i],
                "sessions_abandoned": abandoned,
                "abandonment_rate": _rate(abandoned, reached[i - 1]),
            }
        )
    top = max(abandonment_steps, key=lambda s: s["sessions_abandoned"], default=None)
    top_abandonment = top["activity"] if top is not None and top["sessions_abandoned"] > 0 else None

    checkout_gaps: list[float] = []
    for session in sessions:
        if session.funnel_steps_reached() < len(FUNNEL_STEPS):
            continue
        start = session.first_occurrence("Checkout Started")
        end = session.first_occurrence("Order Completed")
        if start is not None and end is not None:
            checkout_gaps.append((end - start).total_seconds())

    # Batch 26.77: a session with one event has no measurable
    # duration. Excluding it from the median (not from the funnel)
    # keeps the metric honest; null when nothing qualifies.
    measured = [s for s in sessions if s.event_count >= 2]

    return {
        "total_sessions": total_sessions,
        "steps": steps,
        "time_between_steps": time_between,
        "abandonment": {
            "top_abandonment_step": top_abandonment,
            "steps": abandonment_steps,
        },
        "durations": {
            "median_session_duration_seconds": _median_seconds(
                [s.duration_seconds for s in measured]
            ),
            "measured_sessions": len(measured),
            "single_event_sessions": total_sessions - len(measured),
            "median_checkout_duration_seconds": _median_seconds(checkout_gaps),
        },
    }


def activity_counts(events: list[Event], sessions: list[JourneySession]) -> dict:
    """Unordered per-activity counts: how many sessions contained the
    activity at least once, and how many events it had. This is the
    place a session that jumps straight to Order Completed shows up —
    the ordered funnel deliberately does not count it there."""
    counts: dict[str, dict[str, int]] = {}
    for event in events:
        counts.setdefault(event.activity, {"sessions": 0, "events": 0})
        counts[event.activity]["events"] += 1
    for session in sessions:
        for activity in session.activities:
            counts.setdefault(activity, {"sessions": 0, "events": 0})
            counts[activity]["sessions"] += 1
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1]["sessions"], kv[0])))


def session_response(session: JourneySession) -> dict:
    return {
        "case_id": session.case_id,
        "session_index": session.session_index,
        "started_at": _as_utc(session.started_at).isoformat(),
        "ended_at": _as_utc(session.ended_at).isoformat(),
        "duration_seconds": session.duration_seconds,
        "event_count": session.event_count,
        "activities": session.activities,
        "funnel_steps_reached": session.funnel_steps_reached(),
        "completed": session.completed,
    }


async def fetch_events(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    dataset_id: uuid.UUID | None,
    start: datetime | None,
    end: datetime | None,
) -> tuple[list[Event], Dataset | None]:
    """Load the events in scope, validating the website and (when
    given) the dataset. A dataset that belongs to another org, or to a
    different website, is 404 — the caller must not learn it exists."""
    await website_service.get_website(db, organization_id, website_id)
    dataset = None
    if dataset_id is not None:
        dataset = await data_service.get_dataset(db, organization_id, dataset_id)
        if dataset.website_id != website_id:
            raise HTTPException(status_code=404, detail="Dataset not found for this website")
    stmt = select(Event).where(
        Event.organization_id == organization_id,
        Event.website_id == website_id,
    )
    if dataset_id is not None:
        stmt = stmt.where(Event.dataset_id == dataset_id)
    if start is not None:
        stmt = stmt.where(Event.timestamp >= start)
    if end is not None:
        stmt = stmt.where(Event.timestamp <= end)
    rows = await db.execute(stmt.order_by(Event.case_id, Event.timestamp, Event.event_id))
    return list(rows.scalars().all()), dataset


async def _compute_from_events(
    events: list[Event],
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    dataset: Dataset | None,
    start: datetime | None,
    end: datetime | None,
    timeout_minutes: int,
) -> dict:
    sessions = sessionize(events, timeout_minutes)
    funnel = compute_funnel(sessions)
    return {
        "organization_id": str(organization_id),
        "website_id": str(website_id),
        "dataset_id": str(dataset.id) if dataset is not None else None,
        "scope": {
            "start": start.isoformat() if start is not None else None,
            "end": end.isoformat() if end is not None else None,
            "session_timeout_minutes": timeout_minutes,
        },
        "funnel_definition": {
            "steps": list(FUNNEL_STEPS),
            "ordered": True,
            "note": (
                "A session counts for a step only if it reached every "
                "previous step earlier in the same session. Sessions are "
                "split per case_id when the gap between consecutive "
                "events exceeds session_timeout_minutes."
            ),
        },
        "totals": {
            "total_events": len(events),
            "total_cases": len({e.case_id for e in events}),
            "total_sessions": funnel["total_sessions"],
            "completed_sessions": sum(1 for s in sessions if s.completed),
        },
        "funnel": funnel["steps"],
        "time_between_steps": funnel["time_between_steps"],
        "abandonment": funnel["abandonment"],
        "durations": funnel["durations"],
        "activity_counts": activity_counts(events, sessions),
        "computed_at": datetime.now(UTC).isoformat(),
    }


async def compute_journey(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    dataset_id: uuid.UUID | None,
    start: datetime | None,
    end: datetime | None,
    timeout_minutes: int,
) -> dict:
    """Full journey computation for one website (optionally one
    dataset) and date range. Returns the funnel response body."""
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must not be after end")
    events, dataset = await fetch_events(db, organization_id, website_id, dataset_id, start, end)
    return await _compute_from_events(
        events, organization_id, website_id, dataset, start, end, timeout_minutes
    )


async def list_sessions(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    dataset_id: uuid.UUID | None,
    start: datetime | None,
    end: datetime | None,
    timeout_minutes: int,
    page: int,
    page_size: int,
) -> tuple[list[JourneySession], int, dict]:
    """Paginated sessions, newest first. Returns (page of sessions,
    total sessions, funnel body) so the caller can return the funnel
    summary alongside the page."""
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must not be after end")
    events, dataset = await fetch_events(db, organization_id, website_id, dataset_id, start, end)
    body = await _compute_from_events(
        events, organization_id, website_id, dataset, start, end, timeout_minutes
    )
    sessions = sessionize(events, timeout_minutes)
    sessions.sort(
        key=lambda s: (_as_utc(s.started_at), s.case_id, s.session_index),
        reverse=True,
    )
    total = len(sessions)
    page_rows = sessions[(page - 1) * page_size : page * page_size]
    return page_rows, total, body


async def count_sessions_for_org(db: AsyncSession, organization_id: uuid.UUID) -> int:
    """Sessions in the whole org (all websites, all datasets) with the
    default timeout — the overview's customer-journey count. A count of
    sessions, not events: one journey is the unit the funnel counts."""
    rows = await db.execute(select(Event).where(Event.organization_id == organization_id))
    return len(sessionize(list(rows.scalars().all()), DEFAULT_SESSION_TIMEOUT_MINUTES))
