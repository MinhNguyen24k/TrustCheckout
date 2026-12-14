"""Platform admin service — admin panel (merged into the app).

Everything here is read-only aggregation across ALL organizations
(the per-org services stay tenant-scoped; the admin panel is the
one place that deliberately looks across tenants) plus the
mutating admin actions: updating a plan's price/limits and user
management (create / edit / delete / lock-unlock / grant-revoke
platform admin, 2026-12-05 two-tier RBAC).

Rules:
- Every number is a real COUNT from the database. Nothing is
  invented, sampled or estimated.
- Changing a plan does NOT touch any subscription row: existing
  subscriptions keep their status and period (``start_at`` /
  ``end_at``). The plan row is the live definition — new purchases
  use the new price/limits, and a subscription's displayed plan
  reflects the current definition because it references the same
  row. See ``docs/admin/DECISIONS.md``.
- Deleting a plan (batch #23) is refused (409) for a seeded plan
  (``is_sample=True`` — the four sample plans, Free included:
  ``ensure_plans_seeded`` would recreate them, and Free is the
  implicit default for orgs with no subscription) and for any plan
  referenced by a Subscription or PaymentOrder row of any status
  (billing history must be preserved; the foreign keys are
  ``ondelete="RESTRICT"``). Only an admin-created plan nobody ever
  bought can be deleted.
- Admin subscription management (batch #23) never takes money:
  assigning a plan creates an Active subscription with no payment
  order, and is written both to the admin action log and to the
  org's own activity log (``subscription.changed``), so the
  customer sees it in their activity feed. Only an Active
  subscription can be edited or cancelled; cancelling sets
  ``status=cancelled`` immediately (the row is kept — billing
  history is never hard-deleted by an admin click).
- Mutating admin actions are written to ``AdminActionLog``
  (append-only, platform-level — separate from the per-org
  ``ActivityLog``).
- User-management guards (all enforced here, never in the
  frontend):
  - nobody can delete their own account;
  - nobody can lock their own account (it would lock the admin
    out of the panel with no one left to unlock them — another
    admin can lock an account, but never your own);
  - nobody can grant/revoke their own platform-admin flag;
  - the last platform admin can neither be deleted nor have the
    flag revoked (defense in depth: at the API level the
    self-guards fire first, because the only remaining admin is
    the actor — the last-admin checks still guard direct service
    calls and future callers);
  - a user who is the sole Owner of an organization cannot be
    deleted — the org would be left ownerless. Delete the
    organization first (``DELETE /admin/organizations/{id}``,
    batch #14), then the user.
- Deleting a user removes their org memberships and sessions
  (ORM cascades) and the database cascades email verifications;
  everything else that references a user (audit jobs, findings,
  orders, action log) is ``ondelete="SET NULL"``, so history is
  kept with the actor shown as unknown.
- Deleting an organization (batch #14) removes all of its data —
  see ``delete_organization`` — except billing history: a paid
  payment order or an active paid subscription blocks the delete
  (409), so money history is never destroyed by an admin click.
  Evidence files on disk under ``storage/uploads`` are left in
  place (they are not served, and the DB rows pointing at them
  are gone).
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1 import health as health_checks
from app.core.config import Settings
from app.core.security import hash_password
from app.models.admin import AdminActionLog
from app.models.audit import AuditEvidence, AuditJob, AuditPage
from app.models.billing import (
    BillingPeriod,
    PaymentOrder,
    PaymentStatus,
    Plan,
    Subscription,
    SubscriptionStatus,
)
from app.models.data import Dataset, Event, ImportError, ImportJob
from app.models.findings import DetectionRun, DetectionRunStatus, Finding
from app.models.identity import Organization, OrganizationMember, Role, User
from app.models.recommendations import Recommendation, RecommendationHistory
from app.models.reports import ActivityLog, OrganizationSettings, Report
from app.models.risk import RiskAssessment
from app.models.website import Website
from app.services import (
    activity_log_service,
    audit_service,
    billing_service,
    detection_service,
    journey_service,
    organization_service,
    process_mining_service,
    recommendation_service,
    report_service,
    risk_service,
)
from app.services.auth_service import normalize_email

logger = logging.getLogger(__name__)

# Stable action names for the admin action log.
ACTION_PLAN_CREATED = "admin.plan_created"
ACTION_PLAN_UPDATED = "admin.plan_updated"
ACTION_PLAN_DELETED = "admin.plan_deleted"
ACTION_PLAN_HIDDEN = "admin.plan_hidden"
ACTION_PLAN_UNHIDDEN = "admin.plan_unhidden"
ACTION_SUBSCRIPTION_ASSIGNED = "admin.subscription_assigned"
ACTION_SUBSCRIPTION_UPDATED = "admin.subscription_updated"
ACTION_SUBSCRIPTION_CANCELLED = "admin.subscription_cancelled"
ACTION_USER_CREATED = "admin.user_created"
ACTION_USER_UPDATED = "admin.user_updated"
ACTION_USER_DELETED = "admin.user_deleted"
ACTION_USER_LOCKED = "admin.user_locked"
ACTION_USER_UNLOCKED = "admin.user_unlocked"
ACTION_PLATFORM_ADMIN_GRANTED = "admin.platform_admin_granted"
ACTION_PLATFORM_ADMIN_REVOKED = "admin.platform_admin_revoked"
ACTION_ORGANIZATION_DELETED = "admin.organization_deleted"
ACTION_ORGANIZATION_OWNER_GRANTED = "admin.organization_owner_granted"
ACTION_ORGANIZATION_CREATOR_TRANSFERRED = "admin.organization_creator_transferred"

ACTIONS: frozenset[str] = frozenset(
    {
        ACTION_PLAN_CREATED,
        ACTION_PLAN_UPDATED,
        ACTION_PLAN_DELETED,
        ACTION_PLAN_HIDDEN,
        ACTION_PLAN_UNHIDDEN,
        ACTION_SUBSCRIPTION_ASSIGNED,
        ACTION_SUBSCRIPTION_UPDATED,
        ACTION_SUBSCRIPTION_CANCELLED,
        ACTION_USER_CREATED,
        ACTION_USER_UPDATED,
        ACTION_USER_DELETED,
        ACTION_USER_LOCKED,
        ACTION_USER_UNLOCKED,
        ACTION_PLATFORM_ADMIN_GRANTED,
        ACTION_PLATFORM_ADMIN_REVOKED,
        ACTION_ORGANIZATION_DELETED,
        ACTION_ORGANIZATION_OWNER_GRANTED,
        ACTION_ORGANIZATION_CREATOR_TRANSFERRED,
    }
)


def record_admin_action(
    db: AsyncSession,
    actor_id: uuid.UUID | None,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None = None,
    organization_id: uuid.UUID | None = None,
    detail: dict | None = None,
) -> AdminActionLog:
    """Append one admin action-log entry. Does not commit — the
    caller does, so the entry lives in the same transaction as the
    action it describes."""
    entry = AdminActionLog(
        actor_id=actor_id,
        organization_id=organization_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=detail or {},
        created_at=datetime.now(UTC),
    )
    db.add(entry)
    return entry


async def _count(db: AsyncSession, stmt) -> int:
    result = await db.execute(select(func.count()).select_from(stmt.subquery()))
    return int(result.scalar_one())


def _iso(value) -> str | None:
    return value.isoformat() if value is not None else None


# ---------------------------------------------------------------------------
# Overview
# ---------------------------------------------------------------------------


async def get_overview(db: AsyncSession) -> dict:
    """Real counts only — no invented numbers."""
    active_by_plan: dict[str, int] = {}
    rows = await db.execute(
        select(Plan.code, func.count())
        .join(Subscription, Subscription.plan_id == Plan.id)
        .where(Subscription.status == SubscriptionStatus.ACTIVE)
        .group_by(Plan.code)
    )
    for code, count in rows.all():
        active_by_plan[code] = int(count)

    orders_by_status: dict[str, int] = {}
    rows = await db.execute(select(PaymentOrder.status, func.count()).group_by(PaymentOrder.status))
    for status, count in rows.all():
        orders_by_status[status.value] = int(count)

    return {
        "users": await _count(db, select(User)),
        "verified_users": await _count(db, select(User).where(User.email_verified_at.is_not(None))),
        "platform_admins": await _count(db, select(User).where(User.is_platform_admin.is_(True))),
        "organizations": await _count(db, select(Organization)),
        # Organizations with no Subscription row at all: they never
        # bought a plan and run on the implicit Free plan (Free is
        # not materialised as a row — see docs/billing/DECISIONS.md).
        # Used by the admin Billing tab's empty state, so an empty
        # subscriptions list reads as "no paid plans yet" rather
        # than "broken".
        "organizations_on_free": int(
            (
                await db.execute(
                    select(func.count())
                    .select_from(Organization)
                    .where(
                        ~select(Subscription.id)
                        .where(Subscription.organization_id == Organization.id)
                        .exists()
                    )
                )
            ).scalar_one()
        ),
        "websites": await _count(db, select(Website)),
        "active_subscriptions_by_plan": active_by_plan,
        "payment_orders_by_status": orders_by_status,
        # Kept for API compatibility (full-audit backend and old rows
        # stay intact); the Overview UI no longer shows it — the
        # full-audit UI is hidden, so it sat at 0 next to real scans.
        "audit_jobs": await _count(db, select(AuditJob)),
        # Batch 26.73: completed dark-pattern scans, every source —
        # browser extension / pasted HTML, tracking auto-scan, and
        # audit detection if full audits return. Running/failed runs
        # are not completed scans and never count here.
        "completed_dark_pattern_scans": await _count(
            db, select(DetectionRun).where(DetectionRun.status == DetectionRunStatus.COMPLETED)
        ),
        "findings": await _count(db, select(Finding)),
    }


# ---------------------------------------------------------------------------
# Users
# ---------------------------------------------------------------------------


def user_response(user: User) -> dict:
    return {
        "id": str(user.id),
        "name": user.name,
        "email": user.email,
        "email_verified": user.email_verified_at is not None,
        "provider": "google" if user.google_sub else "email",
        "is_active": user.is_active,
        "is_platform_admin": bool(user.is_platform_admin),
        "created_at": _iso(user.created_at),
    }


async def list_users(db: AsyncSession, page: int, page_size: int) -> tuple[list[dict], int]:
    total = await _count(db, select(User))
    rows = await db.execute(
        select(User)
        .order_by(User.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return [user_response(u) for u in rows.scalars().all()], total


async def get_user_detail(db: AsyncSession, user_id: uuid.UUID) -> dict | None:
    user = await db.get(User, user_id)
    if user is None:
        return None
    memberships = (
        await db.execute(
            select(OrganizationMember, Organization)
            .join(Organization, Organization.id == OrganizationMember.organization_id)
            .where(OrganizationMember.user_id == user.id)
            .order_by(Organization.created_at.desc())
        )
    ).all()
    orgs = []
    for member, org in memberships:
        plan, subscription = await billing_service.get_current_plan(db, org.id)
        orgs.append(
            {
                "organization_id": str(org.id),
                "organization_name": org.name,
                "role": member.role.value,
                "plan_code": plan.code,
                "subscription_id": str(subscription.id) if subscription else None,
                "subscription_status": subscription.status.value if subscription else None,
                "subscription_billing_period": (
                    subscription.billing_period.value if subscription else None
                ),
                "subscription_end_at": _iso(subscription.end_at) if subscription else None,
            }
        )
    detail = user_response(user)
    detail["organizations"] = orgs
    return detail


# ---------------------------------------------------------------------------
# User management (2026-12-05, two-tier RBAC)
# ---------------------------------------------------------------------------


async def _count_platform_admins(db: AsyncSession) -> int:
    return await _count(db, select(User).where(User.is_platform_admin.is_(True)))


async def _sole_owner_orgs(db: AsyncSession, user_id: uuid.UUID) -> list[Organization]:
    """Organizations where ``user_id`` is the ONLY Owner. Deleting
    such a user would leave the org ownerless."""
    rows = await db.execute(
        select(OrganizationMember, Organization)
        .join(Organization, Organization.id == OrganizationMember.organization_id)
        .where(
            OrganizationMember.user_id == user_id,
            OrganizationMember.role == Role.OWNER,
        )
    )
    sole: list[Organization] = []
    for _member, org in rows.all():
        owners = await _count(
            db,
            select(OrganizationMember).where(
                OrganizationMember.organization_id == org.id,
                OrganizationMember.role == Role.OWNER,
            ),
        )
        if owners <= 1:
            sole.append(org)
    return sole


async def create_user(
    db: AsyncSession, actor_id: uuid.UUID, name: str, email: str, password: str
) -> dict:
    """Create a user directly. The account is created verified and
    active and belongs to no organization yet — the user creates
    their org at first login, like a normal registration."""
    email = normalize_email(email)
    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail="An account with this email already exists")
    user = User(
        email=email,
        name=name.strip(),
        password_hash=hash_password(password),
        email_verified_at=datetime.now(UTC),
        is_active=True,
    )
    db.add(user)
    await db.flush()
    record_admin_action(
        db,
        actor_id,
        ACTION_USER_CREATED,
        "user",
        user.id,
        detail={"email": user.email, "name": user.name},
    )
    await db.commit()
    await db.refresh(user)
    return user_response(user)


async def update_user(
    db: AsyncSession, user_id: uuid.UUID, actor_id: uuid.UUID, patch: dict
) -> dict | None:
    """Edit name and/or email. Changing the email resets email
    verification — the new address was never verified, so the user
    must verify it before signing in again."""
    user = await db.get(User, user_id)
    if user is None:
        return None
    changes: dict = {}
    if patch.get("name") is not None:
        name = patch["name"].strip()
        if name and name != user.name:
            changes["name"] = {"from": user.name, "to": name}
            user.name = name
    if patch.get("email") is not None:
        email = normalize_email(patch["email"])
        if email != user.email:
            existing = await db.execute(select(User).where(User.email == email, User.id != user.id))
            if existing.scalar_one_or_none() is not None:
                raise HTTPException(
                    status_code=409, detail="An account with this email already exists"
                )
            changes["email"] = {"from": user.email, "to": email}
            user.email = email
            user.email_verified_at = None
    record_admin_action(
        db,
        actor_id,
        ACTION_USER_UPDATED,
        "user",
        user.id,
        detail={"email": user.email, "changes": changes},
    )
    await db.commit()
    await db.refresh(user)
    return user_response(user)


async def delete_user(db: AsyncSession, user_id: uuid.UUID, actor_id: uuid.UUID) -> dict | None:
    """Delete a user. Guards: not yourself, not the last platform
    admin, not a sole Owner of any organization. Returns the
    deleted user's id and email (the row itself is gone)."""
    user = await db.get(User, user_id)
    if user is None:
        return None
    if user.id == actor_id:
        raise HTTPException(status_code=409, detail="You cannot delete your own account")
    if user.is_platform_admin and await _count_platform_admins(db) <= 1:
        raise HTTPException(status_code=409, detail="Cannot delete the last platform admin")
    sole = await _sole_owner_orgs(db, user.id)
    if sole:
        names = ", ".join(org.name for org in sole)
        raise HTTPException(
            status_code=409,
            detail=(
                "Cannot delete this user: they are the sole Owner of "
                f"{names}. Add another Owner first."
            ),
        )
    email, name = user.email, user.name
    # Batch 26.67: refresh the creator snapshot on orgs this user
    # created, so Admin keeps showing who created them (marked as
    # a deleted account) after created_by_id is nulled by the FK.
    created_orgs = (
        (await db.execute(select(Organization).where(Organization.created_by_id == user.id)))
        .scalars()
        .all()
    )
    for created_org in created_orgs:
        created_org.created_by_name = name
        created_org.created_by_email = email
    record_admin_action(
        db,
        actor_id,
        ACTION_USER_DELETED,
        "user",
        user.id,
        detail={"email": email, "name": name},
    )
    await db.delete(user)
    await db.commit()
    return {"id": str(user_id), "email": email}


