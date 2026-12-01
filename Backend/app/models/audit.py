"""Website-audit models (Phase 5): AuditJob, AuditPage, Evidence, AuditFinding.

Conventions follow Phases 2/4: UUID primary keys, plain-string status
fields (the enums in this module are the source of truth), timestamptz
created_at/updated_at via TimestampMixin. ``organization_id`` is
denormalised onto AuditJob so tenant checks never need to join
through Website.

Audit runs are IMMUTABLE once they reach a terminal status
(completed / partially_succeeded / failed / cancelled): there is no
update endpoint, and the worker never re-opens a terminal job.
``WebsitePage`` (Phase 2, website-scoped) is left as-is; ``AuditPage``
is the audit-scoped record of one collected page.

Findings are OBJECTIVE observations only — no scores, no severity
numbers, no dark-pattern / trust-score judgements (those are later
phases). Check codes in Phase 5: ``missing_title``,
``missing_meta_description``, ``http_error`` (status >= 400),
``broken_link`` (an internal link that failed during the crawl).
Each finding links ``page_id`` and, where the page has a screenshot,
``evidence_id``.

Evidence files are never stored in the database — Evidence stores
only ``stored_path``, a relative path inside the storage adapter root
(``audits/<audit_id>/<page_id>/screenshot.png`` or
``.../snapshot.html``).
"""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin


class AuditJobStatus(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIALLY_SUCCEEDED = "partially_succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class AuditPageStatus(str, enum.Enum):
    PENDING = "pending"
    COLLECTED = "collected"
    FAILED = "failed"


class EvidenceKind(str, enum.Enum):
    SCREENSHOT = "screenshot"
    HTML_SNAPSHOT = "html_snapshot"
    TEXT_EXCERPT = "text_excerpt"


# Terminal statuses: the job (and its pages/findings) must not change.
TERMINAL_AUDIT_STATUSES: frozenset[str] = frozenset(
    {
        AuditJobStatus.COMPLETED.value,
        AuditJobStatus.PARTIALLY_SUCCEEDED.value,
        AuditJobStatus.FAILED.value,
        AuditJobStatus.CANCELLED.value,
    }
)


class AuditJob(Base, TimestampMixin):
    """One website-audit run.

    ``config`` is the frozen snapshot of the start request
    (start_url, max_pages, max_depth, allowed page types,
    per-page timeout), so a later change to defaults cannot change
    what an already-started run does. ``robots_respected`` records
    whether robots.txt was fetched and its Disallow rules honoured
    for this run.
    """

    __tablename__ = "audit_jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    website_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("websites.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=AuditJobStatus.QUEUED.value
    )
    progress: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    config: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    pages_collected: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pages_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    robots_respected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    pages: Mapped[list["AuditPage"]] = relationship(
        "AuditPage", back_populates="audit_job", cascade="all, delete-orphan"
    )
    findings: Mapped[list["AuditFinding"]] = relationship(
        "AuditFinding", back_populates="audit_job", cascade="all, delete-orphan"
    )
    evidence: Mapped[list["Evidence"]] = relationship(
        "Evidence", back_populates="audit_job", cascade="all, delete-orphan"
    )


class AuditPage(Base):
    """One page collected (or attempted) during an audit run."""

    __tablename__ = "audit_pages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    audit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("audit_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    website_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("websites.id", ondelete="CASCADE"), nullable=False, index=True
    )
    url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    status_code: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=AuditPageStatus.PENDING.value
    )
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    load_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    has_meta_description: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    forms_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    buttons_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    collected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    audit_job: Mapped["AuditJob"] = relationship("AuditJob", back_populates="pages")
    findings: Mapped[list["AuditFinding"]] = relationship(
        "AuditFinding", back_populates="page", cascade="all, delete-orphan"
    )
    evidence: Mapped[list["Evidence"]] = relationship(
        "Evidence", back_populates="page", cascade="all, delete-orphan"
    )


class Evidence(Base):
    """One stored piece of evidence for an audit (file on disk,
    metadata row here). ``page_id`` is null for job-level evidence;
    ``finding_id`` is null when the evidence is not tied to a single
    finding (e.g. a page screenshot that several findings share).

    ``finding_id`` is deliberately a plain UUID column, NOT a
    foreign key: AuditFinding.evidence_id already references
    Evidence, so a second FK would create a mutual FK cycle between
    the two tables. The link is maintained by the worker, which
    writes both sides in one commit.
    """

    __tablename__ = "audit_evidence"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    audit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("audit_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    page_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("audit_pages.id", ondelete="CASCADE"), nullable=True, index=True
    )
    finding_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    stored_path: Mapped[str] = mapped_column(Text, nullable=False)
    selector: Mapped[str | None] = mapped_column(String(512), nullable=True)
    excerpt_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    audit_job: Mapped["AuditJob"] = relationship("AuditJob", back_populates="evidence")
    page: Mapped["AuditPage | None"] = relationship("AuditPage", back_populates="evidence")


class AuditFinding(Base):
    """One objective check result on one page. ``check_code`` is one
    of the Phase 5 objective codes (see module docstring); ``message``
    is a plain-language observation, never a score or a judgement.
    ``evidence_id`` points at the page screenshot when one exists.
    """

    __tablename__ = "audit_findings"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    audit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("audit_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    page_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("audit_pages.id", ondelete="CASCADE"), nullable=False, index=True
    )
    check_code: Mapped[str] = mapped_column(String(64), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("audit_evidence.id", ondelete="SET NULL"),
        nullable=True, index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    audit_job: Mapped["AuditJob"] = relationship("AuditJob", back_populates="findings")
    page: Mapped["AuditPage"] = relationship("AuditPage", back_populates="findings")
    evidence: Mapped["Evidence | None"] = relationship("Evidence")
