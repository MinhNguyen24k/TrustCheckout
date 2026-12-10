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
