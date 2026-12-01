"""Overview repositories (Phase 3).

Aggregate queries only — counts and recent activity. Every query
is tenant-scoped by ``organization_id`` (or by a website whose
organisation was already checked by the service layer). No query
here invents or estimates data: counts are ``COUNT(*)`` over real
rows, and activity is the append-only ActivityLog.
"""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.organization import ActivityLog, OrganizationMember
from app.models.user import User
from app.models.website import Website, WebsitePage

ACTIVITY_LIMIT = 10


class OverviewRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def website_status_counts(self, org_id: uuid.UUID) -> dict[str, int]:
        """{status: count} over the organisation's websites."""
        rows = self.db.execute(
            select(Website.status, func.count())
            .where(Website.organization_id == org_id)
            .group_by(Website.status)
        ).all()
        return {status: count for status, count in rows}

    def members_by_role(self, org_id: uuid.UUID) -> dict[str, int]:
        """{role: count} over the organisation's members."""
        rows = self.db.execute(
            select(OrganizationMember.role, func.count())
            .where(OrganizationMember.organization_id == org_id)
            .group_by(OrganizationMember.role)
        ).all()
        return {role: count for role, count in rows}

    def pages_count(self, website_id: uuid.UUID) -> int:
        """How many pages have been collected for a website.
        0 until the Phase 5 audit worker populates website_pages."""
        return self.db.scalar(
            select(func.count())
            .select_from(WebsitePage)
            .where(WebsitePage.website_id == website_id)
        ) or 0

    def recent_activity_for_org(
        self, org_id: uuid.UUID, limit: int = ACTIVITY_LIMIT,
    ) -> list[tuple[ActivityLog, str | None]]:
        """Newest activity rows for an organisation, with the
        actor's email (None when the user no longer exists)."""
        return list(
            self.db.execute(
                select(ActivityLog, User.email)
                .outerjoin(User, User.id == ActivityLog.user_id)
                .where(ActivityLog.organization_id == org_id)
                .order_by(ActivityLog.created_at.desc())
                .limit(limit)
            ).all()
        )

    def recent_activity_for_website(
        self, website_id: uuid.UUID, limit: int = ACTIVITY_LIMIT,
    ) -> list[tuple[ActivityLog, str | None]]:
        """Newest activity rows about one website (entity_type
        ``website`` and this website's id), with the actor's email."""
        return list(
            self.db.execute(
                select(ActivityLog, User.email)
                .outerjoin(User, User.id == ActivityLog.user_id)
                .where(
                    ActivityLog.entity_type == "website",
                    ActivityLog.entity_id == website_id,
                )
                .order_by(ActivityLog.created_at.desc())
                .limit(limit)
            ).all()
        )
