"""Phase 5 audit models: AuditJob, AuditPage, AuditEvidence (Workflow 3).

An AuditJob is created for any registered, non-archived website —
own site or competitor's (2026-12-05, Alan's decision; ownership
verification is an optional proof only, never a precondition — see
audit_service). The worker collects pages with Playwright and
stores one AuditPage per collected URL plus one AuditEvidence row per
stored file (HTML snapshot, optionally a screenshot). Dark-pattern
detection does NOT happen here — Phase 6 reads these pages/evidence.

Job lifecycle (master prompt Workflow 3): queued → running →
completed / partially_completed / failed; a queued or running job may
be cancelled. ``partially_completed`` means at least one page was
collected but at least one page failed (or the crawl hit the page
limit mid-queue); ``failed`` means no page could be collected at all.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, OrganizationScopedMixin


class AuditJobStatus(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIALLY_COMPLETED = "partially_completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AuditPageStatus(enum.StrEnum):
    COLLECTED = "collected"
    FAILED = "failed"


class EvidenceKind(enum.StrEnum):
    HTML_SNAPSHOT = "html_snapshot"
    SCREENSHOT = "screenshot"


class AuditJob(Base, OrganizationScopedMixin):
    __tablename__ = "audit_jobs"
    __table_args__ = (
        Index("ix_audit_job_organization_id", "organization_id"),
        Index("ix_audit_job_website_id", "website_id"),
        Index("ix_audit_job_status", "status"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    website_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("websites.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Who started the audit. Kept nullable (SET NULL) so deleting a
    # user does not erase the audit history of their organization.
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    # The URL the crawl starts from. Defaults to the website URL; the
    # caller may give a same-domain sub-path instead.
    start_url: Mapped[str] = mapped_column(String(2000), nullable=False)
    # Frozen crawl configuration for this job: max_pages, max_depth,
    # capture_screenshots. Stored so the run is reproducible from the
    # row alone (master prompt §3.2).
    config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[AuditJobStatus] = mapped_column(
        Enum(
            AuditJobStatus,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=AuditJobStatus.QUEUED,
    )
    # 0–100. Updated after each page so the frontend can show progress.
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    pages_collected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pages_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # "rq" when the job went through the RQ worker, "inline" when it
    # ran synchronously in the API process (no Redis). See DECISIONS.md.
    execution_mode: Mapped[str | None] = mapped_column(String(20), nullable=True)

    pages: Mapped[list[AuditPage]] = relationship(
        "AuditPage", back_populates="audit_job", cascade="all, delete-orphan"
    )
    evidences: Mapped[list[AuditEvidence]] = relationship(
        "AuditEvidence", back_populates="audit_job", cascade="all, delete-orphan"
    )


class AuditPage(Base):
    """One URL the worker attempted to collect, in crawl order."""

    __tablename__ = "audit_pages"
    __table_args__ = (
        Index("ix_audit_page_audit_job_id", "audit_job_id"),
        Index("ix_audit_page_url", "audit_job_id", "url"),
    )

    audit_job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("audit_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    title: Mapped[str | None] = mapped_column(String(500), nullable=True)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    load_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    depth: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Position in the crawl (0 = start URL). Evidence files use this
    # number in their file names.
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[AuditPageStatus] = mapped_column(
        Enum(
            AuditPageStatus,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=AuditPageStatus.COLLECTED,
    )
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    audit_job: Mapped[AuditJob] = relationship("AuditJob", back_populates="pages")
    evidences: Mapped[list[AuditEvidence]] = relationship(
        "AuditEvidence", back_populates="audit_page", cascade="all, delete-orphan"
    )


class AuditEvidence(Base):
    """One stored file for one audit (and optionally one page).

    ``stored_filename`` is a path relative to STORAGE_PATH, e.g.
    ``audits/<job_id>/page-000.html``. The user-supplied URL is never
    used as a file name.
    """

    __tablename__ = "audit_evidences"
    __table_args__ = (Index("ix_audit_evidence_audit_job_id", "audit_job_id"),)

    audit_job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("audit_jobs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    audit_page_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("audit_pages.id", ondelete="CASCADE"),
        nullable=True,
    )
    kind: Mapped[EvidenceKind] = mapped_column(
        Enum(
            EvidenceKind,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    stored_filename: Mapped[str] = mapped_column(String(500), nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)

    audit_job: Mapped[AuditJob] = relationship("AuditJob", back_populates="evidences")
    audit_page: Mapped[AuditPage | None] = relationship("AuditPage", back_populates="evidences")
