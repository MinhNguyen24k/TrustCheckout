"""Pydantic schemas for the Process Mining premium features
(batch 26.44). See ``app.services.process_premium_service`` for the
on/off semantics; every number in these responses is computed from
stored events / configured values — nothing is fabricated, and
estimates are labelled as estimates in the payload itself."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class PremiumFeaturesResponse(BaseModel):
    tracking: bool
    alerts: bool
    journey_segments: bool
    step_config: bool
    simulation: bool
    remediation: bool
    dark_pattern_impact: bool


class TrackingKeyInfoResponse(BaseModel):
    """Display-safe key and connection state — never the plain
    key or its hash.

    ``connection_status`` is deliberately evidence-based (batch
    26.54): creating a key is not a website connection. Only a
    successful authenticated ingest (``last_received_at``) proves
    the website has connected. A long gap since then is reported
    as freshness information, never inferred as disconnection.
    """

    connection_status: Literal[
        "premium_inactive",
        "no_key",
        "awaiting_connection",
        "connected",
    ] = "no_key"
    key_prefix: str | None = None
    key_created_at: datetime | None = None
    last_received_at: datetime | None = None
    last_used_at: datetime | None = None
    last_event_at: datetime | None = None


class StepConfigResponse(BaseModel):
    id: str
    activity: str
    sla_minutes: float | None = None
    cost_per_case: float | None = None
    owner_user_id: str | None = None
    sort_order: int = 0
    is_standard: bool = True


class ProcessAlertResponse(BaseModel):
    id: str
    type: str
    severity: str
    title: str
    detail: dict[str, Any] = Field(default_factory=dict)
    status: str
    created_at: datetime | None = None


class PremiumDataStatusResponse(BaseModel):
    event_count: int = 0
    case_count: int = 0
    latest_event_at: datetime | None = None


class PremiumOverviewResponse(BaseModel):
    organization_id: str
    website_id: str
    premium_enabled: bool
    features: PremiumFeaturesResponse
    website_verified: bool
    data_status: PremiumDataStatusResponse = Field(
        default_factory=PremiumDataStatusResponse
    )
    tracking_key: TrackingKeyInfoResponse
    recent_alerts: list[ProcessAlertResponse]
    step_configs: list[StepConfigResponse]


class TrackingKeyCreateResponse(BaseModel):
    """The plain key is returned exactly once, here."""

    tracking_key: str
    key_prefix: str
    snippet: str
    endpoint: str


class TrackingKeyRevokeResponse(BaseModel):
    revoked: bool


class TrackingEventIn(BaseModel):
    event_id: str = Field(min_length=1, max_length=200)
    case_id: str = Field(min_length=1, max_length=200)
    activity: str = Field(min_length=1, max_length=200)
    timestamp: datetime | None = None
    page_url: str | None = Field(default=None, max_length=2000)
    resource: str | None = Field(default=None, max_length=500)
    attributes: dict[str, Any] = Field(default_factory=dict)


class PageSnapshotIn(BaseModel):
    """Cleaned DOM snapshot of one page on the customer's own
    website, sent by the tracking snippet alongside (or instead
    of) events so Premium can scan it for dark patterns without
    the browser extension (batch 26.53). The snippet strips
    scripts/styles and input values before sending; the service
    caps the analysed size and never stores the HTML."""

    page_url: str = Field(min_length=1, max_length=2000)
    title: str | None = Field(default=None, max_length=500)
    html: str = Field(min_length=1, max_length=2_000_000)


class TrackingIngestRequest(BaseModel):
    events: list[TrackingEventIn] = Field(default_factory=list, max_length=100)
    page_snapshot: PageSnapshotIn | None = None


class DarkPatternScanResponse(BaseModel):
    page_url: str
    findings_created: int = 0
    findings_existing: int = 0
    error: str | None = None


class TrackingIngestResponse(BaseModel):
    accepted: int
    duplicates: int
    dataset_id: str | None = None
    dark_pattern_scan: DarkPatternScanResponse | None = None


class AlertsEvaluateResponse(BaseModel):
    created: list[ProcessAlertResponse]
    alerts: list[ProcessAlertResponse]
    thresholds: dict[str, Any]


class AlertsListResponse(BaseModel):
    alerts: list[ProcessAlertResponse]
    thresholds: dict[str, Any]


class StepConfigIn(BaseModel):
    activity: str = Field(min_length=1, max_length=200)
    sla_minutes: float | None = Field(default=None, gt=0)
    cost_per_case: float | None = Field(default=None, ge=0)
    owner_user_id: uuid.UUID | None = None
    sort_order: int = 0
    is_standard: bool = True


class StepConfigsUpdateRequest(BaseModel):
    step_configs: list[StepConfigIn] = Field(default_factory=list, max_length=100)


class StepConfigsResponse(BaseModel):
    step_configs: list[StepConfigResponse]


class JourneySegmentResponse(BaseModel):
    dimension: str
    value: str
    sessions: int
    completed_sessions: int
    conversion_rate: float | None = None


class DroppedSessionEventResponse(BaseModel):
    event_id: str
    activity: str
    timestamp: datetime
    page_url: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class DroppedSessionResponse(BaseModel):
    case_id: str
    session_index: int
    started_at: datetime
    ended_at: datetime
    last_activity: str | None = None
    funnel_steps_reached: int
    timeline: list[DroppedSessionEventResponse]


class JourneySegmentsResponse(BaseModel):
    organization_id: str
    website_id: str
    total_sessions: int
    completed_sessions: int
    conversion_rate: float | None = None
    segments: list[JourneySegmentResponse]
    dropped_sessions: list[DroppedSessionResponse]
    note: str


class SimulationRequest(BaseModel):
    from_activity: str = Field(min_length=1, max_length=200)
    to_activity: str = Field(min_length=1, max_length=200)
    wait_reduction_percent: float = Field(default=0, ge=0, le=100)
    remove_repeats: bool = False


class SimulationResponse(BaseModel):
    from_activity: str
    to_activity: str
    transition_count: int
    current_total_wait_seconds: float
    current_median_seconds: float | None = None
    wait_reduction_percent: float
    estimated_saved_seconds: float
    estimated_new_total_wait_seconds: float
    repeat_extra_occurrences: int
    estimated_repeat_saved_seconds: float
    cost_per_case: float | None = None
    estimated_cost_saved: float | None = None
    is_estimate: bool = True
    note: str


class RemediationRequest(BaseModel):
    alert_id: uuid.UUID | None = None
    due_in_days: int = Field(default=7, ge=1, le=365)


class RemediationResponse(BaseModel):
    created: bool
    recommendation_id: str
    title: str
    status: str
    assignee_id: str | None = None
    due_date: str | None = None
    source_key: str


class DarkPatternImpactItemResponse(BaseModel):
    finding_id: str
    title: str
    category: str
    severity: str
    status: str
    confidence: int
    is_preliminary: bool
    page_url: str
    matched_step: str | None = None
    # Null when the page cannot be tied to a process step: unknown,
    # not a misleading zero.
    cases_reached_step: int | None = None
    cases_dropped_after_step: int | None = None
    drop_rate_after_step: float | None = None
    average_order_value: float | None = None
    revenue_at_risk_estimate: float | None = None


class DarkPatternImpactSummaryResponse(BaseModel):
    total: int
    unreviewed: int
    confirmed: int
    dismissed: int
    false_positive: int
    evaluated: int
    confirmed_mapped_to_step: int
    confirmed_unmapped_to_step: int
    evaluated_mapped_to_step: int
    evaluated_unmapped_to_step: int


class DarkPatternImpactResponse(BaseModel):
    organization_id: str
    website_id: str
    average_order_value: float | None = None
    completed_cases_with_revenue: int
    summary: DarkPatternImpactSummaryResponse
    items: list[DarkPatternImpactItemResponse]
    is_estimate: bool = True
    note: str


# --- Process comparison (batch 26.59) -------------------------------------
# Backend returns stable codes only (issue types, possible-cause and
# recommended-action codes, assumption_code); the frontend localizes
# them. Activity names are the stored canonical activity values.

ProcessComparisonIssueType = Literal[
    "skipped_standard_step",
    "unexpected_step",
    "backward_or_repeat",
    "sla_breach",
    "bottleneck",
    "dark_pattern_drop",
    "dark_pattern_unmapped",
]
ProcessComparisonCauseCode = Literal[
    "standard_unrealistic",
    "standard_complex",
    "execution_not_followed",
    "customer_backtracking",
    "staff_rework",
    "dark_pattern_trust",
    "capacity_or_handoff",
    "unclear_information",
]
ProcessComparisonActionCode = Literal[
    "simplify_standard",
    "remove_or_merge_step",
    "enforce_or_train",
    "fix_navigation",
    "automate_handoff",
    "increase_capacity",
    "remove_dark_pattern",
    "clarify_information",
    "review_step",
    "map_dark_pattern_step",
]


class ProcessComparisonStandardStepResponse(BaseModel):
    activity: str
    sort_order: int
    sla_minutes: float | None = None
    cost_per_case: float | None = None
    owner_user_id: str | None = None
    is_standard: bool


class ProcessComparisonActualStepResponse(BaseModel):
    activity: str
    event_count: int
    case_count: int
    cases_reached: int
    cases_dropped_after: int
    drop_rate_after: float
    median_wait_into_seconds: float | None = None
    total_wait_into_seconds: float
    is_standard: bool
    standard_order: int | None = None


class ProcessComparisonTransitionResponse(BaseModel):
    from_activity: str
    to_activity: str
    count: int
    median_wait_seconds: float
    total_wait_seconds: float
    share_of_total_wait: float
    is_standard_transition: bool
    is_backward: bool
    is_repeat: bool


class ProcessComparisonSummaryResponse(BaseModel):
    standard_step_count: int
    actual_step_count: int
    skipped_standard_cases: int
    skipped_standard_rate: float | None = None
    unexpected_step_count: int
    backward_transition_count: int
    repeat_transition_count: int
    sla_breach_step_count: int
    issue_count: int
    highest_priority_issue_type: ProcessComparisonIssueType | None = None


class ProcessComparisonPredictedImpactResponse(BaseModel):
    scenario_reduction_rate: float
    estimated_saved_seconds: float | None = None
    estimated_cost_saved: float | None = None
    estimated_recovered_cases: float | None = None
    estimated_recovered_revenue: float | None = None
    assumption_code: str


class ProcessComparisonIssueResponse(BaseModel):
    id: str
    type: ProcessComparisonIssueType
    activity: str | None = None
    from_activity: str | None = None
    to_activity: str | None = None
    severity: Literal["high", "medium", "low"]
    priority_score: float
    priority_label: Literal["high", "medium", "low"]
    evidence: dict[str, str | bool | int | float | None] = Field(default_factory=dict)
    possible_causes: list[ProcessComparisonCauseCode]
    recommended_actions: list[ProcessComparisonActionCode]
    predicted_impact: ProcessComparisonPredictedImpactResponse
    owner_user_id: str | None = None
    finding_count: int = 0
    preliminary_finding_count: int = 0
    confirmed_finding_count: int = 0


class ProcessComparisonResponse(BaseModel):
    organization_id: str
    website_id: str
    has_standard_process: bool
    has_event_data: bool
    case_count: int
    event_count: int
    average_order_value: float | None = None
    completed_cases_with_revenue: int
    standard_steps: list[ProcessComparisonStandardStepResponse]
    actual_steps: list[ProcessComparisonActualStepResponse]
    transitions: list[ProcessComparisonTransitionResponse]
    summary: ProcessComparisonSummaryResponse
    issues: list[ProcessComparisonIssueResponse]
    note: str
