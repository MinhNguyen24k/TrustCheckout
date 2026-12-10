"""Pydantic schemas for Process Mining (Phase 8, Workflow 7).

Every number in these responses is computed from stored events by
``app.services.process_mining_service`` — DFG and variants with PM4Py,
bottlenecks and deviation explanations in pure Python, conformance
fitness with PM4Py token-based replay. No demo or illustrative values.
"""

from __future__ import annotations

from pydantic import BaseModel


class DfgActivityResponse(BaseModel):
    activity: str
    events: int
    traces: int
    start_traces: int
    end_traces: int


class DfgEdgeResponse(BaseModel):
    from_activity: str
    to_activity: str
    count: int


class ActivityCountResponse(BaseModel):
    activity: str
    traces: int


class DfgResponse(BaseModel):
    activities: list[DfgActivityResponse]
    edges: list[DfgEdgeResponse]
    start_activities: list[ActivityCountResponse]
    end_activities: list[ActivityCountResponse]


class VariantResponse(BaseModel):
    activities: list[str]
    trace_count: int
    percentage: float | None
    trace_keys: list[str]


class BottleneckTransitionResponse(BaseModel):
    from_activity: str
    to_activity: str
    count: int
    median_seconds: float
    mean_seconds: float
    min_seconds: float
    max_seconds: float
    total_seconds: float = 0
    share_of_total_wait: float | None = None


class BottlenecksResponse(BaseModel):
    transitions: list[BottleneckTransitionResponse]
    slowest_transition: BottleneckTransitionResponse | None
    by_total_wait: list[BottleneckTransitionResponse] = []
    biggest_total_transition: BottleneckTransitionResponse | None = None
    total_wait_seconds: float = 0
    total_transitions: int


class DeviationResponse(BaseModel):
    type: str
    activity: str
    detail: str


class SkippedStepResponse(BaseModel):
    """How many cases never do one canonical funnel step (the
    conformance overlay on the DFG diagram). ``share`` is None when
    there are no cases at all."""

    activity: str
    cases: int
    share: float | None


class RepeatSummaryResponse(BaseModel):
    """Repeat aggregate for one activity: how many cases repeat it
    and how many extra occurrences that is."""

    activity: str
    traces_with_repeat: int
    extra_occurrences: int
    total_occurrences: int
    classification: str = "rework"


class ConformanceCaseResponse(BaseModel):
    case_id: str
    trace_key: str
    activities: list[str]
    fitness: float
    conforming: bool
    deviations: list[DeviationResponse]


class ReferenceModelResponse(BaseModel):
    name: str
    steps: list[str]
    method: str


class ConformanceResponse(BaseModel):
    reference_model: ReferenceModelResponse
    overall_fitness: float | None
    total_cases: int
    conforming_cases: int
    non_conforming_cases: int
    cases: list[ConformanceCaseResponse]
    non_conforming: list[ConformanceCaseResponse]
    skipped_steps: list[SkippedStepResponse]
    repeat_summary: list[RepeatSummaryResponse]
    repeat_classification: dict = {}


class ResourceResponse(BaseModel):
    resource: str
    roles: list[str]
    events: int
    cases: int
    workload_share: float
    top_activity: str
    overloaded: bool


class HandoverResponse(BaseModel):
    from_resource: str
    to_resource: str
    count: int
    cases: int


class ResourcesResponse(BaseModel):
    has_resource_data: bool
    resources: list[ResourceResponse]
    handovers: list[HandoverResponse]


class AnomalyResponse(BaseModel):
    case_id: str
    trace_key: str
    duration_seconds: float
    event_count: int
    deviation_count: int
    reasons: list[str]


class DarkPatternLinkResponse(BaseModel):
    finding_id: str
    title: str
    category: str
    severity: str
    page_url: str
    matched_step: str | None
    overlap: str | None


class RecommendationResponse(BaseModel):
    code: str
    priority: str
    params: dict


class InsightsResponse(BaseModel):
    verdict: str
    recommendations: list[RecommendationResponse]
    resources: ResourcesResponse
    anomalies: list[AnomalyResponse]
    dark_pattern_links: list[DarkPatternLinkResponse]


class CaseTimeBinResponse(BaseModel):
    from_seconds: float
    to_seconds: float
    count: int


class CaseTimesResponse(BaseModel):
    """Case durations (first → last event per trace) with a
    histogram, plus the average/median for the cases that reach
    Order Completed. Nulls when there are no cases."""

    total_cases: int
    completed_cases: int
    avg_seconds: float | None
    median_seconds: float | None
    avg_completed_seconds: float | None
    median_completed_seconds: float | None
    min_seconds: float | None
    max_seconds: float | None
    bins: list[CaseTimeBinResponse]


class ProcessMiningTotalsResponse(BaseModel):
    total_events: int
    total_cases: int
    total_traces: int
    total_transitions: int


class ProcessMiningBaseResponse(BaseModel):
    organization_id: str
    website_id: str
    dataset_id: str | None
    scope: dict
    method: dict
    totals: ProcessMiningTotalsResponse
    computed_at: str


class DfgEndpointResponse(ProcessMiningBaseResponse):
    dfg: DfgResponse


class VariantsEndpointResponse(ProcessMiningBaseResponse):
    variants: list[VariantResponse]


class BottlenecksEndpointResponse(ProcessMiningBaseResponse):
    bottlenecks: BottlenecksResponse


class ConformanceEndpointResponse(ProcessMiningBaseResponse):
    conformance: ConformanceResponse


class CaseTimesEndpointResponse(ProcessMiningBaseResponse):
    case_times: CaseTimesResponse


class InsightsEndpointResponse(ProcessMiningBaseResponse):
    insights: InsightsResponse


class SummaryEndpointResponse(ProcessMiningBaseResponse):
    """All Process Mining sections from one computation (batch
    26.47). The page previously called six section endpoints and
    each recomputed the full mining result; this returns the same
    sections after computing once."""

    dfg: DfgResponse
    variants: list[VariantResponse]
    bottlenecks: BottlenecksResponse
    conformance: ConformanceResponse
    case_times: CaseTimesResponse
    insights: InsightsResponse


class ComparisonMetricResponse(BaseModel):
    """One headline-metric diff between the two compared datasets.
    ``delta`` is always b − a. ``better`` is "a", "b", "tie" or None
    (either side missing, so no honest comparison exists).
    ``a_label``/``b_label`` name the metric's subject when a bare
    number is not enough (the slowest transition's "X → Y")."""

    key: str
    a_value: float | None
    b_value: float | None
    delta: float | None
    better: str | None
    higher_is_better: bool
    a_label: str | None
    b_label: str | None


class ComparisonSideResponse(BaseModel):
    """One side of a before/after comparison: the full mining
    computation for that dataset, plus the journey overall
    conversion for the same scope."""

    dataset_id: str
    dataset_name: str | None
    totals: ProcessMiningTotalsResponse
    overall_fitness: float | None
    overall_conversion: float | None
    avg_case_seconds: float | None
    avg_completed_seconds: float | None
    slowest_transition: BottleneckTransitionResponse | None
    variant_count: int
    dfg: DfgResponse
    variants: list[VariantResponse]
    bottlenecks: BottlenecksResponse
    conformance: ConformanceResponse
    case_times: CaseTimesResponse
    insights: InsightsResponse


class ComparisonEndpointResponse(BaseModel):
    organization_id: str
    website_id: str
    dataset_a: ComparisonSideResponse
    dataset_b: ComparisonSideResponse
    metrics: list[ComparisonMetricResponse]
    computed_at: str