async def set_user_active(
    db: AsyncSession, user_id: uuid.UUID, actor_id: uuid.UUID, is_active: bool
) -> dict | None:
    """Lock (``is_active=False``) or unlock an account. A locked
    account cannot log in and its refresh tokens stop working.
    Nobody can lock their own account."""
    user = await db.get(User, user_id)
    if user is None:
        return None
    if user.id == actor_id and not is_active:
        raise HTTPException(status_code=409, detail="You cannot lock your own account")
    user.is_active = is_active
    record_admin_action(
        db,
        actor_id,
        ACTION_USER_LOCKED if not is_active else ACTION_USER_UNLOCKED,
        "user",
        user.id,
        detail={"email": user.email},
    )
    await db.commit()
    await db.refresh(user)
    return user_response(user)


async def set_platform_admin(
    db: AsyncSession, user_id: uuid.UUID, actor_id: uuid.UUID, is_platform_admin: bool
) -> dict | None:
    """Grant or revoke the platform superadmin flag. Guards: not
    your own flag, and the last platform admin cannot be revoked."""
    user = await db.get(User, user_id)
    if user is None:
        return None
    if user.id == actor_id:
        raise HTTPException(
            status_code=409, detail="You cannot change your own platform-admin flag"
        )
    if user.is_platform_admin and not is_platform_admin and await _count_platform_admins(db) <= 1:
        raise HTTPException(status_code=409, detail="Cannot revoke the last platform admin")
    user.is_platform_admin = is_platform_admin
    record_admin_action(
        db,
        actor_id,
        ACTION_PLATFORM_ADMIN_GRANTED if is_platform_admin else ACTION_PLATFORM_ADMIN_REVOKED,
        "user",
        user.id,
        detail={"email": user.email},
    )
    await db.commit()
    await db.refresh(user)
    return user_response(user)


