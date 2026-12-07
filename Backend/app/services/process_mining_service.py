"""Process Mining — Phase 8, Workflow 7.

Discovers the *observed* checkout process from the validated events
Phase 4 imports: directly-follows graph (DFG), process variants,
bottlenecks (waiting time per transition) and conformance against the
canonical checkout funnel. Everything is computed on demand from
stored events — no table, no cache, no migration (same rationale as
Phase 7: a mining result is a pure function of its scope, and the
response carries the scope + ``computed_at`` so any number can be
reproduced).

Definitions (see ``docs/phase8/DECISIONS.md`` for the rationale):

* **Trace.** One process instance = one ``case_id``. Events are
  ordered by (timestamp, event_id). By default a case is *one* trace,
  however long it spans. ``session_timeout_minutes`` (optional,
  1–1440) splits a case the same way Phase 7 sessionizes — a new
  trace starts when the gap since the previous event exceeds the
  timeout — for callers who want session-scoped mining. The default
  (no split) differs deliberately from Phase 7's 30-minute default:
  a checkout case that deliberates for hours is still one process
  instance.
* **DFG / variants — PM4Py.** The DFG (directly-follows relations
  with counts, start/end activities) and the variants (distinct
  activity sequences with case counts) are discovered with PM4Py
  (``discover_dfg`` / ``get_variants``) over the event log built from
  the traces. Consecutive duplicate activities produce a self-loop
  edge (``A → A``); the log is *not* deduplicated, so the counts are
  the counts in the data.
* **Bottlenecks — pure Python.** For every DFG transition, the
  waiting times are the seconds between the two consecutive events
  in each trace; the ranking is by median waiting time (descending),
  then mean (descending), then the transition name, so it is
  deterministic.
* **Case times — pure Python.** Seconds from a trace's first to last
  event, as a histogram plus mean/median overall and for the cases
  that reach Order Completed.
* **Conformance — PM4Py token-based replay + explained deviations.**
  The reference model is the canonical funnel
  Product Viewed → Added to Cart → Checkout Started → Payment
  Initiated → Order Completed, expressed as a sequential Petri net.
  ``trace_fitness`` per case comes from PM4Py's token-based replay;
  ``overall_fitness`` is the arithmetic mean of the per-case fitness
  values (each case weighted equally), ``null`` when there are no
  cases. A case is *conforming* iff its fitness is exactly 1.0, which
  for a sequential net means its trace is exactly the canonical
  sequence. Deviations are explained in plain terms per case:
  ``missing_step`` (a canonical step never occurs),
  ``out_of_order`` (a canonical step's first occurrence precedes an
  earlier canonical step's), ``unexpected_activity`` (an activity
  outside the canonical funnel) and ``repeated_activity`` (a step
  occurring more than once — the funnel model has each step once).
  A deviation is a difference from the reference model, not
  automatically an error: a customer viewing two products is normal
  behaviour, and it is reported as ``repeated_activity``, not as a
  failure. The response also aggregates the deviations per step
  (``skipped_steps``: how many cases never do each canonical step)
  and per activity (``repeat_summary``: how many cases repeat it).
* **Comparison — two mining computations + two journey funnels.**
  ``compare_process_mining`` runs the full computation for two
  datasets on one website and diffs the headline metrics with a
  better/worse flag; overall conversion comes from the journey
  funnel (30-minute session timeout, the Phase 7 default).
* **Empty scope.** An empty dataset returns an empty DFG, no
  variants, no bottlenecks and ``overall_fitness: null`` — never
  fabricated data.
"""

from __future__ import annotations

import statistics
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pandas as pd
import pm4py
from fastapi import HTTPException
from pm4py.algo.conformance.tokenreplay import algorithm as token_replay
from pm4py.objects.petri_net.obj import Marking, PetriNet
from pm4py.objects.petri_net.utils import petri_utils
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.data import Dataset, Event
from app.services import data_service, journey_service
from app.services.journey_service import FUNNEL_STEPS, _as_utc, sessionize

