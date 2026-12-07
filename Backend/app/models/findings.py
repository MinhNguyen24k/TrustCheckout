"""Phase 6 detection models: DetectionRun and Finding (Workflow 4).

A DetectionRun is one pass of the rule engine over one completed
audit. A Finding is one rule match on one collected page. Findings
are **signals, not verdicts** (master prompt §3.3 / Workflow 4): a
finding starts as ``unreviewed`` and only a human reviewer may move
it to ``confirmed``, ``dismissed`` or ``false_positive``. Reviewed
findings are never re-created or deleted by a later detection run —
only unreviewed findings from earlier runs are superseded (see
``detection_service.run_detection``).

Status mapping to the master prompt's finding statuses:
``unreviewed`` = Potential, ``confirmed`` = Confirmed by Reviewer,
``dismissed`` = Rejected, ``false_positive`` = Rejected with the
reason that the signal was not a dark pattern.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, OrganizationScopedMixin


class PatternCategory(enum.StrEnum):
    # Mathur (2019) 7-type taxonomy, adopted in batch #25
    # (Witte et al. 2025, Eur. J. Marketing 59(13)). These seven
    # are the active categories emitted by the detection engine
    # (RULES_VERSION 7.0).
    SCARCITY = "scarcity"
    SNEAKING = "sneaking"
    URGENCY = "urgency"
    MISDIRECTION = "misdirection"
    SOCIAL_PROOF = "social_proof"
    FORCED_ACTION = "forced_action"
    OBSTRUCTION = "obstruction"
    # Deprecated: kept so findings stored before batch #25 keep
    # their original category — no stored finding is rewritten.
    # No rule in RULES_VERSION 7.0 emits these values any more:
    # hidden-cost rules moved to sneaking (Mathur: hidden costs
    # are a form of sneaking) and preselection rules moved to
    # forced_action. See docs/phase6/DECISIONS.md (batch #25).
    HIDDEN_COSTS = "hidden_costs"
    PRESELECTION = "preselection"


class Severity(enum.StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class FindingStatus(enum.StrEnum):
    UNREVIEWED = "unreviewed"
    CONFIRMED = "confirmed"
    DISMISSED = "dismissed"
    FALSE_POSITIVE = "false_positive"


class DetectionRunStatus(enum.StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


# A human may only move a finding out of "unreviewed". Reviewed
# findings are final: re-reviewing them would silently rewrite a
# human decision, so the API rejects it with 409.
REVIEWABLE_STATUSES = {FindingStatus.UNREVIEWED}


class DetectionRun(Base, OrganizationScopedMixin):
    """One detection pass over one audit job.

    ``rules_version`` pins the rule set that produced the findings
    (``detection_engine.RULES_VERSION``), so a finding can always be
    reproduced from the stored evidence + the rule version.
    """

    __tablename__ = "detection_runs"
    __table_args__ = (
        Index("ix_detection_run_organization_id", "organization_id"),
        Index("ix_detection_run_audit_job_id", "audit_job_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    audit_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("audit_jobs.id", ondelete="CASCADE"),
        # NULL for a browser scan (batch #13): the run was made from
        # HTML the user supplied, not from an audit job.
        nullable=True,
        index=True,
    )
    website_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("websites.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # Where the run came from: "audit" (detection over a completed
    # audit job) or "browser" (batch #13 — HTML supplied by the user
    # through the app form or the Chrome extension). Existing rows
    # are all audit runs.
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="audit")
    # Relative path of the submitted HTML under the storage root
    # ("browser-scans/<run-id>.html"), or NULL for audit runs.
    html_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    rules_version: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[DetectionRunStatus] = mapped_column(
        Enum(
            DetectionRunStatus,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=DetectionRunStatus.RUNNING,
    )
    pages_scanned: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    findings_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # Who triggered the run (manual trigger) or None for the
    # automatic run that follows an audit (see audit_runner).
    triggered_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    findings: Mapped[list[Finding]] = relationship(
        "Finding", back_populates="detection_run", cascade="all, delete-orphan"
    )


class Finding(Base, OrganizationScopedMixin):
    """One rule match on one collected audit page.

    ``confidence`` is a documented heuristic (see
    ``detection_engine.confidence_for``), not a probability and not a
    legal judgement. ``matched_text`` is the exact page text that
    triggered the rule; ``selector`` is the DOM element that held it;
    ``evidence_id`` points at the stored HTML snapshot, so the
    finding can always be checked against the original page.
    """

    __tablename__ = "findings"
    __table_args__ = (
        Index("ix_finding_organization_id", "organization_id"),
        Index("ix_finding_audit_job_id", "audit_job_id"),
        Index("ix_finding_category", "category"),
        Index("ix_finding_status", "status"),
        # One finding per (run, page, rule): the engine already
        # dedupes per page+rule, and this stops a re-run from
        # creating the same finding twice in the same run.
        UniqueConstraint(
            "detection_run_id", "audit_page_id", "rule_id", name="uq_finding_run_page_rule"
        ),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    detection_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("detection_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    audit_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("audit_jobs.id", ondelete="CASCADE"),
        # NULL for a browser-scan finding (batch #13).
        nullable=True,
        index=True,
    )
    audit_page_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("audit_pages.id", ondelete="CASCADE"),
        # NULL for a browser-scan finding (batch #13): no collected
        # page row exists for user-supplied HTML.
        nullable=True,
        index=True,
    )
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("audit_evidences.id", ondelete="SET NULL"),
        nullable=True,
    )
    page_url: Mapped[str] = mapped_column(String(2000), nullable=False)
    category: Mapped[PatternCategory] = mapped_column(
        Enum(
            PatternCategory,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    severity: Mapped[Severity] = mapped_column(
        Enum(
            Severity,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
    )
    rule_id: Mapped[str] = mapped_column(String(20), nullable=False)
    rule_name: Mapped[str] = mapped_column(String(200), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    matched_text: Mapped[str] = mapped_column(Text, nullable=False)
    selector: Mapped[str] = mapped_column(String(500), nullable=False)
    confidence: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[FindingStatus] = mapped_column(
        Enum(
            FindingStatus,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=FindingStatus.UNREVIEWED,
    )
    reviewed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)

    detection_run: Mapped[DetectionRun] = relationship("DetectionRun", back_populates="findings")
