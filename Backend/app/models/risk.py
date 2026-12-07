"""Phase 9 risk models: RiskAssessment (Workflow 8).

One row is one computed assessment for one website (optionally one
dataset / audit job) at one moment. Rows are **immutable history**:
re-computing creates a new row; the service never updates a stored
score, so a score change in a later formula version cannot silently
rewrite an earlier assessment (master prompt, Workflow 8). The
``components`` and ``inputs`` JSON snapshots, together with
``formula_version``, are what make a stored score reproducible.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, OrganizationScopedMixin


class RiskBand(enum.StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class RiskAssessment(Base, OrganizationScopedMixin):
    """A stored Transparency Risk Score (TRS) assessment.

    ``score`` / ``band`` are ``None`` when the website had no usable
    input at all (no findings source, no events) — that is recorded
    as ``insufficient_data``, never as 0, because 0 would claim the
    website was measured safe. ``components`` holds the four TRS
    components (each a float 0–100 or null when that input was
    missing); ``inputs`` holds the raw counts that produced them
    (finding counts by status/severity/category, pages scanned,
    funnel conversion, conformance fitness, slowest bottleneck).
    """

    __tablename__ = "risk_assessments"
    __table_args__ = (
        Index("ix_risk_assessment_organization_id", "organization_id"),
        Index("ix_risk_assessment_website_id", "website_id"),
        Index("ix_risk_assessment_computed_at", "computed_at"),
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
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="SET NULL"),
        nullable=True,
    )
    audit_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("audit_jobs.id", ondelete="SET NULL"),
        nullable=True,
    )
    formula_version: Mapped[str] = mapped_column(String(20), nullable=False)
    # None means "no usable input" (see module docstring), not "safe".
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    band: Mapped[str | None] = mapped_column(String(20), nullable=True)
    components: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    inputs: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    scope: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    computed_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