async def promote_bootstrap_admins(db: AsyncSession, emails: list[str]) -> list[str]:
    """Promote verified, active users listed in
    ``PLATFORM_ADMIN_EMAILS`` (deploy bootstrap — the CLI needs a
    server shell, which PaaS deploys do not reliably offer).
    Unknown, unverified or inactive emails are skipped silently;
    already-admins stay admins. Returns the emails promoted in
    this call. Commits only when at least one promotion happened."""
    promoted: list[str] = []
    for email in emails:
        normalized = normalize_email(email)
        if not normalized:
            continue
        result = await db.execute(select(User).where(User.email == normalized))
        user = result.scalar_one_or_none()
        if user is None or not user.is_verified or not user.is_active:
            logger.info(
                "PLATFORM_ADMIN_EMAILS: skipping %s (unknown, unverified or inactive)",
                normalized,
            )
            continue
        if user.is_platform_admin:
            continue
        user.is_platform_admin = True
        promoted.append(normalized)
    if promoted:
        await db.commit()
    return promoted


# ---------------------------------------------------------------------------
# Organizations
# ---------------------------------------------------------------------------


async def _org_summary(db: AsyncSession, org: Organization) -> dict:
    plan, subscription = await billing_service.get_current_plan(db, org.id)
    members = await _count(
        db,
        select(OrganizationMember).where(OrganizationMember.organization_id == org.id),
    )
    websites = await _count(db, select(Website).where(Website.organization_id == org.id))
    creator = None
    if org.created_by_id is not None:
        creator_user = await db.get(User, org.created_by_id)
        if creator_user is not None:
            creator = {
                "id": str(creator_user.id),
                "name": creator_user.name,
                "email": creator_user.email,
                "account_deleted": False,
            }
    if creator is None and (org.created_by_name or org.created_by_email):
        # Batch 26.67: creator account is gone — fall back to the
        # snapshot so the org stays grouped under its real creator.
        creator = {
            "id": None,
            "name": org.created_by_name or org.created_by_email,
            "email": org.created_by_email or "",
            "account_deleted": True,
        }
    return {
        "id": str(org.id),
        "name": org.name,
        "slug": org.slug,
        "members": members,
        "websites": websites,
        "plan_code": plan.code,
        "subscription_id": str(subscription.id) if subscription else None,
        "subscription_status": subscription.status.value if subscription else None,
        "subscription_billing_period": (
            subscription.billing_period.value if subscription else None
        ),
        "subscription_end_at": _iso(subscription.end_at) if subscription else None,
        "created_at": _iso(org.created_at),
        # Batch #14/26.67: who created the org (snapshot with
        # account_deleted=True when the creator account is gone;
        # None only when truly unknown).
        "created_by": creator,
    }


