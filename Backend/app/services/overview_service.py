"""Overview service (Phase 3): website-scoped and organisation-scoped
Business Overview, built ONLY from data that really exists.

Rules:
- Tenant isolation first: a non-member gets 404, exactly like the
  Phase 2 website/organisation services (a foreign organisation is
  indistinguishable from a missing one).
- Read-only for every role: ``websites:read`` /
  ``organizations:read`` are granted to all four roles (Owner,
  Admin, Analyst, Viewer), so any member can read the overview.
- No invented metrics: counts are COUNT(*) over real rows,
  ``pages_count`` is the real ``website_pages`` row count (still 0:
  Phase 5 collects pages into the audit-scoped ``audit_pages``
  table, not ``website_pages``), and future modules are listed
  under ``not_available`` instead of being reported as zeros.
"""

import uuid

from sqlalchemy.orm import Session

from app.models.organization import ActivityLog
from app.models.user import User
from app.repositories.overview import OverviewRepository
from app.repositories.website import WebsiteVerificationRepository
from app.schemas.overview import (
    ActivityItem,
    MembersByRole,
    OrganizationOverview,
    VerificationSummary,
    WebsiteOverview,
    WebsiteStatusCounts,
)
from app.schemas.website import WebsiteOut
from app.security.permissions import Role, require_permission
from app.services.organization_service import get_organization_for_member
from app.services.website_service import _get_website_for_user


def _to_activity_item(entry: ActivityLog, actor_email: str | None) -> ActivityItem:
    return ActivityItem(
        id=entry.id,
        action=entry.action,
        entity_type=entry.entity_type,
        entity_id=entry.entity_id,
        user_id=entry.user_id,
        actor_email=actor_email,
        created_at=entry.created_at,
    )


def get_website_overview(
    db: Session, *, website_id: uuid.UUID, user: User
) -> WebsiteOverview:
    """Website-scoped overview for one website the caller may see."""
    website, member = _get_website_for_user(db, website_id, user)
    require_permission(Role(member.role), "websites:read")
    repo = OverviewRepository(db)
    record = WebsiteVerificationRepository(db).get_by_website(website.id)
    activity = [
        _to_activity_item(entry, email)
        for entry, email in repo.recent_activity_for_website(website.id)
    ]
    return WebsiteOverview(
        website=WebsiteOut.model_validate(website),
        verification=(
            VerificationSummary.model_validate(record) if record is not None else None
        ),
        pages_count=repo.pages_count(website.id),
        recent_activity=activity,
    )


def get_organization_overview(
    db: Session, *, org_id: uuid.UUID, user: User
) -> OrganizationOverview:
    """Organisation-scoped overview: website/member counts and
    the organisation's recent activity."""
    org, member = get_organization_for_member(db, org_id, user)
    require_permission(Role(member.role), "organizations:read")
    repo = OverviewRepository(db)
    status_counts = repo.website_status_counts(org.id)
    role_counts = repo.members_by_role(org.id)
    activity = [
        _to_activity_item(entry, email)
        for entry, email in repo.recent_activity_for_org(org.id)
    ]
    return OrganizationOverview(
        organization_id=org.id,
        organization_name=org.name,
        websites=WebsiteStatusCounts(
            total=sum(status_counts.values()),
            pending_verification=status_counts.get("pending_verification", 0),
            verified=status_counts.get("verified", 0),
            verification_failed=status_counts.get("verification_failed", 0),
            suspended=status_counts.get("suspended", 0),
            archived=status_counts.get("archived", 0),
        ),
        members_total=sum(role_counts.values()),
        members_by_role=MembersByRole(
            owner=role_counts.get("owner", 0),
            admin=role_counts.get("admin", 0),
            analyst=role_counts.get("analyst", 0),
            viewer=role_counts.get("viewer", 0),
        ),
        recent_activity=activity,
    )
