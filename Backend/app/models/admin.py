"""Platform admin action log — admin panel (merged into the app).

``AdminActionLog`` is the append-only record of what a platform
superadmin did, and when. It is deliberately a SEPARATE table from
the per-organization ``ActivityLog`` (``app.models.reports``):
admin actions are platform-level and may have no organization
at all (e.g. editing a plan), so ``organization_id`` is nullable
here. Nothing in the application updates or deletes these rows.
"""

from __future__ import annotations

import uuid

from sqlalchemy import JSON, ForeignKey, Index, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class AdminActionLog(Base):
    __tablename__ = "admin_action_log"
    __table_args__ = (
        Index("ix_admin_action_log_action", "action"),
        Index("ix_admin_action_log_created_at", "created_at"),
        Index("ix_admin_action_log_actor", "actor_id"),
    )

    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # The organization the action concerned, if any (e.g. viewing an
    # org is not logged; only mutating admin actions are — see
    # app.services.admin_service).
    organization_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="SET NULL"), nullable=True
    )
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