async def list_organizations(db: AsyncSession, page: int, page_size: int) -> tuple[list[dict], int]:
    total = await _count(db, select(Organization))
    rows = await db.execute(
        select(Organization)
        .order_by(Organization.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    orgs = rows.scalars().all()
    return [await _org_summary(db, org) for org in orgs], total


async def get_organization_detail(db: AsyncSession, org_id: uuid.UUID) -> dict | None:
    org = await db.get(Organization, org_id)
    if org is None:
        return None
    members = (
        await db.execute(
            select(OrganizationMember, User)
            .join(User, User.id == OrganizationMember.user_id)
            .where(OrganizationMember.organization_id == org.id)
            .order_by(User.email)
        )
    ).all()
    websites = (
        (
            await db.execute(
                select(Website)
                .where(Website.organization_id == org.id)
                .order_by(Website.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    entitlements = await billing_service.get_entitlements(db, org.id)
    plan = entitlements["plan"]
    subscription = entitlements["subscription"]
    detail = await _org_summary(db, org)
    detail["description"] = org.description
    detail["member_list"] = [
        {
            "user_id": str(user.id),
            "name": user.name,
            "email": user.email,
            "role": member.role.value,
        }
        for member, user in members
    ]
    detail["website_list"] = [
        {
            "id": str(w.id),
            "name": w.name,
            "url": w.url,
            "status": w.status.value,
            "created_at": _iso(w.created_at),
        }
        for w in websites
    ]
    detail["entitlements"] = {
        "plan": billing_service.plan_response(plan),
        "subscription": billing_service.subscription_response(subscription, plan),
        "websites_used": entitlements["websites_used"],
        "websites_limit": entitlements["websites_limit"],
        "browser_scans_used_this_month": entitlements["browser_scans_used_this_month"],
        "browser_scans_limit": entitlements["browser_scans_limit"],
    }
    return detail


async def grant_organization_owner(
    db: AsyncSession, org_id: uuid.UUID, actor_id: uuid.UUID, email: str
) -> dict | None:
    """Grant Owner of an organization to an existing account
    (batch 26.66, platform admin only — enforced by the router).

    Adds the user as a member when they are not one yet, or
    promotes an existing member to Owner. This unblocks deleting
    a sole-Owner user when the organization itself cannot be
    deleted because paid billing history must be preserved; it
    never touches billing rows or the delete guards. Returns None
    when the organization does not exist; 404 when no account has
    the given email. Idempotent for an existing Owner (no change,
    no duplicate log rows). Both the admin action log and the
    organization's own activity log record an actual grant.
    """
    org = await db.get(Organization, org_id)
    if org is None:
        return None
    target_email = normalize_email(email)
    result = await db.execute(select(User).where(User.email == target_email))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "No TrustCheckout account exists for this email; the person must register first."
            ),
        )
    member_result = await db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org.id,
            OrganizationMember.user_id == user.id,
        )
    )
    member = member_result.scalar_one_or_none()
    previous_role = member.role.value if member is not None else None
    changed = previous_role != Role.OWNER.value
    if changed:
        if member is None:
            member = OrganizationMember(organization_id=org.id, user_id=user.id, role=Role.OWNER)
            db.add(member)
        else:
            member.role = Role.OWNER
        record_admin_action(
            db,
            actor_id,
            ACTION_ORGANIZATION_OWNER_GRANTED,
            "organization",
            org.id,
            organization_id=org.id,
            detail={
                "name": org.name,
                "email": user.email,
                "user_id": str(user.id),
                "previous_role": previous_role,
                "role": Role.OWNER.value,
            },
        )
        activity_log_service.record(
            db,
            org.id,
            actor_id,
            activity_log_service.ACTION_MEMBER_ADDED
            if previous_role is None
            else activity_log_service.ACTION_MEMBER_ROLE_CHANGED,
            "organization_member",
            user.id,
            {
                "email": user.email,
                "role": Role.OWNER.value,
                "previous_role": previous_role,
                "source": "platform_admin",
            },
        )
        await db.commit()
    return {
        "organization_id": str(org.id),
        "organization_name": org.name,
        "user_id": str(user.id),
        "name": user.name,
        "email": user.email,
        "role": Role.OWNER.value,
        "previous_role": previous_role,
        "changed": changed,
    }


async def transfer_organization_creator(
    db: AsyncSession, org_id: uuid.UUID, actor_id: uuid.UUID, email: str
) -> dict | None:
    """Transfer the recorded creator of an organization (batch 26.97).

    Platform admin only. Sets created_by_id/name/email to an existing
    account and ensures that account is an Owner, so a legacy
    organization whose creator account was deleted before snapshots
    existed leaves the unknown-creator group. Billing history and
    organization data are untouched; the transfer is admin-logged
    with the previous creator snapshot.
    """
    org = await db.get(Organization, org_id)
    if org is None:
        return None
    target_email = normalize_email(email)
    result = await db.execute(select(User).where(User.email == target_email))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=404,
            detail=(
                "No TrustCheckout account exists for this email; the person must register first."
            ),
        )
    previous = {
        "id": str(org.created_by_id) if org.created_by_id else None,
        "name": org.created_by_name,
        "email": org.created_by_email,
    }
    changed = org.created_by_id != user.id
    member_result = await db.execute(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == org.id,
            OrganizationMember.user_id == user.id,
        )
    )
    member = member_result.scalar_one_or_none()
    if member is None:
        db.add(OrganizationMember(organization_id=org.id, user_id=user.id, role=Role.OWNER))
        changed = True
    elif member.role != Role.OWNER:
        member.role = Role.OWNER
        changed = True
    if changed:
        org.created_by_id = user.id
        org.created_by_name = user.name
        org.created_by_email = user.email
        record_admin_action(
            db,
            actor_id,
            ACTION_ORGANIZATION_CREATOR_TRANSFERRED,
            "organization",
            org.id,
            organization_id=org.id,
            detail={
                "name": org.name,
                "email": user.email,
                "user_id": str(user.id),
                "previous_creator": previous,
            },
        )
        await db.commit()
    return {
        "organization_id": str(org.id),
        "organization_name": org.name,
        "user_id": str(user.id),
        "name": user.name,
        "email": user.email,
        "changed": changed,
    }


async def delete_organization(
    db: AsyncSession, org_id: uuid.UUID, actor_id: uuid.UUID
) -> dict | None:
    """Delete an organization and all of its data. Guards (409):
    the org has a paid payment order, or an active paid (non-free)
    subscription — billing history must be preserved, so money
    history is never destroyed by an admin click. Pending/failed
    orders and expired/cancelled/free subscriptions do not block.

    The org-scoped rows are deleted explicitly, children first:
    SQLite does not enforce FK cascades in this app (no
    ``PRAGMA foreign_keys=ON``), so deleting the org row alone
    would orphan them there; Postgres would cascade, but explicit
    deletes behave identically on both. EmailLog rows are left
    alone (delivery history; ``organization_id`` is a plain column
    with no FK) and the admin action log keeps the record of this
    delete. Evidence files on disk under ``storage/uploads`` are
    left in place — they are not served, and the DB rows pointing
    at them are gone.
    """
    org = await db.get(Organization, org_id)
    if org is None:
        return None

    paid_order = await db.execute(
        select(PaymentOrder.id)
        .where(
            PaymentOrder.organization_id == org.id,
            PaymentOrder.status == PaymentStatus.PAID,
        )
        .limit(1)
    )
    if paid_order.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot delete organization {org.name}: it has paid "
                "payment orders. Billing history must be preserved."
            ),
        )
    active_paid = await db.execute(
        select(Subscription.id)
        .join(Plan, Plan.id == Subscription.plan_id)
        .where(
            Subscription.organization_id == org.id,
            Subscription.status == SubscriptionStatus.ACTIVE,
            Plan.code != billing_service.FREE_PLAN_CODE,
        )
        .limit(1)
    )
    if active_paid.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot delete organization {org.name}: it has an "
                "active paid subscription. Billing history must be "
                "preserved."
            ),
        )

    job_ids = select(AuditJob.id).where(AuditJob.organization_id == org.id)
    rec_ids = select(Recommendation.id).where(Recommendation.organization_id == org.id)
    import_job_ids = select(ImportJob.id).where(ImportJob.organization_id == org.id)
    for stmt in (
        delete(RecommendationHistory).where(RecommendationHistory.recommendation_id.in_(rec_ids)),
        delete(Recommendation).where(Recommendation.organization_id == org.id),
        delete(Finding).where(Finding.organization_id == org.id),
        delete(DetectionRun).where(DetectionRun.organization_id == org.id),
        delete(AuditEvidence).where(AuditEvidence.audit_job_id.in_(job_ids)),
        delete(AuditPage).where(AuditPage.audit_job_id.in_(job_ids)),
        delete(AuditJob).where(AuditJob.organization_id == org.id),
        delete(Event).where(Event.organization_id == org.id),
        delete(ImportError).where(ImportError.import_job_id.in_(import_job_ids)),
        delete(ImportJob).where(ImportJob.organization_id == org.id),
        delete(Dataset).where(Dataset.organization_id == org.id),
        delete(RiskAssessment).where(RiskAssessment.organization_id == org.id),
        delete(Report).where(Report.organization_id == org.id),
        delete(ActivityLog).where(ActivityLog.organization_id == org.id),
        delete(OrganizationSettings).where(OrganizationSettings.organization_id == org.id),
        delete(PaymentOrder).where(PaymentOrder.organization_id == org.id),
        delete(Subscription).where(Subscription.organization_id == org.id),
        delete(Website).where(Website.organization_id == org.id),
        delete(OrganizationMember).where(OrganizationMember.organization_id == org.id),
    ):
        await db.execute(stmt)

    name = org.name
    record_admin_action(
        db,
        actor_id,
        ACTION_ORGANIZATION_DELETED,
        "organization",
        org.id,
        organization_id=org.id,
        detail={"name": name},
    )
    await db.delete(org)
    await db.commit()
    return {"id": str(org_id), "name": name}


# ---------------------------------------------------------------------------
# Subscriptions + payment orders
# ---------------------------------------------------------------------------


