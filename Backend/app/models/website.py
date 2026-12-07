"""Phase 2 website models: Website and WebsiteVerification (Workflow 2).

A website belongs to exactly one organization. ``domain`` is the
normalized host (lowercase, no port, no trailing slash) and is unique
per organization — the same domain may be registered by two different
organizations only if both can prove ownership, but within one
organization a duplicate is a 409. ``url`` is the full normalized URL
the user entered.

Verification (Phase 2, ownership/authorization only — no scanning; the
audit crawl is Phase 5): the user proves control of the site by either
publishing a meta tag on the homepage or a verification file under
``/.well-known/``. The token is a public proof string (like a Search
Console token): it is stored in plain text by design and is meant to be
published on the site. It is not a credential and must never be used as
one.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, OrganizationScopedMixin

if TYPE_CHECKING:
    from app.models.identity import Organization


class WebsiteStatus(enum.StrEnum):
    PENDING_VERIFICATION = "pending_verification"
    VERIFIED = "verified"
    VERIFICATION_FAILED = "verification_failed"
    SUSPENDED = "suspended"
    ARCHIVED = "archived"


class VerificationMethod(enum.StrEnum):
    META_TAG = "meta_tag"
    FILE = "file"


class Website(Base, OrganizationScopedMixin):
    __tablename__ = "websites"
    __table_args__ = (
        # Partial unique index: the same domain may be registered again
        # only after the previous row is archived. (A plain UNIQUE
        # constraint would block re-registration forever.)
        Index(
            "uq_website_org_domain_active",
            "organization_id",
            "domain",
            unique=True,
            postgresql_where=text("status != 'archived'"),
            sqlite_where=text("status != 'archived'"),
        ),
        Index("ix_website_domain", "domain"),
    )

    # Overrides OrganizationScopedMixin.organization_id to add the
    # ForeignKey the Organization <-> Website relationship needs. The
    # mixin intentionally has no FK (it is shared by entities whose
    # parent table differs), so each model declares its own.
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("organizations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    domain: Mapped[str] = mapped_column(String(253), nullable=False)
    category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[WebsiteStatus] = mapped_column(
        Enum(WebsiteStatus, native_enum=False, values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=WebsiteStatus.PENDING_VERIFICATION,
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    organization: Mapped[Organization] = relationship("Organization", back_populates="websites")
    verifications: Mapped[list[WebsiteVerification]] = relationship(
        "WebsiteVerification", back_populates="website", cascade="all, delete-orphan"
    )


class WebsiteVerification(Base):
    __tablename__ = "website_verifications"

    website_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("websites.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    method: Mapped[VerificationMethod] = mapped_column(
        Enum(VerificationMethod, native_enum=False, values_callable=lambda e: [m.value for m in e]),
        nullable=False,
    )
    # Public proof token — see module docstring. Published on the site.
    token: Mapped[str] = mapped_column(String(64), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    website: Mapped[Website] = relationship("Website", back_populates="verifications")
