"""Website / verification repositories (Phase 2).

All website queries are tenant-scoped by ``organization_id``; the
single-website lookups (``get_by_id``) deliberately do NOT check
membership — services load the website, then check membership of its
organization and raise 404 for non-members (so a website in another
org is indistinguishable from a missing one).
"""

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.website import (
    VerificationMethod,
    VerificationStatus,
    Website,
    WebsiteVerification,
)


class WebsiteRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def create(
        self, *, organization_id: uuid.UUID, name: str, url: str, domain: str,
        business_category: str | None = None, description: str | None = None,
    ) -> Website:
        website = Website(
            organization_id=organization_id,
            name=name,
            url=url,
            domain=domain,
            business_category=business_category,
            description=description,
        )
        self.db.add(website)
        self.db.flush()
        return website

    def get_by_id(self, website_id: uuid.UUID) -> Website | None:
        return self.db.get(Website, website_id)

    def get_by_domain(self, domain: str) -> Website | None:
        """Global lookup: the domain rule is global, not per-org."""
        return self.db.scalar(select(Website).where(Website.domain == domain.lower()))

    def list_for_org(
        self, org_id: uuid.UUID, *, status: str | None = None, skip: int = 0, limit: int = 20,
    ) -> tuple[list[Website], int]:
        query = select(Website).where(Website.organization_id == org_id)
        count_query = (
            select(func.count()).select_from(Website).where(Website.organization_id == org_id)
        )
        if status is not None:
            query = query.where(Website.status == status)
            count_query = count_query.where(Website.status == status)
        total = self.db.scalar(count_query) or 0
        items = list(
            self.db.scalars(query.order_by(Website.created_at.desc()).offset(skip).limit(limit))
        )
        return items, total

    def update(self, website: Website, **fields: object) -> Website:
        for key, value in fields.items():
            setattr(website, key, value)
        self.db.flush()
        return website


class WebsiteVerificationRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_website(self, website_id: uuid.UUID) -> WebsiteVerification | None:
        return self.db.scalar(
            select(WebsiteVerification).where(WebsiteVerification.website_id == website_id)
        )

    def upsert_start(
        self, *, website_id: uuid.UUID, method: VerificationMethod, token: str,
        expires_at: datetime,
    ) -> WebsiteVerification:
        """(Re)start verification: a fresh token resets attempts."""
        existing = self.get_by_website(website_id)
        if existing is not None:
            existing.method = method.value
            existing.token = token
            existing.status = VerificationStatus.PENDING_VERIFICATION.value
            existing.attempts = 0
            existing.last_error = None
            existing.verified_at = None
            existing.expires_at = expires_at
            self.db.flush()
            return existing
        record = WebsiteVerification(
            website_id=website_id,
            method=method.value,
            token=token,
            status=VerificationStatus.PENDING_VERIFICATION.value,
            attempts=0,
            expires_at=expires_at,
        )
        self.db.add(record)
        self.db.flush()
        return record

    def record_attempt(
        self, record: WebsiteVerification, *, success: bool, error: str | None = None,
        verified_at: datetime | None = None,
    ) -> WebsiteVerification:
        record.attempts += 1
        if success:
            record.status = VerificationStatus.VERIFIED.value
            record.verified_at = verified_at
            record.last_error = None
        else:
            record.last_error = error
            if record.attempts >= 5:
                record.status = VerificationStatus.VERIFICATION_FAILED.value
        self.db.flush()
        return record