async def list_subscriptions(
    db: AsyncSession,
    page: int,
    page_size: int,
    plan_code: str | None = None,
    status: str | None = None,
) -> tuple[list[dict], int]:
    stmt = (
        select(Subscription, Plan, Organization)
        .join(Plan, Plan.id == Subscription.plan_id)
        .join(Organization, Organization.id == Subscription.organization_id)
    )
    if plan_code is not None:
        stmt = stmt.where(Plan.code == plan_code)
    if status is not None:
        stmt = stmt.where(Subscription.status == status)
    total = await _count(db, stmt)
    rows = await db.execute(
        stmt.order_by(Subscription.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = []
    for subscription, plan, org in rows.all():
        item = billing_service.subscription_response(subscription, plan)
        item["organization_id"] = str(org.id)
        item["organization_name"] = org.name
        items.append(item)
    return items, total


async def list_payment_orders(
    db: AsyncSession,
    page: int,
    page_size: int,
    plan_code: str | None = None,
    status: str | None = None,
    provider: str | None = None,
    settings: Settings | None = None,
) -> tuple[list[dict], int]:
    stmt = (
        select(PaymentOrder, Plan, Organization)
        .join(Plan, Plan.id == PaymentOrder.plan_id)
        .join(Organization, Organization.id == PaymentOrder.organization_id)
    )
    if plan_code is not None:
        stmt = stmt.where(Plan.code == plan_code)
    if status is not None:
        stmt = stmt.where(PaymentOrder.status == status)
    if provider is not None:
        stmt = stmt.where(PaymentOrder.provider == provider)
    total = await _count(db, stmt)
    rows = await db.execute(
        stmt.order_by(PaymentOrder.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    items = []
    for order, plan, org in rows.all():
        item = await billing_service.order_response(db, order, settings)
        item["organization_name"] = org.name
        items.append(item)
    return items, total


# ---------------------------------------------------------------------------
# Plans
# ---------------------------------------------------------------------------

# Plan fields whose value may be NULL (unlimited). An explicitly-sent
# null in a PATCH sets them to unlimited; for every other field a
# null is ignored (a price or a name cannot be null). Before batch
# #23 the PATCH ignored nulls entirely, so a blank limit field in
# the admin form silently kept the old limit even though the label
# said "blank = unlimited" — that is fixed here.
# Batch 26.28: max_websites / max_audits_per_month are gone from
# the plan form and API (one website per org for every plan, no
# monthly audit limit); the DB columns stay as legacy values.
_NULLABLE_PLAN_FIELDS: frozenset[str] = frozenset(
    {"max_organizations", "max_browser_scans_per_month"}
)

_PLAN_FIELDS: tuple[str, ...] = (
    "name",
    "price_monthly_vnd",
    "price_yearly_vnd",
    "max_browser_scans_per_month",
    "max_organizations",
    "process_mining_premium_enabled",
    "description",
    "features",
)


async def create_plan(db: AsyncSession, actor_id: uuid.UUID, data: dict) -> Plan:
    """Create an admin plan. The code must be unique (409) — it is
    the stable identifier subscriptions and orders reference.
    Admin-created plans are NOT sample plans (``is_sample=False``):
    their prices/limits are set by the admin, not the prototype's
    sample values."""
    code = data["code"]
    existing = await db.execute(select(Plan).where(Plan.code == code))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=409, detail=f"A plan with code '{code}' already exists")
    plan = Plan(
        code=code,
        name=data["name"],
        price_monthly_vnd=data["price_monthly_vnd"],
        price_yearly_vnd=data["price_yearly_vnd"],
        # Legacy columns (batch 26.28): kept in the DB, never read
        # for enforcement or display.
        max_websites=billing_service.MAX_WEBSITES_PER_ORGANIZATION,
        max_audits_per_month=None,
        max_browser_scans_per_month=data.get("max_browser_scans_per_month"),
        max_organizations=data.get("max_organizations"),
        process_mining_premium_enabled=bool(data.get("process_mining_premium_enabled")),
        description=data["description"],
        features=list(data.get("features") or []),
        is_sample=False,
    )
    db.add(plan)
    await db.flush()
    record_admin_action(
        db,
        actor_id,
        ACTION_PLAN_CREATED,
        "plan",
        plan.id,
        detail={"plan_code": plan.code, "name": plan.name},
    )
    await db.commit()
    await db.refresh(plan)
    return plan


async def update_plan(
    db: AsyncSession,
    plan_id: uuid.UUID,
    actor_id: uuid.UUID,
    patch: dict,
) -> Plan | None:
    """Update a plan's price/limits. Only the plan row changes —
    no subscription row is touched (existing subscriptions keep
    their status and period). An explicitly-sent null sets a
    nullable limit (organizations, browser scans) to
    unlimited; nulls for other fields are ignored."""
    # Seeded plans may exist only as uncommitted flushes from a
    # list call; seed first so their ids resolve (batch 26.29).
    await billing_service.ensure_plans_seeded(db)
    plan = await db.get(Plan, plan_id)
    if plan is None:
        return None
    changes: dict = {}
    if patch.get("is_featured"):
        # Exactly one featured plan (batch 26.29): clear the rest.
        others = await db.execute(
            select(Plan).where(Plan.is_featured.is_(True), Plan.id != plan.id)
        )
        for other in others.scalars().all():
            other.is_featured = False
        if not plan.is_featured:
            changes["is_featured"] = {"from": False, "to": True}
        plan.is_featured = True
    elif patch.get("is_featured") is False and plan.is_featured:
        changes["is_featured"] = {"from": True, "to": False}
        plan.is_featured = False
    for field in _PLAN_FIELDS:
        if field not in patch:
            continue
        value = patch[field]
        if value is None and field not in _NULLABLE_PLAN_FIELDS:
            continue
        old = getattr(plan, field)
        if old != value:
            changes[field] = {"from": old, "to": value}
        setattr(plan, field, value)
    record_admin_action(
        db,
        actor_id,
        ACTION_PLAN_UPDATED,
        "plan",
        plan.id,
        detail={"plan_code": plan.code, "changes": changes},
    )
    await db.commit()
    await db.refresh(plan)
    return plan


async def delete_plan(db: AsyncSession, plan_id: uuid.UUID, actor_id: uuid.UUID) -> dict | None:
    """Delete a plan. Refused (409) when:

    - the plan is a seeded sample plan (``is_sample=True`` — the
      four plans from ``billing_service.PLANS``, Free included):
      ``ensure_plans_seeded`` would recreate it on the next
      billing call, so deleting it is meaningless, and Free is the
      implicit default for organizations with no subscription;
    - ANY Subscription row or PaymentOrder row references the plan
      (any status — active, superseded, expired, cancelled, paid,
      pending): billing history must be preserved, and the foreign
      keys are ``ondelete="RESTRICT"``.

    Only an admin-created plan nobody ever bought can be deleted.
    The delete is written to the admin action log."""
    plan = await db.get(Plan, plan_id)
    if plan is None:
        return None
    if plan.code == billing_service.FREE_PLAN_CODE or plan.is_sample:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot delete the {plan.name} plan: seeded plans "
                "(Free / Starter / Growth / Enterprise) cannot be deleted."
            ),
        )
    used_by_subscription = await db.execute(
        select(Subscription.id).where(Subscription.plan_id == plan.id).limit(1)
    )
    if used_by_subscription.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot delete the {plan.name} plan: it has "
                "subscriptions. Billing history must be preserved."
            ),
        )
    used_by_order = await db.execute(
        select(PaymentOrder.id).where(PaymentOrder.plan_id == plan.id).limit(1)
    )
    if used_by_order.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Cannot delete the {plan.name} plan: it has payment "
                "orders. Billing history must be preserved."
            ),
        )
    code, name = plan.code, plan.name
    record_admin_action(
        db,
        actor_id,
        ACTION_PLAN_DELETED,
        "plan",
        plan.id,
        detail={"plan_code": code, "name": name},
    )
    await db.delete(plan)
    await db.commit()
    return {"id": str(plan_id), "code": code, "name": name}


