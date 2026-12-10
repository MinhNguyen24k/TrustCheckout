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

import re
import statistics
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import unquote, urlparse

import pandas as pd
import pm4py
from fastapi import HTTPException
from pm4py.algo.conformance.tokenreplay import algorithm as token_replay
from pm4py.objects.petri_net.obj import Marking, PetriNet
from pm4py.objects.petri_net.utils import petri_utils
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.data import Dataset, Event
from app.models.findings import DetectionRun, Finding, FindingStatus
from app.services import data_service, journey_service
from app.services.import_validation import normalize_activity
from app.services.journey_service import FUNNEL_STEPS, _as_utc, sessionize

# The canonical checkout funnel (master prompt, Workflow 6) — the
# reference model for conformance. The same ordered steps as Phase 7.
CANONICAL_STEPS: tuple[str, ...] = FUNNEL_STEPS
# Full order lifecycle (batch 26.33): the checkout funnel plus the
# post-purchase operations steps. Used as the conformance reference
# whenever the scope actually contains post-purchase events; a
# purchase-only dataset keeps the checkout reference so its fitness
# is not punished for fulfilment data it never claimed to have.
LIFECYCLE_STEPS: tuple[str, ...] = FUNNEL_STEPS + (
    "Order Confirmed",
    "Order Packed",
    "Order Shipped",
    "Order Delivered",
)
POST_PURCHASE_STEPS = frozenset(LIFECYCLE_STEPS[len(FUNNEL_STEPS) :])
# Legitimate branches off the lifecycle: reported in the DFG/variants
# but not counted as unexpected activities in conformance.
BRANCH_ACTIVITIES = frozenset({"Delivery Failed", "Refund Completed", "Support Requested"})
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


def _normalized_event(event: Event) -> Event:
    """Copy with the canonical lifecycle activity name, so datasets
    imported before batch 26.33 (Vietnamese / snake_case activity
    names) mine identically to new imports. The stored row is never
    mutated."""
    activity = normalize_activity(event.activity)
    if activity == event.activity:
        return event
    return Event(
        organization_id=event.organization_id,
        dataset_id=event.dataset_id,
        website_id=event.website_id,
        event_id=event.event_id,
        case_id=event.case_id,
        activity=activity,
        timestamp=event.timestamp,
        page_url=event.page_url,
        resource=event.resource,
        attributes=event.attributes or {},
    )


def build_traces(events: list[Event], timeout_minutes: int | None) -> list[ProcessTrace]:
    """Group events into traces. ``events`` may arrive in any order;
    they are grouped by case and sorted by (timestamp, event_id) so
    equal timestamps have a deterministic order. With no timeout, one
    case is one trace; with a timeout, a case is split the same way
    Phase 7 sessionizes (gap *exceeding* the timeout starts a new
    trace)."""
    if timeout_minutes is not None and timeout_minutes < 1:
        raise ValueError("session_timeout_minutes must be at least 1")
    events = [_normalized_event(event) for event in events]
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
    total_wait = sum(sum(values) for values in gaps.values())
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
                "total_seconds": float(sum(values)),
                "share_of_total_wait": (sum(values) / total_wait) if total_wait else None,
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
    by_total = sorted(
        transitions,
        key=lambda t: (
            -t["total_seconds"],
            -t["median_seconds"],
            t["from_activity"],
            t["to_activity"],
        ),
    )
    return {
        "transitions": transitions,
        "slowest_transition": transitions[0] if transitions else None,
        # Batch 26.33: the operational bottleneck is where the most
        # waiting time accumulates in total, not only the slowest
        # single median.
        "by_total_wait": by_total,
        "biggest_total_transition": by_total[0] if by_total else None,
        "total_wait_seconds": float(total_wait),
        "total_transitions": sum(t["count"] for t in transitions),
    }


def _reference_steps(traces: list[ProcessTrace]) -> tuple[str, ...]:
    present = {activity for trace in traces for activity in trace.activities}
    if present & (POST_PURCHASE_STEPS | BRANCH_ACTIVITIES):
        return LIFECYCLE_STEPS
    return CANONICAL_STEPS