# The canonical checkout funnel (master prompt, Workflow 6) — the
# reference model for conformance. The same ordered steps as Phase 7.
CANONICAL_STEPS: tuple[str, ...] = FUNNEL_STEPS
_CANONICAL_SET = frozenset(CANONICAL_STEPS)
_PM4PY_VERSION = pm4py.__version__


@dataclass
class ProcessTrace:
    """One trace: a maximal run of one case's events, in order. When
    the caller passes a session timeout, one case can produce several
    traces (``session_index`` > 0); the trace key is then
    ``"<case_id>#<session_index>"``."""

    case_id: str
    session_index: int = 0
    events: list[Event] = field(default_factory=list)

    @property
    def trace_key(self) -> str:
        if self.session_index == 0:
            return self.case_id
        return f"{self.case_id}#{self.session_index}"

    @property
    def activities(self) -> list[str]:
        return [event.activity for event in self.events]

    @property
    def event_count(self) -> int:
        return len(self.events)


def build_traces(events: list[Event], timeout_minutes: int | None) -> list[ProcessTrace]:
    """Group events into traces. ``events`` may arrive in any order;
    they are grouped by case and sorted by (timestamp, event_id) so
    equal timestamps have a deterministic order. With no timeout, one
    case is one trace; with a timeout, a case is split the same way
    Phase 7 sessionizes (gap *exceeding* the timeout starts a new
    trace)."""
    if timeout_minutes is not None and timeout_minutes < 1:
        raise ValueError("session_timeout_minutes must be at least 1")
    if timeout_minutes is None:
        by_case: dict[str, list[Event]] = {}
        for event in events:
            by_case.setdefault(event.case_id, []).append(event)
        traces = []
        for case_id in sorted(by_case):
            ordered = sorted(by_case[case_id], key=lambda e: (_as_utc(e.timestamp), e.event_id))
            traces.append(ProcessTrace(case_id=case_id, session_index=0, events=ordered))
        return traces
    sessions = sessionize(events, timeout_minutes)
    return [
        ProcessTrace(case_id=s.case_id, session_index=s.session_index, events=list(s.events))
        for s in sessions
    ]


def _pm4py_log(traces: list[ProcessTrace]):
    """The PM4Py event log for the traces, in trace order. The trace
    key is the case id, so the replay results zip back onto the traces
    in the same order."""
    rows = [
        (trace.trace_key, event.activity, _as_utc(event.timestamp))
        for trace in traces
        for event in trace.events
    ]
    frame = pd.DataFrame(rows, columns=["case:concept:name", "concept:name", "time:timestamp"])
    frame = pm4py.format_dataframe(
        frame,
        case_id="case:concept:name",
        activity_key="concept:name",
        timestamp_key="time:timestamp",
    )
    return pm4py.convert_to_event_log(frame)