async def set_plan_hidden(
    db: AsyncSession, plan_id: uuid.UUID, actor_id: uuid.UUID, hidden: bool
) -> Plan | None:
    """Hide or unhide a plan (batch 26.68). Hiding removes the plan
    from every customer-facing plan list and blocks new purchases
    and new assignments, but touches NO subscription or payment
    order row: existing subscriptions keep working until they end
    or are cancelled, and billing history stays readable. The
    delete guard is untouched — this is the only way to retire a
    plan that has subscriptions or orders (e.g. the live 2,000 VND
    "Siêu Khuyến Mãi" test plan). The Free plan cannot be hidden:
    it is the implicit default for organizations with no
    subscription. Hiding a featured plan keeps its
    ``is_featured`` flag, so unhiding restores the badge. A
    request that changes nothing (already hidden / already
    visible) returns the plan without writing a duplicate log
    entry."""
    await billing_service.ensure_plans_seeded(db)
    plan = await db.get(Plan, plan_id)
    if plan is None:
        return None
    if hidden and plan.code == billing_service.FREE_PLAN_CODE:
        raise HTTPException(
            status_code=409,
            detail="Cannot hide the Free plan: it is the default plan",
        )
    if plan.is_hidden == hidden:
        return plan
    plan.is_hidden = hidden
    record_admin_action(
        db,
        actor_id,
        ACTION_PLAN_HIDDEN if hidden else ACTION_PLAN_UNHIDDEN,
        "plan",
        plan.id,
        detail={"plan_code": plan.code, "name": plan.name},
    )
    await db.commit()
    await db.refresh(plan)
    return plan


# ---------------------------------------------------------------------------
# Subscription management (batch #23) — platform admin only, no payment
# ---------------------------------------------------------------------------


def _as_utc(moment: datetime) -> datetime:
    """A naive datetime from a request body is read as UTC."""
    if moment.tzinfo is None:
        return moment.replace(tzinfo=UTC)
    return moment


async def assign_subscription(
    db: AsyncSession,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID,
    plan_code: str,
    billing_period: str = "monthly",
    end_at: datetime | None = None,
    commit: bool = True,
) -> dict:
    """Assign a plan to an organization WITHOUT payment: the new
    subscription becomes the single Active one, and an existing
    Active subscription is superseded (the same rule as a paid plan
    change). The Free plan cannot be assigned — it is the implicit
    default, so an org goes back to Free by cancelling its paid
    subscription. Written to the admin action log AND to the org's
    own activity log (``subscription.changed``), so the customer
    sees the change in their activity feed.

    ``commit=False`` (used by ``create_organization_with_plan``):
    the subscription and both log rows are only flushed, so the
    caller can commit them together with the org creation in one
    transaction. The default (``True``) keeps the standalone
    behaviour: the assignment is committed before returning."""
    org = await db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    if plan_code == billing_service.FREE_PLAN_CODE:
        raise HTTPException(
            status_code=422,
            detail="The Free plan needs no subscription — it is the default plan",
        )
    plan = await billing_service.get_plan(db, plan_code)
    # Batch 26.68: a hidden plan cannot be assigned to a NEW
    # subscription (including via create_organization_with_plan,
    # which calls this). Existing subscriptions on the plan are
    # untouched — only new assignments are blocked.
    if plan.is_hidden:
        raise HTTPException(
            status_code=422,
            detail=f"The {plan.name} plan is hidden and cannot be assigned",
        )
    try:
        period = BillingPeriod(billing_period)
    except ValueError:
        raise HTTPException(status_code=422, detail=f"Unknown billing period: {billing_period}")
    now = datetime.now(UTC)
    end = _as_utc(end_at) if end_at is not None else None
    if end is not None and end <= now:
        raise HTTPException(status_code=422, detail="end_at must be in the future")
    if end is None:
        months = billing_service.MONTHS_PER_YEAR if period == BillingPeriod.YEARLY else 1
        end = billing_service.add_months(now, months)
    superseded_id = None
    active = await billing_service.get_active_subscription(db, org.id)
    if active is not None:
        active.status = SubscriptionStatus.SUPERSEDED
        superseded_id = active.id
    subscription = Subscription(
        organization_id=org.id,
        plan_id=plan.id,
        status=SubscriptionStatus.ACTIVE,
        billing_period=period,
        start_at=now,
        end_at=end,
        cancel_at_period_end=False,
        created_by_id=actor_id,
    )
    db.add(subscription)
    await db.flush()
    record_admin_action(
        db,
        actor_id,
        ACTION_SUBSCRIPTION_ASSIGNED,
        "subscription",
        subscription.id,
        organization_id=org.id,
        detail={
            "plan_code": plan.code,
            "billing_period": period.value,
            "end_at": end.isoformat(),
            "superseded_subscription_id": str(superseded_id) if superseded_id else None,
        },
    )
    activity_log_service.record(
        db,
        org.id,
        actor_id,
        activity_log_service.ACTION_SUBSCRIPTION_CHANGED,
        "subscription",
        subscription.id,
        {
            "plan_code": plan.code,
            "billing_period": period.value,
            "status": "active",
            "source": "admin_assigned",
        },
    )
    if commit:
        await db.commit()
        await db.refresh(subscription)
    return billing_service.subscription_response(subscription, plan)


async def create_organization_with_plan(
    db: AsyncSession,
    user_id: uuid.UUID,
    actor_id: uuid.UUID,
    name: str,
    plan_code: str,
    billing_period: str = "monthly",
) -> dict:
    """Create an organization for a user AND assign it a paid plan,
    in one call and one transaction — for users the admin created
    by hand, who have never logged in and therefore own no
    organization yet (``assign_subscription`` needs an existing
    organization id, so it cannot serve them on its own).

    The flow reuses ``organization_service.create_organization``
    (org-limit check + owner membership) and ``assign_subscription``
    (plan validation, admin action log + org activity log), both
    called with ``commit=False`` so nothing is committed until both
    steps have succeeded: if assigning the plan fails (Free plan
    422, unknown plan 404, bad period 422), the session is rolled
    back and the just-created organization never reaches the
    database — no orphan org without a plan. A single
    ``await db.commit()`` then persists the org, the membership,
    the subscription and both log rows together.

    Org limit (kept exactly as ``create_organization`` enforces
    it — NOT relaxed for the admin): the cap is the best
    ``max_organizations`` across the plans of the orgs the target
    user already owns (Free 1 / Starter 3 / Growth 10 /
    Enterprise 50; a user with no org yet gets the Free cap of 1,
    so the first org is always allowed). A user who already owns
    an org on the Free plan therefore gets 403 here, the same as
    if they had tried to create the org themselves. The admin
    bypass in ``check_organization_limit`` applies to the org
    OWNER, not to the acting admin, so it does not apply here.
    """
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    org, member = await organization_service.create_organization(db, user, name, None, commit=False)
    try:
        subscription = await assign_subscription(
            db, org.id, actor_id, plan_code, billing_period=billing_period, commit=False
        )
    except Exception:
        await db.rollback()
        raise
    await db.commit()
    return {
        "organization": organization_service.organization_response(org, member.role),
        "subscription": subscription,
    }


