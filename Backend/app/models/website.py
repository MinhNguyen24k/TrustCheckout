"""Website models (Phase 2): Website, WebsiteVerification, WebsitePage.

Website statuses (contract): pending_verification, verified,
verification_failed, suspended, archived. ``suspended`` exists in the
enum for later phases; Phase 2 never sets it.
"""

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin

if TYPE_CHECKING:  # only for the string-annotation relationships below
    from app.models.organization import Organization


class WebsiteStatus(str, enum.Enum):
    PENDING_VERIFICATION = "pending_verification"
    VERIFIED = "verified"
    VERIFICATION_FAILED = "verification_failed"
    SUSPENDED = "suspended"
    ARCHIVED = "archived"


class VerificationMethod(str, enum.Enum):
    META_TAG = "meta_tag"
    WELL_KNOWN_FILE = "well_known_file"


class VerificationStatus(str, enum.Enum):
    PENDING_VERIFICATION = "pending_verification"
    VERIFIED = "verified"
    VERIFICATION_FAILED = "verification_failed"


class Website(Base, TimestampMixin):
    """An e-commerce website an organization is allowed to audit.

    ``domain`` is the normalised host (lowercase, no trailing slash,
    no default port) and is UNIQUE GLOBALLY: the contract forbids the
    same domain being registered by two organizations, to prevent
    duplicate/unauthorized scanning of the same site.
    """

    __tablename__ = "websites"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    domain: Mapped[str] = mapped_column(String(255), unique=True, nullable=False, index=True)
    business_category: Mapped[str | None] = mapped_column(String(255), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=WebsiteStatus.PENDING_VERIFICATION.value
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    organization: Mapped["Organization"] = relationship(
        "Organization", back_populates="websites"
    )
    verification: Mapped["WebsiteVerification | None"] = relationship(
        "WebsiteVerification", back_populates="website", cascade="all, delete-orphan",
        uselist=False,
    )
    pages: Mapped[list["WebsitePage"]] = relationship(
        "WebsitePage", back_populates="website", cascade="all, delete-orphan"
    )


class WebsiteVerification(Base, TimestampMixin):
    """One verification record per website (current attempt state).

    ``token`` is a random token the site owner is asked to PUBLISH on
    their site (meta tag or well-known file), so storing it in clear
    is intentional — it is not a credential and is only useful together
    with control of the site. It is returned ONLY by the start
    endpoint, never by the GET verification endpoint.
    """

    __tablename__ = "website_verifications"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    website_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("websites.id", ondelete="CASCADE"), nullable=False, unique=True, index=True
    )
    method: Mapped[str] = mapped_column(
        String(32), nullable=False, default=VerificationMethod.META_TAG.value
    )
    token: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=VerificationStatus.PENDING_VERIFICATION.value
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    website: Mapped["Website"] = relationship("Website", back_populates="verification")


class WebsitePage(Base):
    """Minimal page record (Phase 2: no API yet — populated in Phase 5)."""

    __tablename__ = "website_pages"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    website_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("websites.id", ondelete="CASCADE"), nullable=False, index=True
    )
    url: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

    website: Mapped["Website"] = relationship("Website", back_populates="pages")
