"""Pydantic schemas for the Recommendation Engine (Phase 10, Workflow 9).

Every recommendation is generated from real Phase 6 findings, Phase 7
journey, Phase 8 process-mining and Phase 9 risk data by
``app.services.recommendation_service`` — no demo or invented
recommendations. A ``bps_score`` of ``null`` means no BPS component
had any input, not that the recommendation is unimportant.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field

from app.models.recommendations import RecommendationStatus


class GenerateRecommendationsRequest(BaseModel):
    dataset_id: uuid.UUID | None = None
    audit_job_id: uuid.UUID | None = None
    start: datetime | None = None
    end: datetime | None = None
    session_timeout_minutes: int = Field(default=30, ge=1, le=1440)


class RecommendationComponentsResponse(BaseModel):
    # Defaults: legacy rows may store an empty/partial components
    # dict; listing them must never 500 (batch 26.79).
    impact: float | None = None
    risk: float | None = None
    frequency: float | None = None
    feasibility: float | None = None
    weights_used: dict[str, float] = {}


class RecommendationResponse(BaseModel):
    id: str
    organization_id: str
    website_id: str
    risk_assessment_id: str | None
    source_type: str
    source_key: str
    title: str
    problem_description: str
    suggested_action: str
    expected_outcome: str
    status: str
    priority: str | None
    bps_score: float | None
    formula_version: str
    formula: str
    components: RecommendationComponentsResponse
    evidence: dict
    assignee_id: str | None
    due_date: str | None
    completed_at: str | None
    created_by_id: str | None
    created_at: str | None
    updated_at: str | None


class RecommendationListResponse(BaseModel):
    items: list[RecommendationResponse]
    total: int
    page: int
    page_size: int
    pages: int


class GenerateInputsResponse(BaseModel):
    confirmed_findings: int
    counted_findings: int
    risk_assessment_id: str | None
    trs_score: float | None
    total_sessions: int
    total_events: int
    top_abandonment_step: str | None
    overall_conversion: float | None
    slowest_transition: dict | None
    total_traces: int
    overall_fitness: float | None
    # Batch 26.78 Premium layer summary; default keeps older
    # payloads/clients valid.
    premium: dict = {}
    scope: dict


class GenerateRecommendationsResponse(BaseModel):
    created: list[RecommendationResponse]
    skipped: list[RecommendationResponse]
    inputs: GenerateInputsResponse


class ChangeStatusRequest(BaseModel):
    status: RecommendationStatus
    note: str | None = Field(default=None, max_length=1000)


class UpdateRecommendationRequest(BaseModel):
    assignee_id: uuid.UUID | None = None
    due_date: date | None = None
    title: str | None = Field(default=None, min_length=1, max_length=300)
    problem_description: str | None = Field(default=None, min_length=1)
    suggested_action: str | None = Field(default=None, min_length=1)
    expected_outcome: str | None = Field(default=None, min_length=1)


class RecommendationHistoryResponse(BaseModel):
    id: str
    recommendation_id: str
    from_status: str | None
    to_status: str
    changed_by_id: str | None
    note: str | None
    created_at: str | None


class RecommendationHistoryListResponse(BaseModel):
    items: list[RecommendationHistoryResponse]
    total: int
    page: int
    page_size: int
    pages: int


class DeleteRecommendationResponse(BaseModel):
    deleted: int
    status: str


class CleanupRecommendationsResponse(BaseModel):
    deleted: int
    cancelled: int
    rejected: int
