"""Process Mining premium features (batch 26.44).

NEW capabilities layered on top of the existing Process Mining,
gated by the ``plans.process_mining_premium_enabled`` switch
(admin-editable, batch 26.45: on unlocks every premium feature,
off locks them all; the existing DFG / variants / bottlenecks /
conformance / case-times / insights / compare endpoints are NOT
gated on any plan): automatic event collection (tracking snippet
+ ingest), process alerts, journey segments / dropped-session
timelines, standard process step configuration (SLA / cost /
owner), simulation, automatic remediation tasks and dark-pattern
impact (dropped cases / revenue at risk estimate).

Tables:

* ``tracking_keys`` — one active ingest key per website. Only the
  SHA-256 hash is stored; the plain key is returned exactly once,
  when it is created/rotated. ``key_prefix`` (the first characters)
  is safe to display so an admin can tell which key is live.
* ``process_step_configs`` — the org's standard process: one row
  per step (activity) with its SLA, cost per case and owner.
* ``process_alerts`` — alerts raised by evaluating the real event
  data. ``dedupe_key`` is unique per organization + website so the
  same condition on the same day is stored (and notified) once.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, OrganizationScopedMixin


class TrackingKey(Base, OrganizationScopedMixin):
    """Ingest credential for the automatic-collection snippet.

    The plain key (``tc_live_...``) is shown once at creation; only
    its SHA-256 hash lives here, so a database leak does not leak a
    usable key. Rotating creates a new row and revokes the old one.
    """

    __tablename__ = "tracking_keys"
    __table_args__ = (
        Index("ix_tracking_key_organization_id", "organization_id"),
        Index("ix_tracking_key_website_id", "website_id"),
        Index("ix_tracking_key_key_hash", "key_hash"),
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
    # SHA-256 hex of the plain key — never the key itself.
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # First characters of the plain key, safe to display.
    key_prefix: Mapped[str] = mapped_column(String(20), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    @property
    def is_active(self) -> bool:
        return self.revoked_at is None


class ProcessStepConfig(Base, OrganizationScopedMixin):
    """One step of the org's standard process (premium).

    ``activity`` is the canonical activity name (normalised the
    same way imported/tracked events are). ``sla_minutes`` is the
    longest acceptable wait *into* this step (previous event →
    this step); ``cost_per_case`` is the org's own cost figure for
    one case passing the step, in the org's currency units — it is
    only ever used when the org configured it, never invented.
    ``owner_user_id`` is who is responsible for the step (must be a
    member of the organization; enforced in the service).
    """

    __tablename__ = "process_step_configs"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "website_id",
            "activity",
            name="uq_process_step_config_org_website_activity",
        ),
        Index("ix_process_step_config_organization_id", "organization_id"),
        Index("ix_process_step_config_website_id", "website_id"),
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
    activity: Mapped[str] = mapped_column(String(200), nullable=False)
    sla_minutes: Mapped[float | None] = mapped_column(Float, nullable=True)
    cost_per_case: Mapped[float | None] = mapped_column(Float, nullable=True)
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_standard: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ProcessAlert(Base, OrganizationScopedMixin):
    """One alert raised from the real event data (premium).

    ``detail`` carries the numbers and the threshold that fired, so
    the alert can always be explained. ``dedupe_key`` encodes
    day + type + step/transition and is unique per organization +
    website: re-evaluating the same day never duplicates an alert
    (or its notification).
    """

    __tablename__ = "process_alerts"
    __table_args__ = (
        UniqueConstraint(
            "organization_id",
            "website_id",
            "dedupe_key",
            name="uq_process_alert_org_website_dedupe",
        ),
        Index("ix_process_alert_organization_id", "organization_id"),
        Index("ix_process_alert_website_id", "website_id"),
        Index("ix_process_alert_status", "status"),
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
    # bottleneck_share | sla_breach | refund_rate | step_dropoff
    type: Mapped[str] = mapped_column(String(60), nullable=False)
    # low | medium | high
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    dedupe_key: Mapped[str] = mapped_column(String(300), nullable=False)
    # open | acknowledged | resolved (only "open" is produced today;
    # the column exists so triage states need no migration later).
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="open")
