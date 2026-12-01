"""Overview schemas (Phase 3, updated Phase 4).

Business Overview reports ONLY data that really exists in the
database: website/verification state, member counts and the
append-only ActivityLog. There is deliberately NO field for dark patterns, journeys,
scores or trends — those modules do not exist yet (Phases 6-10).
Datasets stopped being "not available" in Phase 4 (CSV import
exists now) and audits stopped being "not available" in Phase 5
(website audits exist now); both were removed from
``not_available``. Both overview responses still carry
``not_available``: the stable list of future modules, so the
frontend can show an honest "not yet available" section instead of
inventing numbers.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.schemas.website import WebsiteOut

# Future modules, named by their stable keys. The frontend renders
# these as "not yet available" — never as zero-valued metrics.
# Phase 4 removed "datasets": datasets now exist (CSV import).
# Phase 5 removed "audits": website audits now exist.
NOT_AVAILABLE_MODULES: list[str] = [
    "dark_patterns",
    "journeys",
    "billing",
]


class WebsiteStatusCounts(BaseModel):
    """Counts of an organisation's websites, by status. All counts
    are real rows in the ``websites`` table — nothing is estimated."""

    total: int = 0
    pending_verification: int = 0
    verified: int = 0
    verification_failed: int = 0
    suspended: int = 0
    archived: int = 0


class MembersByRole(BaseModel):
    """Counts of an organisation's members, by role."""

    owner: int = 0
    admin: int = 0
    analyst: int = 0
    viewer: int = 0


class ActivityItem(BaseModel):
    """One row of the append-only ActivityLog, with the actor's
    email resolved when the user still exists (``actor_email`` is
    None when the user was deleted — the log row itself survives)."""

    id: UUID
    action: str
    entity_type: str | None
    entity_id: UUID | None
    user_id: UUID | None
    actor_email: str | None = None
    created_at: datetime


class VerificationSummary(BaseModel):
    """Current verification record for a website, without the
    token (the token is returned only by the start endpoint)."""

    model_config = ConfigDict(from_attributes=True)

    method: str
    status: str
    attempts: int
    last_error: str | None
    verified_at: datetime | None
    expires_at: datetime | None


class WebsiteOverview(BaseModel):
    """Website-scoped overview: the website itself, its
    verification state, how many pages have been collected for it
    (0 until the Phase 5 audit worker populates ``website_pages``),
    and its recent activity."""

    website: WebsiteOut
    verification: VerificationSummary | None
    pages_count: int
    recent_activity: list[ActivityItem]
    not_available: list[str] = NOT_AVAILABLE_MODULES


class OrganizationOverview(BaseModel):
    """Organisation-scoped overview: website counts by status,
    member counts by role, and the organisation's recent activity."""

    organization_id: UUID
    organization_name: str
    websites: WebsiteStatusCounts
    members_total: int
    members_by_role: MembersByRole
    recent_activity: list[ActivityItem]
    not_available: list[str] = NOT_AVAILABLE_MODULES
