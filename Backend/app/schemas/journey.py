"""Pydantic schemas for Customer Journey Analytics (Phase 7, Workflow 6).

Every number in these responses is computed from stored events by
``app.services.journey_service`` — no demo or illustrative values.
"""

from __future__ import annotations

from pydantic import BaseModel


class FunnelStepResponse(BaseModel):
    step: int
    activity: str
    sessions_reached: int
    conversion_from_previous: float | None
    overall_conversion: float | None
    dropoff_sessions: int | None
    dropoff_rate: float | None


class TimeBetweenStepsResponse(BaseModel):
    from_activity: str
    to_activity: str
    median_seconds: float | None
    sessions: int


class AbandonmentStepResponse(BaseModel):
    step: int
    activity: str
    sessions_abandoned: int
    abandonment_rate: float | None


class AbandonmentResponse(BaseModel):
    top_abandonment_step: str | None
    steps: list[AbandonmentStepResponse]


class DurationsResponse(BaseModel):
    median_session_duration_seconds: float | None
    # Basis of the session median (batch 26.77): sessions with at
    # least two events, and the single-event sessions left out.
    measured_sessions: int = 0
    single_event_sessions: int = 0
    median_checkout_duration_seconds: float | None


class ActivityCountResponse(BaseModel):
    sessions: int
    events: int


class JourneyTotalsResponse(BaseModel):
    total_events: int
    total_cases: int
    total_sessions: int
    completed_sessions: int


class JourneyFunnelResponse(BaseModel):
    organization_id: str
    website_id: str
    dataset_id: str | None
    scope: dict
    funnel_definition: dict
    totals: JourneyTotalsResponse
    funnel: list[FunnelStepResponse]
    time_between_steps: list[TimeBetweenStepsResponse]
    abandonment: AbandonmentResponse
    durations: DurationsResponse
    activity_counts: dict[str, ActivityCountResponse]
    computed_at: str


class JourneySessionResponse(BaseModel):
    case_id: str
    session_index: int
    started_at: str
    ended_at: str
    duration_seconds: float
    event_count: int
    activities: list[str]
    funnel_steps_reached: int
    completed: bool