def discover_dfg(traces: list[ProcessTrace]) -> dict:
    """Directly-follows graph via PM4Py. Returns nodes (per activity:
    event count, trace count, start/end counts), edges (per
    transition: count) and start/end activities. Empty input returns
    empty structures without calling PM4Py."""
    if not traces:
        return {"activities": [], "edges": [], "start_activities": [], "end_activities": []}

    log = _pm4py_log(traces)
    dfg, start_activities, end_activities = pm4py.discover_dfg(log)

    activity_events: dict[str, int] = {}
    activity_traces: dict[str, int] = {}
    for trace in traces:
        for activity in trace.activities:
            activity_events[activity] = activity_events.get(activity, 0) + 1
        for activity in set(trace.activities):
            activity_traces[activity] = activity_traces.get(activity, 0) + 1

    activities = [
        {
            "activity": activity,
            "events": activity_events[activity],
            "traces": activity_traces[activity],
            "start_traces": int(start_activities.get(activity, 0)),
            "end_traces": int(end_activities.get(activity, 0)),
        }
        for activity in sorted(activity_events, key=lambda a: (-activity_events[a], a))
    ]
    edges = [
        {"from_activity": src, "to_activity": dst, "count": int(count)}
        for (src, dst), count in sorted(dfg.items(), key=lambda kv: (-kv[1], kv[0]))
    ]
    return {
        "activities": activities,
        "edges": edges,
        "start_activities": [
            {"activity": a, "traces": int(c)}
            for a, c in sorted(start_activities.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        "end_activities": [
            {"activity": a, "traces": int(c)}
            for a, c in sorted(end_activities.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
    }


def discover_variants(traces: list[ProcessTrace]) -> list[dict]:
    """Process variants via PM4Py: distinct activity sequences, each
    with the traces that follow it. Sorted by trace count (descending),
    then by the sequence, so the order is deterministic."""
    if not traces:
        return []
    log = _pm4py_log(traces)
    pm_variants = pm4py.get_variants(log)
    by_sequence: dict[tuple[str, ...], list[str]] = {}
    for sequence, pm_traces in pm_variants.items():
        by_sequence.setdefault(tuple(sequence), []).extend(
            trace.trace_key for trace in traces if trace.activities == list(sequence)
        )
    # The zip above is exact (PM4Py's variant keys are the traces'
    # activity sequences), but guard against a PM4Py version that
    # normalises a sequence: any trace not matched is its own variant.
    matched = {key for keys in by_sequence.values() for key in keys}
    for trace in traces:
        if trace.trace_key not in matched:
            by_sequence.setdefault(tuple(trace.activities), []).append(trace.trace_key)
    total = len(traces)
    variants = [
        {
            "activities": list(sequence),
            "trace_count": len(keys),
            "percentage": len(keys) / total if total else None,
            "trace_keys": sorted(keys),
        }
        for sequence, keys in by_sequence.items()
    ]
    variants.sort(key=lambda v: (-v["trace_count"], v["activities"]))
    return variants


def _waiting_times(traces: list[ProcessTrace]) -> dict[tuple[str, str], list[float]]:
    """Seconds between consecutive events, per transition, over all traces."""
    gaps: dict[tuple[str, str], list[float]] = {}
    for trace in traces:
        for first, second in zip(trace.events, trace.events[1:]):
            key = (first.activity, second.activity)
            gaps.setdefault(key, []).append(
                (_as_utc(second.timestamp) - _as_utc(first.timestamp)).total_seconds()
            )
    return gaps


def analyse_case_times(traces: list[ProcessTrace]) -> dict:
    """Case durations: seconds from a trace's first to last event. A
    histogram over the durations (8 equal-width bins; a single bin
    when every case has the same duration), plus mean/median overall
    and for the cases that reach Order Completed ("completed" = the
    trace contains the canonical final step). Empty input returns
    nulls and an empty histogram — never fabricated data."""
    if not traces:
        return {
            "total_cases": 0,
            "completed_cases": 0,
            "avg_seconds": None,
            "median_seconds": None,
            "avg_completed_seconds": None,
            "median_completed_seconds": None,
            "min_seconds": None,
            "max_seconds": None,
            "bins": [],
        }
    durations: list[float] = []
    completed: list[float] = []
    for trace in traces:
        if not trace.events:
            continue
        seconds = (
            _as_utc(trace.events[-1].timestamp) - _as_utc(trace.events[0].timestamp)
        ).total_seconds()
        durations.append(float(seconds))
        if CANONICAL_STEPS[-1] in trace.activities:
            completed.append(float(seconds))
    bins: list[dict] = []
    if durations:
        lo, hi = min(durations), max(durations)
        if hi == lo:
            bins = [{"from_seconds": lo, "to_seconds": hi, "count": len(durations)}]
        else:
            width = (hi - lo) / 8
            edges = [lo + i * width for i in range(9)]
            counts = [0] * 8
            for value in durations:
                index = min(7, int((value - lo) / width))
                counts[index] += 1
            bins = [
                {
                    "from_seconds": round(edges[i], 2),
                    "to_seconds": round(edges[i + 1], 2),
                    "count": counts[i],
                }
                for i in range(8)
            ]
    return {
        "total_cases": len(traces),
        "completed_cases": len(completed),
        "avg_seconds": statistics.mean(durations) if durations else None,
        "median_seconds": statistics.median(durations) if durations else None,
        "avg_completed_seconds": statistics.mean(completed) if completed else None,
        "median_completed_seconds": statistics.median(completed) if completed else None,
        "min_seconds": min(durations) if durations else None,
        "max_seconds": max(durations) if durations else None,
        "bins": bins,
    }


def analyse_bottlenecks(traces: list[ProcessTrace]) -> dict:
    """Waiting time per transition. Ranked by median waiting time
    (descending), then mean (descending), then the transition name —
    the slowest transition is the bottleneck. Medians are
    ``statistics.median`` over the gaps; a single observation's
    median is that observation."""
    gaps = _waiting_times(traces)
    transitions = []
    for (src, dst), values in gaps.items():
        ordered = sorted(values)
        transitions.append(
            {
                "from_activity": src,
                "to_activity": dst,
                "count": len(values),
                "median_seconds": float(statistics.median(ordered)),
                "mean_seconds": float(statistics.mean(ordered)),
                "min_seconds": float(ordered[0]),
                "max_seconds": float(ordered[-1]),
            }
        )
    transitions.sort(
        key=lambda t: (
            -t["median_seconds"],
            -t["mean_seconds"],
            t["from_activity"],
            t["to_activity"],
        )
    )
    return {
        "transitions": transitions,
        "slowest_transition": transitions[0] if transitions else None,
        "total_transitions": sum(t["count"] for t in transitions),
    }


def _canonical_petri_net() -> tuple[PetriNet, Marking, Marking]:
    """The canonical funnel as a sequential Petri net: one place
    before each step, one transition per step, one final place."""
    net = PetriNet("canonical_checkout")
    places = [petri_utils.add_place(net, f"p{i}") for i in range(len(CANONICAL_STEPS) + 1)]
    for i, activity in enumerate(CANONICAL_STEPS):
        transition = petri_utils.add_transition(net, f"t{i}", activity)
        petri_utils.add_arc_from_to(places[i], transition, net)
        petri_utils.add_arc_from_to(transition, places[i + 1], net)
    return net, Marking({places[0]: 1}), Marking({places[-1]: 1})


def _deviations(trace: ProcessTrace) -> list[dict]:
    """Explain, in plain terms, how one trace differs from the
    canonical funnel as a strict sequence. Empty means the trace *is*
    the canonical sequence."""
    activities = trace.activities
    present = set(activities)
    deviations: list[dict] = []

    for step in CANONICAL_STEPS:
        if step not in present:
            deviations.append(
                {"type": "missing_step", "activity": step, "detail": f"{step} never occurs"}
            )
    for activity in sorted(present - _CANONICAL_SET):
        deviations.append(
            {
                "type": "unexpected_activity",
                "activity": activity,
                "detail": f"{activity} is not part of the canonical checkout funnel",
            }
        )
    for activity in sorted(present):
        count = activities.count(activity)
        if count > 1:
            deviations.append(
                {
                    "type": "repeated_activity",
                    "activity": activity,
                    "detail": f"{activity} occurs {count} times; the funnel model has it once",
                }
            )
    # Out-of-order: a canonical step is out of order when an earlier
    # canonical step's first occurrence comes *after* its own — the
    # step jumped ahead. E.g. Product Viewed → Checkout Started →
    # Added to Cart flags Checkout Started, which arrived before the
    # Added to Cart it canonically follows.
    first_seen: dict[str, datetime] = {}
    for event in trace.events:
        if event.activity not in first_seen:
            first_seen[event.activity] = _as_utc(event.timestamp)
    for index, step in enumerate(CANONICAL_STEPS):
        seen_at = first_seen.get(step)
        if seen_at is None:
            continue
        if any(
            first_seen.get(earlier) is not None and first_seen[earlier] > seen_at
            for earlier in CANONICAL_STEPS[:index]
        ):
            deviations.append(
                {
                    "type": "out_of_order",
                    "activity": step,
                    "detail": f"{step} first occurs before an earlier funnel step",
                }
            )
    return deviations


def check_conformance(traces: list[ProcessTrace]) -> dict:
    """Conformance via PM4Py token-based replay against the canonical
    funnel Petri net. ``overall_fitness`` is the mean of the per-case
    trace fitness values (each case weighted equally) — see
    ``docs/phase8/DECISIONS.md`` for why this, and not PM4Py's
    ``log_fitness``, is reported."""
    if not traces:
        return {
            "reference_model": {
                "name": "canonical_checkout_funnel",
                "steps": list(CANONICAL_STEPS),
                "method": "token-based replay (PM4Py)",
            },
            "overall_fitness": None,
            "total_cases": 0,
            "conforming_cases": 0,
            "non_conforming_cases": 0,
            "cases": [],
            "non_conforming": [],
            "skipped_steps": [
                {"activity": step, "cases": 0, "share": None} for step in CANONICAL_STEPS
            ],
            "repeat_summary": [],
        }
    net, initial_marking, final_marking = _canonical_petri_net()
    log = _pm4py_log(traces)
    replayed = token_replay.apply(log, net, initial_marking, final_marking)
    if len(replayed) != len(traces):
        raise RuntimeError(
            f"PM4Py token replay returned {len(replayed)} results for {len(traces)} traces"
        )
    cases = []
    for trace, result in zip(traces, replayed):
        fitness = float(result["trace_fitness"])
        deviations = _deviations(trace)
        cases.append(
            {
                "case_id": trace.case_id,
                "trace_key": trace.trace_key,
                "activities": trace.activities,
                "fitness": fitness,
                "conforming": fitness == 1.0,
                "deviations": deviations,
            }
        )
    conforming = sum(1 for case in cases if case["conforming"])
    # Per-step skip counts: how many cases never do each canonical
    # step (the conformance overlay on the DFG diagram), and the
    # repeat aggregate: how many cases repeat each activity and how
    # many extra occurrences that is. Both are pure aggregations of
    # the per-case deviations above — no new computation.
    skipped_steps = []
    for step in CANONICAL_STEPS:
        missing = sum(
            1
            for case in cases
            if any(
                deviation["type"] == "missing_step" and deviation["activity"] == step
                for deviation in case["deviations"]
            )
        )
        skipped_steps.append(
            {
                "activity": step,
                "cases": missing,
                "share": missing / len(cases) if cases else None,
            }
        )
    repeat_counts: dict[str, dict[str, int]] = {}
    for case in cases:
        counts: dict[str, int] = {}
        for activity in case["activities"]:
            counts[activity] = counts.get(activity, 0) + 1
        for activity, count in counts.items():
            if count > 1:
                entry = repeat_counts.setdefault(
                    activity,
                    {
                        "traces_with_repeat": 0,
                        "extra_occurrences": 0,
                        "total_occurrences": 0,
                    },
                )
                entry["traces_with_repeat"] += 1
                entry["extra_occurrences"] += count - 1
                entry["total_occurrences"] += count
    repeat_summary = [
        {"activity": activity, **values}
        for activity, values in sorted(
            repeat_counts.items(),
            key=lambda kv: (
                -kv[1]["extra_occurrences"],
                -kv[1]["traces_with_repeat"],
                kv[0],
            ),
        )
    ]
    return {
        "reference_model": {
            "name": "canonical_checkout_funnel",
            "steps": list(CANONICAL_STEPS),
            "method": "token-based replay (PM4Py)",
        },
        "overall_fitness": statistics.mean(case["fitness"] for case in cases),
        "total_cases": len(cases),
        "conforming_cases": conforming,
        "non_conforming_cases": len(cases) - conforming,
        "cases": cases,
        "non_conforming": [case for case in cases if not case["conforming"]],
        "skipped_steps": skipped_steps,
        "repeat_summary": repeat_summary,
    }


async def _compute_from_events(
    events: list[Event],
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    dataset: Dataset | None,
    start: datetime | None,
    end: datetime | None,
    timeout_minutes: int | None,
) -> dict:
    traces = build_traces(events, timeout_minutes)
    dfg = discover_dfg(traces)
    return {
        "organization_id": str(organization_id),
        "website_id": str(website_id),
        "dataset_id": str(dataset.id) if dataset is not None else None,
        "scope": {
            "start": start.isoformat() if start is not None else None,
            "end": end.isoformat() if end is not None else None,
            "session_timeout_minutes": timeout_minutes,
            "grouping": (
                "One trace per case_id; a case is split only when "
                "session_timeout_minutes is given (gap exceeding the "
                "timeout starts a new trace, as in Phase 7)."
            ),
        },
        "method": {
            "engine": f"PM4Py {_PM4PY_VERSION}",
            "dfg": "pm4py.discover_dfg",
            "variants": "pm4py.get_variants",
            "conformance": "pm4py token-based replay against the canonical funnel Petri net",
            "bottlenecks": "median/mean waiting time per transition (pure Python)",
        },
        "totals": {
            "total_events": len(events),
            "total_cases": len({e.case_id for e in events}),
            "total_traces": len(traces),
            "total_transitions": sum(edge["count"] for edge in dfg["edges"]),
        },
        "dfg": dfg,
        "variants": discover_variants(traces),
        "bottlenecks": analyse_bottlenecks(traces),
        "conformance": check_conformance(traces),
        "case_times": analyse_case_times(traces),
        "computed_at": datetime.now(UTC).isoformat(),
    }


async def compute_process_mining(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    dataset_id: uuid.UUID | None,
    start: datetime | None,
    end: datetime | None,
    timeout_minutes: int | None,
) -> dict:
    """Full process-mining computation for one website (optionally one
    dataset) and date range. Scope validation is the same as Phase 7:
    the website must belong to the org, and a dataset must belong to
    that org *and* that website, otherwise 404."""
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must not be after end")
    events, dataset = await journey_service.fetch_events(
        db, organization_id, website_id, dataset_id, start, end
    )
    return await _compute_from_events(
        events, organization_id, website_id, dataset, start, end, timeout_minutes
    )


async def count_traces_for_org(db: AsyncSession, organization_id: uuid.UUID) -> int:
    """Distinct cases in the whole org — the overview's process-mining
    count. One case is the unit a variant counts."""
    rows = await db.execute(
        select(func.count(func.distinct(Event.case_id))).where(
            Event.organization_id == organization_id
        )
    )
    return int(rows.scalar_one())


def _metric(
    key: str,
    a_value: float | None,
    b_value: float | None,
    higher_is_better: bool,
    a_label: str | None = None,
    b_label: str | None = None,
) -> dict:
    """One headline-metric diff for a before/after comparison.
    ``better`` is "a", "b", "tie" or None (either side missing, so no
    honest comparison exists). ``delta`` is always b − a."""
    if a_value is None or b_value is None:
        return {
            "key": key,
            "a_value": a_value,
            "b_value": b_value,
            "delta": None,
            "better": None,
            "higher_is_better": higher_is_better,
            "a_label": a_label,
            "b_label": b_label,
        }
    delta = b_value - a_value
    if abs(delta) < 1e-9:
        better = "tie"
    elif higher_is_better:
        better = "b" if delta > 0 else "a"
    else:
        better = "a" if delta > 0 else "b"
    return {
        "key": key,
        "a_value": a_value,
        "b_value": b_value,
        "delta": delta,
        "better": better,
        "higher_is_better": higher_is_better,
        "a_label": a_label,
        "b_label": b_label,
    }


def _transition_label(transition: dict | None) -> str | None:
    if not transition:
        return None
    return f"{transition['from_activity']} → {transition['to_activity']}"


async def compare_process_mining(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    dataset_a_id: uuid.UUID,
    dataset_b_id: uuid.UUID,
    start: datetime | None,
    end: datetime | None,
    timeout_minutes: int | None,
) -> dict:
    """Before/after comparison of two datasets on one website (the
    AS-IS vs TO-BE story): the full mining computation for each side
    plus the headline-metric diffs with a better/worse flag.
    Overall conversion comes from the journey funnel (Phase 7, with
    its 30-minute session timeout — the Phase 7 default); fitness,
    case times, bottlenecks and variants come from the mining
    computation. The two datasets must differ (422) and both must
    belong to this website (404 otherwise, via the scope checks in
    ``compute_process_mining``). Variant count is flagged "fewer is
    better": fewer distinct sequences means a more standardised
    process."""
    if dataset_a_id == dataset_b_id:
        raise HTTPException(status_code=422, detail="dataset_a_id and dataset_b_id must differ")
    sides = []
    for dataset_id in (dataset_a_id, dataset_b_id):
        mining = await compute_process_mining(
            db, organization_id, website_id, dataset_id, start, end, timeout_minutes
        )
        dataset = await data_service.get_dataset(db, organization_id, dataset_id)
        journey = await journey_service.compute_journey(
            db, organization_id, website_id, dataset_id, start, end, 30
        )
        funnel = journey.get("funnel") or []
        overall = funnel[-1]["overall_conversion"] if funnel else None
        slowest = mining["bottlenecks"]["slowest_transition"]
        sides.append(
            {
                "dataset_id": str(dataset_id),
                "dataset_name": dataset.name,
                "totals": mining["totals"],
                "overall_fitness": mining["conformance"]["overall_fitness"],
                "overall_conversion": overall,
                "avg_case_seconds": mining["case_times"]["avg_seconds"],
                "avg_completed_seconds": mining["case_times"]["avg_completed_seconds"],
                "slowest_transition": slowest,
                "variant_count": len(mining["variants"]),
                "dfg": mining["dfg"],
                "variants": mining["variants"],
                "bottlenecks": mining["bottlenecks"],
                "conformance": mining["conformance"],
                "case_times": mining["case_times"],
            }
        )
    a, b = sides
    slowest_a = a["slowest_transition"]
    slowest_b = b["slowest_transition"]
    metrics = [
        _metric(
            "overall_conversion",
            a["overall_conversion"],
            b["overall_conversion"],
            higher_is_better=True,
        ),
        _metric(
            "overall_fitness",
            a["overall_fitness"],
            b["overall_fitness"],
            higher_is_better=True,
        ),
        _metric(
            "avg_case_seconds",
            a["avg_case_seconds"],
            b["avg_case_seconds"],
            higher_is_better=False,
        ),
        _metric(
            "avg_completed_seconds",
            a["avg_completed_seconds"],
            b["avg_completed_seconds"],
            higher_is_better=False,
        ),
        _metric(
            "slowest_median_seconds",
            slowest_a["median_seconds"] if slowest_a else None,
            slowest_b["median_seconds"] if slowest_b else None,
            higher_is_better=False,
            a_label=_transition_label(slowest_a),
            b_label=_transition_label(slowest_b),
        ),
        _metric(
            "variant_count",
            float(a["variant_count"]),
            float(b["variant_count"]),
            higher_is_better=False,
        ),
    ]
    return {
        "organization_id": str(organization_id),
        "website_id": str(website_id),
        "dataset_a": a,
        "dataset_b": b,
        "metrics": metrics,
        "computed_at": datetime.now(UTC).isoformat(),
    }