async def update_subscription(
    db: AsyncSession,
    subscription_id: uuid.UUID,
    actor_id: uuid.UUID,
    patch: dict,
) -> dict | None:
    """Edit a customer's subscription in place: change the plan
    and/or the billing period and/or the end date. An admin
    override, not a purchase — no payment, no order. Only an
    Active subscription can be edited (409 otherwise); the plan
    row is looked up by code (404 when unknown)."""
    subscription = await db.get(Subscription, subscription_id)
    if subscription is None:
        return None
    if subscription.status != SubscriptionStatus.ACTIVE:
        raise HTTPException(
            status_code=409,
            detail="Only an active subscription can be edited",
        )
    plan = await db.get(Plan, subscription.plan_id)
    changes: dict = {}
    if patch.get("plan_code") is not None:
        new_plan = await billing_service.get_plan(db, patch["plan_code"])
        if new_plan.id != subscription.plan_id:
            # Batch 26.68: an active subscription may not be
            # MOVED onto a hidden plan. Keeping its current plan
            # (e.g. only changing the end date) is allowed even
            # when that plan is hidden.
            if new_plan.is_hidden:
                raise HTTPException(
                    status_code=422,
                    detail=f"The {new_plan.name} plan is hidden and cannot be assigned",
                )
            changes["plan_code"] = {
                "from": plan.code if plan else "unknown",
                "to": new_plan.code,
            }
            subscription.plan_id = new_plan.id
            plan = new_plan
    if patch.get("billing_period") is not None:
        try:
            period = BillingPeriod(patch["billing_period"])
        except ValueError:
            raise HTTPException(
                status_code=422, detail=f"Unknown billing period: {patch['billing_period']}"
            )
        if period != subscription.billing_period:
            changes["billing_period"] = {
                "from": subscription.billing_period.value,
                "to": period.value,
            }
            subscription.billing_period = period
    if patch.get("end_at") is not None:
        end = _as_utc(patch["end_at"])
        if end != subscription.end_at:
            changes["end_at"] = {
                "from": _iso(subscription.end_at),
                "to": end.isoformat(),
            }
            subscription.end_at = end
    record_admin_action(
        db,
        actor_id,
        ACTION_SUBSCRIPTION_UPDATED,
        "subscription",
        subscription.id,
        organization_id=subscription.organization_id,
        detail={"changes": changes},
    )
    activity_log_service.record(
        db,
        subscription.organization_id,
        actor_id,
        activity_log_service.ACTION_SUBSCRIPTION_CHANGED,
        "subscription",
        subscription.id,
        {"changes": changes, "source": "admin_updated"},
    )
    await db.commit()
    await db.refresh(subscription)
    return billing_service.subscription_response(subscription, plan)


async def admin_cancel_subscription(
    db: AsyncSession, subscription_id: uuid.UUID, actor_id: uuid.UUID
) -> dict | None:
    """Cancel a customer's subscription immediately: the status
    becomes ``cancelled`` (the org falls back to the implicit Free
    plan). The row is kept — billing history is never hard-deleted
    by an admin click. Only an Active subscription can be
    cancelled (409 otherwise)."""
    subscription = await db.get(Subscription, subscription_id)
    if subscription is None:
        return None
    if subscription.status != SubscriptionStatus.ACTIVE:
        raise HTTPException(
            status_code=409,
            detail="Only an active subscription can be cancelled",
        )
    plan = await db.get(Plan, subscription.plan_id)
    subscription.status = SubscriptionStatus.CANCELLED
    subscription.cancel_at_period_end = False
    record_admin_action(
        db,
        actor_id,
        ACTION_SUBSCRIPTION_CANCELLED,
        "subscription",
        subscription.id,
        organization_id=subscription.organization_id,
        detail={"plan_code": plan.code if plan else "unknown"},
    )
    activity_log_service.record(
        db,
        subscription.organization_id,
        actor_id,
        activity_log_service.ACTION_SUBSCRIPTION_CHANGED,
        "subscription",
        subscription.id,
        {
            "plan_code": plan.code if plan else "unknown",
            "status": "cancelled",
            "source": "admin_cancelled",
        },
    )
    await db.commit()
    await db.refresh(subscription)
    return billing_service.subscription_response(subscription, plan)


# ---------------------------------------------------------------------------
# Customer detail (batch #23) — read-only, what a customer did + results
# ---------------------------------------------------------------------------

# How many recent items each per-org section returns. Fixed, not
# user-supplied: the customer detail is a snapshot, not a list
# endpoint (lists stay paginated).
CUSTOMER_DETAIL_RECENT = 5


