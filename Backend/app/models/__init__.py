"""SQLAlchemy models package (Phase 2).

Identity (User, EmailVerificationToken, Session), organizations
(Organization, OrganizationMember, ActivityLog) and websites
(Website, WebsiteVerification, WebsitePage). Importing this package
registers every model on ``Base.metadata`` — Alembic's ``env.py``
and the tests rely on that.
"""

from app.models.organization import ActivityLog, Organization, OrganizationMember
from app.models.user import EmailVerificationToken, Session, User
from app.models.website import (
    VerificationMethod,
    VerificationStatus,
    Website,
    WebsitePage,
    WebsiteStatus,
    WebsiteVerification,
)

__all__ = [
    "ActivityLog",
    "EmailVerificationToken",
    "Organization",
    "OrganizationMember",
    "Session",
    "User",
    "VerificationMethod",
    "VerificationStatus",
    "Website",
    "WebsitePage",
    "WebsiteStatus",
    "WebsiteVerification",
]
