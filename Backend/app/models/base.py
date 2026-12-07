"""SQLAlchemy base model.

Phase 1: only the base and the tenant-scoping mixin. No business tables
are created in Phase 1 — Phase 2 will add User / Organization /
OrganizationMember / Website here, all inheriting from ``Base``.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """All Phase 2+ entities inherit from this."""

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class OrganizationScopedMixin:
    """Mixin for every business entity in Phase 2+.

    Every business row belongs to exactly one organization; queries must
    always filter on ``organization_id``. Phase 1 only defines the column —
    no table uses it yet, and no code may read another organization's rows.
    """

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, index=True
    )