async def _org_activity_summary(db: AsyncSession, org: Organization) -> dict:
    """One org's activity, all real rows: websites, audits (count +
    latest), findings (counts by category/severity/status + latest),
    journey sessions + process-mining traces (counts), latest TRS,
    recommendations (count + latest) and reports (count + latest).
    Read-only aggregation — it reuses the per-module count/list
    helpers, never the org-scoped endpoints."""
    org_id = org.id
    websites = (
        (
            await db.execute(
                select(Website)
                .where(Website.organization_id == org_id)
                .order_by(Website.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    audit_rows = (
        (
            await db.execute(
                select(AuditJob)
                .where(AuditJob.organization_id == org_id)
                .order_by(AuditJob.created_at.desc())
                .limit(CUSTOMER_DETAIL_RECENT)
            )
        )
        .scalars()
        .all()
    )
    latest_findings, _ = await detection_service.list_findings(
        db, org_id, 1, CUSTOMER_DETAIL_RECENT
    )
    finding_sources = await detection_service.run_sources_for(
        db, {f.detection_run_id for f in latest_findings}
    )
    finding_counts = await detection_service.finding_counts_by_category(db, org_id)
    latest_trs = (
        (
            await db.execute(
                select(RiskAssessment)
                .where(RiskAssessment.organization_id == org_id)
                .order_by(RiskAssessment.computed_at.desc(), RiskAssessment.created_at.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    rec_rows = (
        (
            await db.execute(
                select(Recommendation)
                .where(Recommendation.organization_id == org_id)
                .order_by(
                    Recommendation.bps_score.is_(None),
                    Recommendation.bps_score.desc(),
                    Recommendation.created_at.desc(),
                )
                .limit(CUSTOMER_DETAIL_RECENT)
            )
        )
        .scalars()
        .all()
    )
    latest_reports, _ = await report_service.list_reports(db, org_id, 1, CUSTOMER_DETAIL_RECENT)
    return {
        "websites": {
            "count": len(websites),
            "items": [
                {
                    "id": str(w.id),
                    "name": w.name,
                    "url": w.url,
                    "status": w.status.value,
                    "created_at": _iso(w.created_at),
                }
                for w in websites
            ],
        },
        "audits": {
            "count": await audit_service.count_audits_for_org(db, org_id),
            "latest": [audit_service.audit_job_response(job) for job in audit_rows],
        },
        "findings": {
            "total": finding_counts["total"],
            "by_category": finding_counts["by_category"],
            "by_severity": finding_counts["by_severity"],
            "by_status": finding_counts["by_status"],
            "latest": [
                detection_service.finding_response(
                    f, source=finding_sources.get(f.detection_run_id, "audit")
                )
                for f in latest_findings
            ],
        },
        "journey": {
            "sessions": await journey_service.count_sessions_for_org(db, org_id),
        },
        "process_mining": {
            "traces": await process_mining_service.count_traces_for_org(db, org_id),
        },
        "risk_assessments": {
            "count": await risk_service.count_assessments_for_org(db, org_id),
        },
        "latest_trs": (
            risk_service.assessment_response(latest_trs) if latest_trs is not None else None
        ),
        "recommendations": {
            "count": await recommendation_service.count_recommendations_for_org(db, org_id),
            "latest": [recommendation_service.recommendation_response(rec) for rec in rec_rows],
        },
        "reports": {
            "count": await report_service.count_reports_for_org(db, org_id),
            "latest": [
                report_service.report_response(report, include_content=False)
                for report in latest_reports
            ],
        },
    }


async def get_customer_detail(db: AsyncSession, user_id: uuid.UUID) -> dict | None:
    """Admin customer detail: the user (as in ``get_user_detail``)
    plus, per organization, what that customer did and the results
    (``activity`` — see ``_org_activity_summary``). Read-only."""
    detail = await get_user_detail(db, user_id)
    if detail is None:
        return None
    for org_entry in detail["organizations"]:
        org = await db.get(Organization, uuid.UUID(org_entry["organization_id"]))
        assert org is not None  # a membership always references an org
        org_entry["activity"] = await _org_activity_summary(db, org)
    return detail


# ---------------------------------------------------------------------------
# Health + admin action log
# ---------------------------------------------------------------------------


async def _check_db_via_session(db: AsyncSession) -> tuple[bool, str]:
    """Database check through the request's own session — the same
    connection the admin endpoints actually use. (The shared
    ``health.check_database`` builds its own engine from settings,
    which cannot be constructed for SQLite test databases.)"""
    try:
        await db.execute(text("SELECT 1"))
        return True, "ok"
    except Exception as exc:  # noqa: BLE001 — health must not raise
        return False, f"{type(exc).__name__}: {exc}"


async def get_platform_health(settings: Settings, db: AsyncSession) -> dict:
    db_ok, db_detail = await _check_db_via_session(db)
    redis_status, redis_detail = await health_checks.check_redis(settings)
    # Alembic head: the version_num in alembic_version, if the table
    # exists (test databases built with create_all have none).
    head = None
    try:
        row = (await db.execute(text("SELECT version_num FROM alembic_version"))).first()
        head = row[0] if row else None
    except Exception:
        await db.rollback()
    # Batch 26.73: operational facts only. The old users/orgs/
    # websites/audit-jobs counts duplicated the Overview tab and
    # said nothing about whether the system is healthy, so they are
    # gone. The API is "ok" by construction — it just answered this
    # request. Redis "disabled" (blank REDIS_URL, no audit worker in
    # this environment) never drags the overall status down; a
    # configured-but-unreachable Redis still does.
    return {
        "status": health_checks.overall_status(db_ok, redis_status),
        "api": {"status": "ok", "detail": ""},
        "database": {"status": "ok" if db_ok else "down", "detail": "" if db_ok else db_detail},
        "redis": {"status": redis_status, "detail": redis_detail},
        "alembic_head": head,
        "checked_at": datetime.now(UTC).isoformat(),
    }


async def _entity_labels(
    db: AsyncSession, entries: list[AdminActionLog]
) -> dict[str, tuple[str | None, str | None]]:
    """Display names for log targets, keyed by entry id.

    The recorded ``detail`` wins (it survives the target being deleted
    later — the log must show what was true when the action happened);
    a live row is the fallback for entries recorded without a name.
    Returns (label, sublabel); both None means the caller renders the
    ``type (id8)`` fallback.
    """
    user_ids: set[uuid.UUID] = set()
    org_ids: set[uuid.UUID] = set()
    plan_ids: set[uuid.UUID] = set()
    sub_ids: set[uuid.UUID] = set()
    for e in entries:
        if e.entity_id is None:
            continue
        detail = e.detail or {}
        # A live lookup is needed whenever the recorded detail has no
        # display name — even when it has an email or plan code, the
        # live name is nicer than the recorded identifier.
        if e.entity_type == "user" and not detail.get("name"):
            user_ids.add(e.entity_id)
        elif e.entity_type == "organization" and not detail.get("name"):
            org_ids.add(e.entity_id)
        elif e.entity_type == "plan" and not detail.get("name"):
            plan_ids.add(e.entity_id)
        elif e.entity_type == "subscription" and not detail.get("plan_code"):
            sub_ids.add(e.entity_id)
    users: dict[str, User] = {}
    if user_ids:
        rows = await db.execute(select(User).where(User.id.in_(user_ids)))
        users = {str(u.id): u for u in rows.scalars().all()}
    orgs: dict[str, Organization] = {}
    if org_ids:
        rows = await db.execute(select(Organization).where(Organization.id.in_(org_ids)))
        orgs = {str(o.id): o for o in rows.scalars().all()}
    plans: dict[str, Plan] = {}
    if plan_ids:
        rows = await db.execute(select(Plan).where(Plan.id.in_(plan_ids)))
        plans = {str(p.id): p for p in rows.scalars().all()}
    # Subscriptions resolve to their plan code; fetch the plan via the sub.
    sub_plan_codes: dict[str, str] = {}
    if sub_ids:
        rows = await db.execute(select(Subscription).where(Subscription.id.in_(sub_ids)))
        subs = list(rows.scalars().all())
        plan_ids_of_subs = {s.plan_id for s in subs if s.plan_id is not None}
        if plan_ids_of_subs:
            plan_rows = await db.execute(select(Plan).where(Plan.id.in_(plan_ids_of_subs)))
            plans_by_id = {str(p.id): p for p in plan_rows.scalars().all()}
            sub_plan_codes = {
                str(s.id): plans_by_id[str(s.plan_id)].code
                for s in subs
                if s.plan_id is not None and str(s.plan_id) in plans_by_id
            }
    # Org names for subscription sublabels (via the entry's organization_id).
    sub_org_names: dict[str, str] = {}
    sub_org_ids = {
        e.organization_id
        for e in entries
        if e.entity_type == "subscription" and e.organization_id is not None
    }
    if sub_org_ids:
        rows = await db.execute(select(Organization).where(Organization.id.in_(sub_org_ids)))
        sub_org_names = {str(o.id): o.name for o in rows.scalars().all()}

    out: dict[str, tuple[str | None, str | None]] = {}
    for e in entries:
        detail = e.detail or {}
        label: str | None = None
        sublabel: str | None = None
        if e.entity_type == "user":
            live = users.get(str(e.entity_id)) if e.entity_id else None
            label = (
                detail.get("name")
                or (live.name if live else None)
                or detail.get("email")
                or (live.email if live else None)
            )
            email = detail.get("email") or (live.email if live else None)
            if email and email != label:
                sublabel = email
        elif e.entity_type == "organization":
            live = orgs.get(str(e.entity_id)) if e.entity_id else None
            label = detail.get("name") or (live.name if live else None)
        elif e.entity_type == "plan":
            live = plans.get(str(e.entity_id)) if e.entity_id else None
            label = (
                detail.get("name")
                or (live.name if live else None)
                or detail.get("plan_code")
                or (live.code if live else None)
            )
            code = detail.get("plan_code") or (live.code if live else None)
            if code and code != label:
                sublabel = code
        elif e.entity_type == "subscription":
            label = detail.get("plan_code") or sub_plan_codes.get(str(e.entity_id))
            if e.organization_id is not None:
                sublabel = sub_org_names.get(str(e.organization_id))
        out[str(e.id)] = (label, sublabel)
    return out


async def list_admin_actions(
    db: AsyncSession,
    page: int,
    page_size: int,
    action: str | None = None,
) -> tuple[list[dict], int]:
    stmt = select(AdminActionLog)
    if action is not None:
        stmt = stmt.where(AdminActionLog.action == action)
    total = await _count(db, stmt)
    rows = await db.execute(
        stmt.order_by(AdminActionLog.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    entries = rows.scalars().all()
    actor_ids = {e.actor_id for e in entries if e.actor_id is not None}
    actors: dict = {}
    if actor_ids:
        users = await db.execute(select(User).where(User.id.in_(actor_ids)))
        actors = {str(u.id): u.email for u in users.scalars().all()}
    labels = await _entity_labels(db, entries)
    return [
        {
            "id": str(e.id),
            "actor_id": str(e.actor_id) if e.actor_id else None,
            "actor_email": actors.get(str(e.actor_id)) if e.actor_id else None,
            "organization_id": str(e.organization_id) if e.organization_id else None,
            "action": e.action,
            "entity_type": e.entity_type,
            "entity_id": str(e.entity_id) if e.entity_id else None,
            "entity_label": labels[str(e.id)][0],
            "entity_sublabel": labels[str(e.id)][1],
            "detail": e.detail or {},
            "created_at": _iso(e.created_at),
        }
        for e in entries
    ], total