def _canonical_petri_net(
    steps: tuple[str, ...] = CANONICAL_STEPS,
) -> tuple[PetriNet, Marking, Marking]:
    """The reference process as a sequential Petri net: one place
    before each step, one transition per step, one final place."""
    net = PetriNet("canonical_order_lifecycle")
    places = [petri_utils.add_place(net, f"p{i}") for i in range(len(steps) + 1)]
    for i, activity in enumerate(steps):
        transition = petri_utils.add_transition(net, f"t{i}", activity)
        petri_utils.add_arc_from_to(places[i], transition, net)
        petri_utils.add_arc_from_to(transition, places[i + 1], net)
    return net, Marking({places[0]: 1}), Marking({places[-1]: 1})


def _deviations(trace: ProcessTrace, steps: tuple[str, ...] = CANONICAL_STEPS) -> list[dict]:
    """Explain, in plain terms, how one trace differs from the
    canonical funnel as a strict sequence. Empty means the trace *is*
    the canonical sequence."""
    activities = trace.activities
    present = set(activities)
    deviations: list[dict] = []

    for step in steps:
        if step not in present:
            deviations.append(
                {"type": "missing_step", "activity": step, "detail": f"{step} never occurs"}
            )
    for activity in sorted(present - frozenset(steps) - BRANCH_ACTIVITIES):
        deviations.append(
            {
                "type": "unexpected_activity",
                "activity": activity,
                "detail": f"{activity} is not part of the reference process",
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
    for index, step in enumerate(steps):
        seen_at = first_seen.get(step)
        if seen_at is None:
            continue
        if any(
            first_seen.get(earlier) is not None and first_seen[earlier] > seen_at
            for earlier in steps[:index]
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
    steps = _reference_steps(traces)
    model_name = (
        "canonical_order_lifecycle" if steps == LIFECYCLE_STEPS else "canonical_checkout_funnel"
    )
    if not traces:
        return {
            "reference_model": {
                "name": model_name,
                "steps": list(steps),
                "method": "token-based replay (PM4Py)",
            },
            "overall_fitness": None,
            "total_cases": 0,
            "conforming_cases": 0,
            "non_conforming_cases": 0,
            "cases": [],
            "non_conforming": [],
            "skipped_steps": [{"activity": step, "cases": 0, "share": None} for step in steps],
            "repeat_summary": [],
            "repeat_classification": _repeat_classification_totals([]),
        }
    net, initial_marking, final_marking = _canonical_petri_net(steps)
    # Branch activities (refund/support/delivery-failed) are removed
    # for replay only, so a legitimate branch does not lower fitness;
    # they stay visible in the DFG, variants and case activities.
    replay_traces = [
        ProcessTrace(
            case_id=trace.case_id,
            session_index=trace.session_index,
            events=[e for e in trace.events if e.activity not in BRANCH_ACTIVITIES],
        )
        for trace in traces
    ]
    # PM4Py cannot replay an empty trace; those cases get fitness 0.
    replayable = [t for t in replay_traces if t.events]
    log = _pm4py_log(replayable) if replayable else None
    replayed = (
        token_replay.apply(log, net, initial_marking, final_marking) if log is not None else []
    )
    if len(replayed) != len(replayable):
        raise RuntimeError(
            f"PM4Py token replay returned {len(replayed)} results for {len(replayable)} traces"
        )
    fitness_by_key = {
        trace.trace_key: float(result["trace_fitness"])
        for trace, result in zip(replayable, replayed)
    }
    cases = []
    for trace in traces:
        fitness = fitness_by_key.get(trace.trace_key, 0.0)
        deviations = _deviations(trace, steps)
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
    for step in steps:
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
        {"activity": activity, "classification": _repeat_classification(activity), **values}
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
            "name": model_name,
            "steps": list(steps),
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
        "repeat_classification": _repeat_classification_totals(repeat_summary),
    }


# --- Batch 26.33: repeat classification, resources, anomalies, insights ---

_DESIGNED_REPEATS = frozenset({"Product Viewed", "Support Requested"})
_WAITING_REPEATS = frozenset({"Order Confirmed", "Order Shipped"})


def _repeat_classification(activity: str) -> str:
    """Why an activity repeats: by design (browsing, support),
    waiting/follow-up (status checks while an order is confirmed or
    in transit), or rework (everything else — the step had to be
    done again). A documented heuristic, labelled as such in the UI."""
    if activity in _DESIGNED_REPEATS:
        return "by_design"
    if activity in _WAITING_REPEATS:
        return "waiting_follow_up"
    return "rework"


def _repeat_classification_totals(repeat_summary: list[dict]) -> dict:
    totals = {"by_design": 0, "waiting_follow_up": 0, "rework": 0}
    for row in repeat_summary:
        totals[row["classification"]] += row["extra_occurrences"]
    return totals


def analyse_resources(traces: list[ProcessTrace]) -> dict:
    """Workload per resource (person/team) and handover network.
    Only computed when events carry a resource; otherwise an honest
    empty result with ``has_resource_data: false``. A resource is
    flagged overloaded when it handles at least 35% of all
    resource-tagged events and at least twice the median share."""
    per_resource: dict[str, dict] = {}
    handovers: dict[tuple[str, str], dict] = {}
    tagged = 0
    for trace in traces:
        previous_resource: str | None = None
        for event in trace.events:
            resource = (event.resource or "").strip()
            if not resource:
                continue
            tagged += 1
            entry = per_resource.setdefault(
                resource,
                {
                    "resource": resource,
                    "roles": set(),
                    "events": 0,
                    "cases": set(),
                    "activities": {},
                },
            )
            entry["events"] += 1
            entry["cases"].add(trace.case_id)
            entry["activities"][event.activity] = entry["activities"].get(event.activity, 0) + 1
            role = (event.attributes or {}).get("resource_role")
            if role:
                entry["roles"].add(str(role))
            if previous_resource and previous_resource != resource:
                edge = handovers.setdefault(
                    (previous_resource, resource),
                    {
                        "from_resource": previous_resource,
                        "to_resource": resource,
                        "count": 0,
                        "cases": set(),
                    },
                )
                edge["count"] += 1
                edge["cases"].add(trace.case_id)
            previous_resource = resource
    if not per_resource:
        return {"has_resource_data": False, "resources": [], "handovers": []}
    shares = [e["events"] / tagged for e in per_resource.values()]
    median_share = statistics.median(shares)
    resources = [
        {
            "resource": e["resource"],
            "roles": sorted(e["roles"]),
            "events": e["events"],
            "cases": len(e["cases"]),
            "workload_share": e["events"] / tagged,
            "top_activity": max(e["activities"], key=lambda a: (e["activities"][a], a)),
            "overloaded": (e["events"] / tagged) >= 0.35
            and (e["events"] / tagged) >= 2 * median_share,
        }
        for e in per_resource.values()
    ]
    resources.sort(key=lambda r: (-r["events"], r["resource"]))
    handover_rows = [
        {
            "from_resource": e["from_resource"],
            "to_resource": e["to_resource"],
            "count": e["count"],
            "cases": len(e["cases"]),
        }
        for e in handovers.values()
    ]
    handover_rows.sort(key=lambda h: (-h["count"], h["from_resource"], h["to_resource"]))
    return {"has_resource_data": True, "resources": resources, "handovers": handover_rows}


def analyse_anomalies(traces: list[ProcessTrace], conformance: dict) -> list[dict]:
    """Cases that stand out against the rest: duration at least twice
    the median, repeated steps, or several deviations. Reasons are
    codes the frontend translates; no case is invented."""
    if not traces:
        return []
    durations = {}
    for trace in traces:
        if trace.events:
            durations[trace.trace_key] = (
                _as_utc(trace.events[-1].timestamp) - _as_utc(trace.events[0].timestamp)
            ).total_seconds()
    median_duration = statistics.median(durations.values()) if durations else 0
    deviations_by_key = {c["trace_key"]: c["deviations"] for c in conformance.get("cases", [])}
    anomalies = []
    for trace in traces:
        reasons = []
        duration = durations.get(trace.trace_key, 0)
        if median_duration > 0 and duration >= 2 * median_duration and duration > median_duration:
            reasons.append("long_duration")
        counts: dict[str, int] = {}
        for activity in trace.activities:
            counts[activity] = counts.get(activity, 0) + 1
        if any(c > 1 for c in counts.values()):
            reasons.append("repeated_steps")
        deviations = deviations_by_key.get(trace.trace_key, [])
        if len(deviations) >= 3:
            reasons.append("many_deviations")
        if reasons:
            anomalies.append(
                {
                    "case_id": trace.case_id,
                    "trace_key": trace.trace_key,
                    "duration_seconds": float(duration),
                    "event_count": trace.event_count,
                    "deviation_count": len(deviations),
                    "reasons": reasons,
                }
            )
    anomalies.sort(key=lambda a: (-a["duration_seconds"], -a["deviation_count"], a["case_id"]))
    return anomalies[:10]


_STEP_URL_HINTS: tuple[tuple[str, str], ...] = (
    ("refund", "Refund Completed"),
    ("hoan-tien", "Refund Completed"),
    ("support", "Support Requested"),
    ("help", "Support Requested"),
    ("delivery", "Order Shipped"),
    ("shipping", "Order Shipped"),
    ("cart", "Added to Cart"),
    ("gio-hang", "Added to Cart"),
    ("checkout", "Checkout Started"),
    ("payment", "Payment Initiated"),
    ("thanh-toan", "Payment Initiated"),
    ("order", "Order Completed"),
    ("product", "Product Viewed"),
    ("san-pham", "Product Viewed"),
)


def dark_pattern_links(findings: list, bottlenecks: dict, conformance: dict) -> list[dict]:
    """Confirmed dark-pattern findings placed next to the process
    step their page URL points at, flagging overlap with a top
    bottleneck or a heavily skipped step. Co-occurrence only — this
    never claims the pattern caused the drop-off or the wait."""
    top_steps = set()
    for transition in bottlenecks.get("by_total_wait", [])[:3]:
        top_steps.add(transition["from_activity"])
        top_steps.add(transition["to_activity"])
    skipped = {
        row["activity"]
        for row in conformance.get("skipped_steps", [])
        if (row.get("share") or 0) >= 0.3
    }
    links = []
    for finding in findings:
        # Match only the page path, never the hostname: a domain such
        # as techshop-demo-trustcheckout.vercel.app contains
        # "checkout" and would otherwise map every page (product,
        # account, home) to Checkout Started. Token matching also
        # avoids accidental hits inside unrelated words.
        raw_url = (finding.page_url or "").strip()
        parse_target = raw_url if "://" in raw_url else f"//{raw_url}"
        path = unquote(urlparse(parse_target).path or "").lower()
        normalized_path = re.sub(r"[^a-z0-9]+", "-", path).strip("-")
        padded_path = f"-{normalized_path}-" if normalized_path else ""
        step = next(
            (
                s
                for hint, s in _STEP_URL_HINTS
                if f"-{hint}-" in padded_path
            ),
            None,
        )
        overlap = None
        if step in top_steps:
            overlap = "bottleneck"
        elif step in skipped:
            overlap = "drop_off"
        links.append(
            {
                "finding_id": str(finding.id),
                "title": finding.title,
                "category": str(
                    finding.category.value
                    if hasattr(finding.category, "value")
                    else finding.category
                ),
                "severity": str(
                    finding.severity.value
                    if hasattr(finding.severity, "value")
                    else finding.severity
                ),
                "page_url": finding.page_url,
                "matched_step": step,
                "overlap": overlap,
            }
        )
    return links


def build_insights(
    traces: list[ProcessTrace],
    bottlenecks: dict,
    conformance: dict,
    resources: dict,
    anomalies: list[dict],
    links: list[dict],
) -> dict:
    """Good/watch/poor verdict plus step-by-step recommendations as
    codes + parameters (the frontend owns the VI/EN wording). Every
    recommendation is grounded in a computed number above."""
    if not traces:
        return {"verdict": "no_data", "recommendations": []}
    fitness = conformance.get("overall_fitness")
    classification = conformance.get("repeat_classification", {})
    biggest = bottlenecks.get("biggest_total_transition")
    recommendations: list[dict] = []
    if biggest and (biggest.get("share_of_total_wait") or 0) >= 0.3:
        recommendations.append(
            {
                "code": "reduce_biggest_wait",
                "priority": "high",
                "params": {
                    "from_activity": biggest["from_activity"],
                    "to_activity": biggest["to_activity"],
                    "share": biggest["share_of_total_wait"],
                },
            }
        )
    if classification.get("rework", 0) > 0:
        recommendations.append(
            {
                "code": "reduce_rework",
                "priority": "medium",
                "params": {"count": classification["rework"]},
            }
        )
    overloaded = [r for r in resources.get("resources", []) if r["overloaded"]]
    if overloaded:
        recommendations.append(
            {
                "code": "rebalance_workload",
                "priority": "high",
                "params": {
                    "resource": overloaded[0]["resource"],
                    "share": overloaded[0]["workload_share"],
                },
            }
        )
    if anomalies:
        recommendations.append(
            {
                "code": "review_anomalous_cases",
                "priority": "medium",
                "params": {"count": len(anomalies)},
            }
        )
    overlapping = [link for link in links if link["overlap"]]
    if overlapping:
        recommendations.append(
            {
                "code": "review_dark_pattern_overlap",
                "priority": "high",
                "params": {"count": len(overlapping), "step": overlapping[0]["matched_step"]},
            }
        )
    if fitness is not None and fitness < 0.7:
        verdict = "poor"
    elif recommendations or (fitness is not None and fitness < 0.9):
        verdict = "watch"
    else:
        verdict = "good"
    return {"verdict": verdict, "recommendations": recommendations}


async def _compute_from_events(
    events: list[Event],
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    dataset: Dataset | None,
    start: datetime | None,
    end: datetime | None,
    timeout_minutes: int | None,
    findings: list | None = None,
) -> dict:
    traces = build_traces(events, timeout_minutes)
    dfg = discover_dfg(traces)
    bottlenecks = analyse_bottlenecks(traces)
    conformance = check_conformance(traces)
    resources = analyse_resources(traces)
    anomalies = analyse_anomalies(traces, conformance)
    links = dark_pattern_links(findings or [], bottlenecks, conformance)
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
        "bottlenecks": bottlenecks,
        "conformance": conformance,
        "case_times": analyse_case_times(traces),
        "insights": {
            **build_insights(traces, bottlenecks, conformance, resources, anomalies, links),
            "resources": resources,
            "anomalies": anomalies,
            "dark_pattern_links": links,
        },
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
    findings = list(
        (
            await db.execute(
                select(Finding)
                .join(DetectionRun, Finding.detection_run_id == DetectionRun.id)
                .where(
                    Finding.organization_id == organization_id,
                    DetectionRun.website_id == website_id,
                    Finding.status == FindingStatus.CONFIRMED,
                )
            )
        ).scalars()
    )
    return await _compute_from_events(
        events,
        organization_id,
        website_id,
        dataset,
        start,
        end,
        timeout_minutes,
        findings=findings,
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
                "insights": mining["insights"],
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
            "total_wait_seconds",
            a["bottlenecks"]["total_wait_seconds"],
            b["bottlenecks"]["total_wait_seconds"],
            higher_is_better=False,
        ),
        _metric(
            "rework_repeats",
            float(a["conformance"]["repeat_classification"]["rework"]),
            float(b["conformance"]["repeat_classification"]["rework"]),
            higher_is_better=False,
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
