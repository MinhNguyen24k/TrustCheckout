"""Phase 11 reports / settings models: Report, OrganizationSettings,
ActivityLog (Workflows 10 + 11).

A Report is a **stored snapshot**: ``content`` is the full report as
generated (risk, findings, journey, process-mining and recommendation
data copied in at generation time), so a report never changes when
later data changes — a reader can always trace it back to the data
it cites (master prompt, Workflow 10). Rows are never updated; a
new generation creates a new row.

OrganizationSettings is one row per organization (1:1). The
notification preferences record what the organization *wants* to
be told. All three toggles send real mail when opted in (see
``app.services.email_service``): ``notify_audit_completed`` on
audit finish, ``notify_risk_computed`` on risk computation, and
``notify_recommendation_approved`` on approval. (An older version
of this docstring said the latter two were stored preferences
only; the notify functions and their call sites were added after
that was written — batch #26.5 note, 2026-12-08.)

ActivityLog is append-only: one row per key action (audit created,
finding reviewed, risk computed, recommendation status changed,
report generated, settings updated). Rows are never updated or
deleted by the application.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, OrganizationScopedMixin


class ReportType(enum.StrEnum):
    AUDIT = "audit"
    DARK_PATTERN_FINDINGS = "dark_pattern_findings"
    CUSTOMER_JOURNEY = "customer_journey"
    PROCESS_MINING = "process_mining"
    RISK_ASSESSMENT = "risk_assessment"
    MANAGEMENT_SUMMARY = "management_summary"
    IMPROVEMENT_PROGRESS = "improvement_progress"
    # Batch 26.12: the single unified report — one report that
    # reads every feature's data (audit, findings, journey, process
    # mining, risk, recommendations) and narrates what it means,
    # where the problems are, why, and what to do first. The seven
    # old types stay valid for stored snapshots and the extension
    # per-scan flow; only the UI stops offering them for new reports.
    UNIFIED = "unified"


# Report types that need a website: the five single-source reports
# describe one website. Management summary and improvement progress
# may be generated org-wide (website_id null) or for one website.
WEBSITE_REQUIRED_TYPES: frozenset[ReportType] = frozenset(
    {
        ReportType.AUDIT,
        ReportType.DARK_PATTERN_FINDINGS,
        ReportType.CUSTOMER_JOURNEY,
        ReportType.PROCESS_MINING,
        ReportType.RISK_ASSESSMENT,
    }
)

REPORT_TYPE_LABELS: dict[ReportType, str] = {
    ReportType.AUDIT: "Website Audit Report",
    ReportType.DARK_PATTERN_FINDINGS: "Dark Pattern Findings Report",
    ReportType.CUSTOMER_JOURNEY: "Customer Journey Report",
    ReportType.PROCESS_MINING: "Process Mining Report",
    ReportType.RISK_ASSESSMENT: "Risk Assessment Report",
    ReportType.MANAGEMENT_SUMMARY: "Management Summary",
    ReportType.IMPROVEMENT_PROGRESS: "Improvement Progress Report",
    ReportType.UNIFIED: "Unified Report",
}


class Report(Base, OrganizationScopedMixin):
    """One generated report (a stored snapshot).

    ``status`` is always ``generated`` in this phase: generation is
    synchronous (the computations are the same on-demand ones Phases
    7–10 already run), so there is no queued/failed state to report.
    An asynchronous generation job is a later-phase concern, not a
    state invented here.
    """

    __tablename__ = "reports"
    __table_args__ = (
        # organization_id / website_id indexes come from the columns'
        # index=True (mixin / column definition) — do not add a second
        # explicit index with the same name, SQLite rejects it.
        Index("ix_report_type", "report_type"),
        Index("ix_report_generated_at", "generated_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    website_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("websites.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    report_type: Mapped[ReportType] = mapped_column(
        Enum(
            ReportType,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="generated")
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    # The full report, as generated. JSON snapshot — never mutated.
    content: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # Short key numbers for list views (a subset of content).
    summary: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    # Scope the report was generated from: website / dataset / audit
    # ids, date range, session timeout. Stored so the report is
    # reproducible from its inputs.
    scope: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    generated_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class OrganizationSettings(Base, OrganizationScopedMixin):
    """One settings row per organization.

    ``timezone`` is an IANA timezone name (validated with
    ``zoneinfo``). ``session_timeout_minutes`` is the default journey
    session timeout for this organization (Phase 7 default 30).
    ``default_language`` is ``vi`` or ``en``. ``notification_*``
    are the org's notification preferences (see the class
    docstring for which ones actually send an email).
    """

    __tablename__ = "organization_settings"
    # The organization_id (unique) index comes from the column's
    # index=True / unique=True — no second explicit index here.

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    timezone: Mapped[str] = mapped_column(String(80), nullable=False, default="Asia/Ho_Chi_Minh")
    session_timeout_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    default_language: Mapped[str] = mapped_column(String(5), nullable=False, default="vi")
    notify_audit_completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notify_risk_computed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notify_recommendation_approved: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )


class ActivityLog(Base, OrganizationScopedMixin):
    """One append-only activity-log entry.

    ``action`` is a stable string (see
    ``app.services.activity_log_service.ACTIONS``). ``entity_type``
    / ``entity_id`` identify what the action acted on (``audit_job``,
    ``finding``, ``risk_assessment``, ``recommendation``, ``report``,
    ``organization_settings``, ``organization_member``); ``detail``
    carries the small facts a reader needs (e.g. the new status).
    ``created_at`` is stamped client-side with microsecond precision
    (same reason as RecommendationHistory: the base model's server
    default is second-precision on SQLite, so same-second rows
    would otherwise have no deterministic order).
    """

    __tablename__ = "activity_log"
    __table_args__ = (
        # organization_id index comes from the column's index=True.
        Index("ix_activity_log_action", "action"),
        Index("ix_activity_log_created_at", "created_at"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
