"""Model registry — importing this package registers every model with
``Base.metadata`` (Alembic and ``create_all`` both rely on it)."""

from app.models.admin import AdminActionLog  # noqa: F401
from app.models.audit import (  # noqa: F401
    AuditEvidence,
    AuditJob,
    AuditJobStatus,
    AuditPage,
    AuditPageStatus,
    EvidenceKind,
)
from app.models.base import Base, OrganizationScopedMixin  # noqa: F401
from app.models.billing import (  # noqa: F401
    PaymentOrder,
    PaymentStatus,
    Plan,
    Subscription,
    SubscriptionStatus,
)
from app.models.data import (  # noqa: F401
    Dataset,
    Event,
    ImportError,
    ImportJob,
    ImportJobStatus,
)
from app.models.email import EmailLog, EmailLogStatus  # noqa: F401
from app.models.findings import (  # noqa: F401
    DetectionRun,
    DetectionRunStatus,
    Finding,
    FindingStatus,
    PatternCategory,
    Severity,
)
from app.models.identity import (  # noqa: F401
    EmailVerification,
    Organization,
    OrganizationMember,
    Role,
    Session,
    User,
)
from app.models.notifications import UserNotification  # noqa: F401
from app.models.process_premium import (  # noqa: F401
    ProcessAlert,
    ProcessStepConfig,
    TrackingKey,
)
from app.models.recommendations import (  # noqa: F401
    Recommendation,
    RecommendationHistory,
    RecommendationSource,
    RecommendationStatus,
)
from app.models.reports import (  # noqa: F401
    ActivityLog,
    OrganizationSettings,
    Report,
    ReportType,
)
from app.models.risk import RiskAssessment, RiskBand  # noqa: F401
from app.models.website import (  # noqa: F401
    VerificationMethod,
    Website,
    WebsiteStatus,
    WebsiteVerification,
)

__all__ = [
    "Base",
    "OrganizationScopedMixin",
    "User",
    "Organization",
    "OrganizationMember",
    "Role",
    "Session",
    "EmailVerification",
    "Website",
    "WebsiteStatus",
    "WebsiteVerification",
    "VerificationMethod",
    "Dataset",
    "ImportJob",
    "ImportJobStatus",
    "ImportError",
    "Event",
    "AuditJob",
    "AuditJobStatus",
    "AuditPage",
    "AuditPageStatus",
    "AuditEvidence",
    "EvidenceKind",
    "DetectionRun",
    "DetectionRunStatus",
    "Finding",
    "FindingStatus",
    "PatternCategory",
    "Severity",
    "RiskAssessment",
    "RiskBand",
    "Recommendation",
    "RecommendationHistory",
    "RecommendationStatus",
    "RecommendationSource",
    "Report",
    "ReportType",
    "OrganizationSettings",
    "ActivityLog",
    "Plan",
    "Subscription",
    "SubscriptionStatus",
    "PaymentOrder",
    "PaymentStatus",
    "EmailLog",
    "EmailLogStatus",
    "AdminActionLog",
    "UserNotification",
    "TrackingKey",
    "ProcessStepConfig",
    "ProcessAlert",
]
