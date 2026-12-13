"""Pydantic schemas for Risk Assessment (Phase 9, Workflow 8).

Every number is computed from real Phase 6 findings, Phase 7
journey and Phase 8 process-mining data by
``app.services.risk_service`` — no demo or illustrative values. A
``score`` of ``null`` means the website had no usable input at all
(``status: "insufficient_data"``), not that it is safe.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class ComputeRiskRequest(BaseModel):
    dataset_id: uuid.UUID | None = None
    audit_job_id: uuid.UUID | None = None
    start: datetime | None = None
    end: datetime | None = None
    session_timeout_minutes: int = Field(default=30, ge=1, le=1440)


class RiskComponentsResponse(BaseModel):
    severity: float | None
    visibility: float | None
    user_control: float | None
    evidence_confidence: float | None
    weights_used: dict[str, float] = {}


class RiskAssessmentResponse(BaseModel):
    id: str
    organization_id: str
    website_id: str
    dataset_id: str | None
    audit_job_id: str | None
    formula_version: str
    formula: str
    score: float | None
    band: str | None
    status: str | None
    components: RiskComponentsResponse
    inputs: dict
    # Batch #25: the IMT profile computed from counted findings
    # (inputs.findings.imt), surfaced top-level for the risk card.
    # None for assessments computed before batch #25.
    imt: dict | None = None
    # Batch 26.78: Premium supplementary process-deviation summary.
    # Display-only, never part of the TRS score; None for
    # non-Premium organizations and older assessments.
    premium_supplementary: dict | None = None
    scope: dict
    computed_by_id: str | None
    # Batch 26.30: resolved so the UI shows a person, not a UUID.
    computed_by_name: str | None = None
    computed_by_email: str | None = None
    computed_at: str | None
    created_at: str | None


class RiskAssessmentListResponse(BaseModel):
    items: list[RiskAssessmentResponse]
    total: int
    page: int
    page_size: int
    pages: int
