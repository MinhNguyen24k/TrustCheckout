"""Phase 2 identity models: User, Organization, OrganizationMember, Session,
EmailVerification.

Tenant rule (Phase 0 §G, Workflow 1): every business row belongs to exactly
one organization and every query for org data filters on ``organization_id``.
``User`` is the only identity entity without an organization — a user joins
organizations through ``OrganizationMember``.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

if TYPE_CHECKING:
    from app.models.website import Website


class Role(enum.StrEnum):
    OWNER = "owner"
    ADMIN = "admin"
    # Deprecated (batch #14): Analyst is no longer assignable — new
    # memberships are admin or viewer only. The value and its
    # permission map entry stay so existing analyst memberships keep
    # working; do not remove the enum member without a data
    # migration for the rows that still carry it.
    ANALYST = "analyst"
    VIEWER = "viewer"


# Role → permissions. The API layer checks these, never the frontend.
# Phase 2 permissions (later phases extend the map, they do not replace it):
#   org.read, org.update, org.members.manage, org.members.invite,
#   overview.read (Phase 3 — every role, including Viewer),
#   website.create, website.read, website.update, website.archive,
#   import.create, import.read, dataset.read, dataset.delete (Phase 4),
#   audit.create, audit.read, audit.cancel (Phase 5). An Analyst may
#   run and cancel audits; a Viewer may only read them.
#   finding.read, finding.review, detection.run (Phase 6). An Analyst
#   may run detection and review findings; a Viewer may only read them.
#   journey.read (Phase 7 — every role, including Viewer; journey
#   analytics is read-only, there is nothing to write).
#   process_mining.read (Phase 8 — every role, including Viewer;
#   the existing mining views are read-only) and
#   process_mining.manage (batch 26.44 premium features — Owner /
#   Admin / Analyst; evaluating alerts and creating remediation
#   tasks writes data, so a Viewer may not). Tracking-key and
#   step-configuration writes additionally require org.update
#   (Owner / Admin) in the premium router.
#   risk.read (Phase 9 — every role, including Viewer) and
#   risk.compute (Phase 9 — Owner / Admin / Analyst; a Viewer may
#   read assessments but may not compute one).
#   recommendation.read (Phase 10 — every role, including Viewer),
#   recommendation.generate and recommendation.update (Phase 10 —
#   Owner / Admin / Analyst; a Viewer is read-only) and
#   recommendation.delete (batch 26.76 — Owner / Admin only;
#   deleting a Draft / Cancelled / Rejected recommendation or
#   cleaning up old ones is a management action, not an Analyst
#   one). Approving or
#   rejecting additionally requires Owner / Admin (see
#   app/models/recommendations.py APPROVAL_ROLES).
#   report.read and activity_log.read (Phase 11 — every role,
#   including Viewer; both are read-only), report.generate
#   (Phase 11 — Owner / Admin / Analyst; a Viewer may read reports
#   but may not generate one) and report.delete (batch 26.87 —
#   Owner / Admin only; a stored report snapshot is an audit
#   record, so removing one is a management action).
#   billing.read (Phase B — every role, including Viewer; billing
#   history and entitlements are read-only) and billing.purchase
#   (Phase B — Owner / Admin only; spending the organization's
#   money is not an Analyst action).
ROLE_PERMISSIONS: dict[Role, frozenset[str]] = {
    Role.OWNER: frozenset(
        {
            "org.read",
            "org.update",
            "org.members.manage",
            "org.members.invite",
            "overview.read",
            "website.create",
            "website.read",
            "website.update",
            "website.archive",
            "import.create",
            "import.read",
            "dataset.read",
            "dataset.delete",
            "audit.create",
            "audit.read",
            "audit.cancel",
            "finding.read",
            "finding.review",
            "detection.run",
            "journey.read",
            "process_mining.read",
            "process_mining.manage",
            "risk.read",
            "risk.compute",
            "recommendation.read",
            "recommendation.generate",
            "recommendation.update",
            "recommendation.delete",
            "report.read",
            "report.generate",
            "report.delete",
            "activity_log.read",
            "billing.read",
            "billing.purchase",
        }
    ),
    Role.ADMIN: frozenset(
        {
            "org.read",
            "org.update",
            "org.members.manage",
            "org.members.invite",
            "overview.read",
            "website.create",
            "website.read",
            "website.update",
            "website.archive",
            "import.create",
            "import.read",
            "dataset.read",
            "dataset.delete",
            "audit.create",
            "audit.read",
            "audit.cancel",
            "finding.read",
            "finding.review",
            "detection.run",
            "journey.read",
            "process_mining.read",
            "process_mining.manage",
            "risk.read",
            "risk.compute",
            "recommendation.read",
            "recommendation.generate",
            "recommendation.update",
            "recommendation.delete",
            "report.read",
            "report.generate",
            "report.delete",
            "activity_log.read",
            "billing.read",
            "billing.purchase",
        }
    ),
    Role.ANALYST: frozenset(
        {
            "org.read",
            "overview.read",
            "website.create",
            "website.read",
            "website.update",
            "import.create",
            "import.read",
            "dataset.read",
            "audit.create",
            "audit.read",
            "audit.cancel",
            "finding.read",
            "finding.review",
            "detection.run",
            "journey.read",
            "process_mining.read",
            "process_mining.manage",
            "risk.read",
            "risk.compute",
            "recommendation.read",
            "recommendation.generate",
            "recommendation.update",
            "report.read",
            "report.generate",
            "activity_log.read",
            "billing.read",
        }
    ),
    Role.VIEWER: frozenset(
        {
            "org.read",
            "overview.read",
            "website.read",
            "import.read",
            "dataset.read",
            "audit.read",
            "finding.read",
            "journey.read",
            "process_mining.read",
            "risk.read",
            "recommendation.read",
            "report.read",
            "activity_log.read",
            "billing.read",
        }
    ),
}


class User(Base):
    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # Null for Google-only accounts (no password was ever set).
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Platform superadmin: manages the whole platform (users, orgs,
    # plans, payments, health) via /api/v1/admin. This is a SEPARATE
    # concept from the per-organization roles (Owner/Admin/Analyst/
    # Viewer) — a superadmin does not need to belong to any
    # organization. Set only by the promote_admin.py CLI script;
    # there is no API to grant it and no default admin account.
    is_platform_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    memberships: Mapped[list[OrganizationMember]] = relationship(
        "OrganizationMember", back_populates="user", cascade="all, delete-orphan"
    )
    sessions: Mapped[list[Session]] = relationship(
        "Session", back_populates="user", cascade="all, delete-orphan"
    )

    @property
    def is_verified(self) -> bool:
        return self.email_verified_at is not None


class Organization(Base):
    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(200), nullable=False)
    slug: Mapped[str] = mapped_column(String(220), unique=True, nullable=False, index=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Who created the org (batch #14): set at creation, backfilled
    # from the earliest OWNER membership by migration 0017. Nullable
    # — orgs with no owner membership show "—".
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Creator snapshot (batch 26.67): name/email as recorded at
    # creation (backfilled by migration 0028 for creators who still
    # exist, refreshed when the creator account is deleted). Keeps
    # the historical creator visible in Admin after the account is
    # gone instead of collapsing into "unknown creator". Nullable —
    # orgs whose creator was already deleted before 0028 honestly
    # have no snapshot.
    created_by_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    created_by_email: Mapped[str | None] = mapped_column(String(320), nullable=True)

    members: Mapped[list[OrganizationMember]] = relationship(
        "OrganizationMember", back_populates="organization", cascade="all, delete-orphan"
    )
    websites: Mapped[list[Website]] = relationship(
        "Website", back_populates="organization", cascade="all, delete-orphan"
    )


class OrganizationMember(Base):
    __tablename__ = "organization_members"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id", name="uq_org_member"),
        Index("ix_org_member_user", "user_id"),
    )

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[Role] = mapped_column(
        Enum(Role, native_enum=False, values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        default=Role.VIEWER,
    )

    organization: Mapped[Organization] = relationship("Organization", back_populates="members")
    user: Mapped[User] = relationship("User", back_populates="memberships")

    def has_permission(self, permission: str) -> bool:
        return permission in ROLE_PERMISSIONS[self.role]


class Session(Base):
    """A refresh-token session. Only the SHA-256 hash of the refresh token
    is stored; the token itself is only ever held by the user's cookie."""

    __tablename__ = "sessions"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    refresh_token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Batch 26.86: why the session was revoked ("rotated", "logout",
    # "logout_all", "password_reset"). Only a recently *rotated*
    # token gets a short grace window on refresh, so a lost
    # rotation response or a second tab cannot strand the user;
    # an explicit logout is never resurrectable.
    revoked_reason: Mapped[str | None] = mapped_column(String(20), nullable=True)
    user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(45), nullable=True)

    user: Mapped[User] = relationship("User", back_populates="sessions")

    @property
    def is_usable(self) -> bool:
        # SQLite returns naive datetimes, PostgreSQL aware ones; treat a
        # naive value as UTC so the comparison is correct on both.
        expires = self.expires_at
        if expires.tzinfo is None:
            from datetime import UTC

            expires = expires.replace(tzinfo=UTC)
        return self.revoked_at is None and expires > datetime.now(UTC)


class EmailVerification(Base):
    """One row per verification email. Only the token hash is stored."""

    __tablename__ = "email_verifications"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PasswordReset(Base):
    """One row per password-reset email (batch #26.3).

    Same shape as EmailVerification: only the token hash is stored,
    the token expires after 1 hour, and it is single-use. Resetting
    the password also revokes every refresh session (see
    ``auth_service.reset_password``), so the session cannot be
    renewed — the stateless access JWT still works until its
    15-minute expiry, same as logout-all. Batch #26.4: using the
    link also verifies the email address, since it proves the
    same inbox ownership as a verification link.
    """

    __tablename__ = "password_resets"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
