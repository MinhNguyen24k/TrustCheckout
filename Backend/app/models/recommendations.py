"""Phase 10 recommendation models: Recommendation + RecommendationHistory
(Workflow 9).

A Recommendation is one prioritised, evidence-backed improvement action
for one website. It is always generated from real inputs — a confirmed
dark-pattern finding (Phase 6), a funnel drop-off (Phase 7), a
process-mining bottleneck (Phase 8) — and scored with the BPS formula
(``BPS-1.0``) against the latest risk assessment (Phase 9). The
``components`` and ``evidence`` JSON snapshots, together with
``formula_version``, are what make a stored priority reproducible:
apply ``BPS-1.0`` to the stored components.

Lifecycle (master prompt, Workflow 9): Draft → Pending Review →
Approved → In Progress → Completed, plus Rejected and Cancelled.
Every status change is recorded in ``RecommendationHistory`` with
the actor and an optional note, so a human approval is never
invisible. Completed / Rejected / Cancelled are terminal.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, OrganizationScopedMixin


class RecommendationStatus(enum.StrEnum):
    DRAFT = "draft"
    PENDING_REVIEW = "pending_review"
    APPROVED = "approved"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    REJECTED = "rejected"
    CANCELLED = "cancelled"


class RecommendationSource(enum.StrEnum):
    FINDING = "finding"
    JOURNEY = "journey"
    BOTTLENECK = "bottleneck"
    PREMIUM_ISSUE = "premium_issue"


# Statuses a recommendation may leave through a new generation: a
# completed / rejected / cancelled recommendation is finished business
# and does not block a fresh recommendation for the same source.
TERMINAL_STATUSES: frozenset[RecommendationStatus] = frozenset(
    {
        RecommendationStatus.COMPLETED,
        RecommendationStatus.REJECTED,
        RecommendationStatus.CANCELLED,
    }
)

# The documented lifecycle. A status not listed here has no outgoing
# transition (it is terminal). Pending Review may return to Draft so
# a reviewer can ask for rework without rejecting the idea outright.
VALID_TRANSITIONS: dict[RecommendationStatus, frozenset[RecommendationStatus]] = {
    RecommendationStatus.DRAFT: frozenset(
        {RecommendationStatus.PENDING_REVIEW, RecommendationStatus.CANCELLED}
    ),
    RecommendationStatus.PENDING_REVIEW: frozenset(
        {
            RecommendationStatus.DRAFT,
            RecommendationStatus.APPROVED,
            RecommendationStatus.REJECTED,
            RecommendationStatus.CANCELLED,
        }
    ),
    RecommendationStatus.APPROVED: frozenset(
        {RecommendationStatus.IN_PROGRESS, RecommendationStatus.CANCELLED}
    ),
    RecommendationStatus.IN_PROGRESS: frozenset(
        {RecommendationStatus.COMPLETED, RecommendationStatus.CANCELLED}
    ),
    RecommendationStatus.COMPLETED: frozenset(),
    RecommendationStatus.REJECTED: frozenset(),
    RecommendationStatus.CANCELLED: frozenset(),
}

# Approving or rejecting is a management decision (master prompt,
# Workflow 9: "Human approval is required before an improvement is
# treated as an approved business action"). Only Owner / Admin may
# make it; an Analyst may move a recommendation through the other
# transitions. Enforced in the service, not the router.
APPROVAL_ROLES: frozenset[str] = frozenset({"owner", "admin"})

# Batch 26.76: what may be deleted outright. A Draft can always be
# regenerated from the same evidence, and Cancelled / Rejected rows
# are old clutter beside their replacements. Work under review,
# approved or in progress must go through the lifecycle first
# (cancel / reject), and a Completed recommendation is the proof
# the work happened — it is never deletable.
DELETABLE_STATUSES: frozenset[RecommendationStatus] = frozenset(
    {
        RecommendationStatus.DRAFT,
        RecommendationStatus.CANCELLED,
        RecommendationStatus.REJECTED,
    }
)

# The bulk "delete old recommendations" cleanup removes exactly
# these — never Drafts (still actionable) and never Completed.
OLD_STATUSES: frozenset[RecommendationStatus] = frozenset(
    {RecommendationStatus.CANCELLED, RecommendationStatus.REJECTED}
)


class Recommendation(Base, OrganizationScopedMixin):
    """One improvement action, generated from real evidence.

    ``source_type`` / ``source_key`` identify the evidence the
    recommendation came from (``finding:<finding_id>``,
    ``journey:<activity>``, ``bottleneck:<from> -> <to>``) so a
    re-generation can skip an already-open recommendation for the
    same source instead of duplicating it. ``bps_score`` / ``priority``
    are ``None`` only when no BPS component had any input — in
    practice generation always supplies at least Impact, so a stored
    recommendation normally has a score.
    """

    __tablename__ = "recommendations"
    __table_args__ = (
        Index("ix_recommendation_organization_id", "organization_id"),
        Index("ix_recommendation_website_id", "website_id"),
        Index("ix_recommendation_status", "status"),
        Index("ix_recommendation_source_key", "source_key"),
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
    risk_assessment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("risk_assessments.id", ondelete="SET NULL"),
        nullable=True,
    )
    source_type: Mapped[RecommendationSource] = mapped_column(
        Enum(
            RecommendationSource,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
            # Explicit length with headroom: the original column was
            # VARCHAR(10) (longest value then, "bottleneck"), and
            # "premium_issue" (13 chars, batch 26.78) overflowed it on
            # PostgreSQL while SQLite silently ignored the length.
            # Migrations 0031/0032 widen the live column to match.
            length=20,
        ),
        nullable=False,
    )
    source_key: Mapped[str] = mapped_column(String(500), nullable=False)
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    problem_description: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_action: Mapped[str] = mapped_column(Text, nullable=False)
    expected_outcome: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[RecommendationStatus] = mapped_column(
        Enum(
            RecommendationStatus,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=RecommendationStatus.DRAFT,
    )
    # None means "no BPS component had any input", not "lowest priority".
    priority: Mapped[str | None] = mapped_column(String(20), nullable=True)
    bps_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    formula_version: Mapped[str] = mapped_column(String(20), nullable=False)
    components: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    evidence: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    assignee_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )


class RecommendationHistory(Base):
    """One lifecycle step: who moved a recommendation where, and why.

    ``from_status`` is ``None`` for the creation row (nothing → Draft).
    Rows are append-only; the service never updates or deletes them.
    """

    __tablename__ = "recommendation_history"
    __table_args__ = (Index("ix_recommendation_history_recommendation_id", "recommendation_id"),)

    recommendation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("recommendations.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_status: Mapped[str | None] = mapped_column(String(30), nullable=True)
    to_status: Mapped[str] = mapped_column(String(30), nullable=False)
    changed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
