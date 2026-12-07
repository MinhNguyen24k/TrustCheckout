"""Pydantic schemas for the Business Overview (Phase 3).

Every number in the response is aggregated from real Phase 2 rows.
Modules whose data does not exist yet are ``ModuleStatus`` with
``status="not_implemented"`` and ``count=None`` — the API never invents
a KPI for them.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel

from app.schemas.websites import WebsiteResponse


class OrganizationSummary(BaseModel):
    id: str
    name: str
    slug: str


class WebsiteCounts(BaseModel):
    total: int
    by_status: dict[str, int]
    verified: int
    pending_verification: int
    verification_failed: int
    suspended: int
    archived: int
    # Null when the organization has no websites at all (no denominator).
    verified_percentage: float | None


class MemberCounts(BaseModel):
    total: int
    by_role: dict[str, int]


class VerificationAttemptSummary(BaseModel):
    website_id: str
    website_name: str
    domain: str
    website_status: str
    method: str
    attempts: int
    last_attempt_at: str | None
    verified_at: str | None
    last_error: str | None
    verified: bool


class VerificationSummary(BaseModel):
    total_attempts: int
    successful_verifications: int
    websites_with_attempts: int
    recent_attempts: list[VerificationAttemptSummary]


class ModuleStatus(BaseModel):
    status: Literal["not_implemented", "available"]
    phase: int
    label: str
    count: int | None = None


class OverviewResponse(BaseModel):
    organization: OrganizationSummary
    generated_at: str
    websites: WebsiteCounts
    members: MemberCounts
    recent_websites: list[WebsiteResponse]
    verification: VerificationSummary
    modules: dict[str, ModuleStatus]
