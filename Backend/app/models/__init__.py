"""SQLAlchemy models package (Phase 2).

Identity (User, EmailVerificationToken, Session), organizations
(Organization, OrganizationMember, ActivityLog) and websites
(Website, WebsiteVerification, WebsitePage). Importing this package
registers every model on ``Base.metadata`` — Alembic's ``env.py``
and the tests rely on that.
"""

from app.models.audit import (
    TERMINAL_AUDIT_STATUSES,
    AuditFinding,
    AuditJob,
    AuditJobStatus,
    AuditPage,
    AuditPageStatus,
    Evidence,
    EvidenceKind,
)
from app.models.data import (
    CANONICAL_FIELDS,
    REQUIRED_CANONICAL_FIELDS,
    DataQualityReport,
    Dataset,
    DatasetStatus,
    Event,
    FieldMapping,
    ImportJob,
    ImportJobStatus,
    ValidationError,
)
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
    "CANONICAL_FIELDS",
    "REQUIRED_CANONICAL_FIELDS",
    "TERMINAL_AUDIT_STATUSES",
    "ActivityLog",
    "AuditFinding",
    "AuditJob",
    "AuditJobStatus",
    "AuditPage",
    "AuditPageStatus",
    "DataQualityReport",
    "Dataset",
    "DatasetStatus",
    "EmailVerificationToken",
    "Event",
    "Evidence",
    "EvidenceKind",
    "FieldMapping",
    "ImportJob",
    "ImportJobStatus",
    "Organization",
    "OrganizationMember",
    "Session",
    "User",
    "ValidationError",
    "VerificationMethod",
    "VerificationStatus",
    "Website",
    "WebsitePage",
    "WebsiteStatus",
    "WebsiteVerification",
]
