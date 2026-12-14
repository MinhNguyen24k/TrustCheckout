"""Platform admin API — /api/v1/admin.

Merged into the same app (not a separate admin app). The platform
superadmin is a SEPARATE concept from the per-organization roles
(Owner/Admin/Analyst/Viewer): an org Owner or org Admin is NOT a
platform admin. Every endpoint here depends on
``require_platform_admin`` (403 for anyone else) — the frontend
hiding the /admin section is cosmetic only; this is the
enforcement.

All numbers are real counts from the database. Nothing is
invented. User management is built (2026-12-05, two-tier RBAC):
a superadmin can create, edit and delete users, lock/unlock
accounts and grant/revoke the platform-admin flag — see
``docs/admin/DECISIONS.md`` for the guards. Organizations can be
deleted too (2026-12-06, batch #14): the delete cascades to all
org data but refuses (409) when the org has paid billing history.
Plans can be created and deleted (2026-12-07, batch #23): a seeded
plan can never be deleted, and a plan with any subscription or
payment order cannot be deleted either. A plan with billing history
can instead be hidden (batch 26.68): it leaves every customer-facing
plan list and cannot be bought or assigned again, while existing
subscriptions keep working until they end. Subscriptions are managed
by the platform admin without payment (batch #23): assign a plan
to an org, edit a subscription (plan / period / end date), cancel
it — and a read-only customer detail shows what each customer did
and the results. There is no user impersonation and no editing
payment orders (deliberately not built — see docs/admin/DECISIONS.md).
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import get_current_user, require_platform_admin
from app.models.identity import User
from app.schemas.admin import (
    AdminAssignSubscriptionRequest,
    AdminCreateOrganizationWithPlanRequest,
    AdminCreateUserRequest,
    AdminGrantOrganizationOwnerRequest,
    AdminLockRequest,
    AdminPlanResponse,
    AdminPlatformAdminRequest,
    AdminUpdateSubscriptionRequest,
    AdminUpdateUserRequest,
    PlanCreateRequest,
    PlanUpdateRequest,
)
from app.schemas.pagination import page_params, paginate
from app.services import admin_service, billing_service

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_platform_admin)],
)


@router.get("/overview")
async def admin_overview(db: Annotated[AsyncSession, Depends(get_db)]):
    return await admin_service.get_overview(db)


@router.get("/users")
async def admin_users(
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
):
    page, page_size = pagination
    items, total = await admin_service.list_users(db, page, page_size)
    return paginate(items, total, page, page_size)


@router.get("/users/{user_id}")
async def admin_user_detail(
    user_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    detail = await admin_service.get_user_detail(db, user_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="User not found")
    return detail


@router.get("/users/{user_id}/customer-detail")
async def admin_customer_detail(
    user_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Admin customer detail (batch #23, read-only): the user, their
    orgs, and per org what the customer did and the results —
    websites, audits, findings, journey/process-mining counts,
    latest TRS, recommendations and reports."""
    detail = await admin_service.get_customer_detail(db, user_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="User not found")
    return detail


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def admin_create_user(
    payload: AdminCreateUserRequest,
    actor: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Create a user directly. The account is created verified and
    active and belongs to no organization yet — the user creates
    their org at first login, like a normal registration."""
    return await admin_service.create_user(
        db, actor.id, payload.name, payload.email, payload.password
    )


@router.post(
    "/users/{user_id}/organizations-with-plan",
    status_code=status.HTTP_201_CREATED,
)
async def admin_create_organization_with_plan(
    user_id: uuid.UUID,
    payload: AdminCreateOrganizationWithPlanRequest,
    actor: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Create an organization for a user AND assign it a paid plan
    in one call, in one transaction. For users the admin created by
    hand who have never logged in and own no organization yet.
    The user becomes the org's Owner. The Free plan cannot be
    assigned (422); an unknown plan is 404; a user who already
    owns an org on the Free plan hits the org limit (403). If
    assigning the plan fails, the org is rolled back too. Returns
    ``{"organization": ..., "subscription": ...}``. Guarded by the
    router-level ``require_platform_admin`` like every admin
    endpoint."""
    return await admin_service.create_organization_with_plan(
        db,
        user_id,
        actor.id,
        payload.name,
        payload.plan_code,
        billing_period=payload.billing_period,
    )


@router.patch("/users/{user_id}")
async def admin_update_user(
    user_id: uuid.UUID,
    payload: AdminUpdateUserRequest,
    actor: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Edit name and/or email. Changing the email resets email
    verification (see the schema docstring)."""
    updated = await admin_service.update_user(
        db, user_id, actor.id, payload.model_dump(exclude_unset=True)
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="User not found")
    return updated


@router.delete("/users/{user_id}")
async def admin_delete_user(
    user_id: uuid.UUID,
    actor: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Delete a user. Guards (409): not your own account, not the
    last platform admin, not a sole Owner of an organization."""
    deleted = await admin_service.delete_user(db, user_id, actor.id)
    if deleted is None:
        raise HTTPException(status_code=404, detail="User not found")
    return deleted


@router.patch("/users/{user_id}/lock")
async def admin_lock_user(
    user_id: uuid.UUID,
    payload: AdminLockRequest,
    actor: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Lock (``is_active=false``) or unlock an account. Nobody can
    lock their own account (409)."""
    updated = await admin_service.set_user_active(db, user_id, actor.id, payload.is_active)
    if updated is None:
        raise HTTPException(status_code=404, detail="User not found")
    return updated


@router.patch("/users/{user_id}/platform-admin")
async def admin_set_platform_admin(
    user_id: uuid.UUID,
    payload: AdminPlatformAdminRequest,
    actor: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Grant or revoke the platform superadmin flag. Guards (409):
    not your own flag, not revoking the last platform admin."""
    updated = await admin_service.set_platform_admin(
        db, user_id, actor.id, payload.is_platform_admin
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="User not found")
    return updated


@router.get("/organizations")
async def admin_organizations(
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
):
    page, page_size = pagination
    items, total = await admin_service.list_organizations(db, page, page_size)
    return paginate(items, total, page, page_size)


@router.get("/organizations/{org_id}")
async def admin_organization_detail(
    org_id: uuid.UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    detail = await admin_service.get_organization_detail(db, org_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return detail


@router.post(
    "/organizations/{org_id}/subscriptions",
    status_code=status.HTTP_201_CREATED,
)
async def admin_assign_subscription(
    org_id: uuid.UUID,
    payload: AdminAssignSubscriptionRequest,
    actor: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Assign a plan to an organization WITHOUT payment (batch #23).
    The new subscription becomes the single Active one; an existing
    Active subscription is superseded. The Free plan cannot be
    assigned (422) — it is the implicit default. Written to the
    admin action log and to the org's activity log."""
    return await admin_service.assign_subscription(
        db,
        org_id,
        actor.id,
        payload.plan_code,
        billing_period=payload.billing_period,
        end_at=payload.end_at,
    )


@router.patch("/subscriptions/{subscription_id}")
async def admin_update_subscription(
    subscription_id: uuid.UUID,
    payload: AdminUpdateSubscriptionRequest,
    actor: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Edit a customer's subscription in place (batch #23): change
    the plan and/or the billing period and/or the end date. An admin
    override, not a purchase — no payment, no order. Only an Active
    subscription can be edited (409 otherwise)."""
    updated = await admin_service.update_subscription(
        db, subscription_id, actor.id, payload.model_dump(exclude_unset=True)
    )
    if updated is None:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return updated


@router.delete("/subscriptions/{subscription_id}")
async def admin_cancel_subscription(
    subscription_id: uuid.UUID,
    actor: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Cancel a customer's subscription immediately (batch #23):
    the status becomes ``cancelled`` and the org falls back to the
    implicit Free plan. The row is kept — billing history is never
    hard-deleted. Only an Active subscription can be cancelled (409
    otherwise)."""
    cancelled = await admin_service.admin_cancel_subscription(db, subscription_id, actor.id)
    if cancelled is None:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return cancelled


@router.post("/organizations/{org_id}/owner")
async def admin_grant_organization_owner(
    org_id: uuid.UUID,
    payload: AdminGrantOrganizationOwnerRequest,
    actor: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Grant organization Owner to an existing account by email
    (batch 26.66). Platform admin only (router dependency). Adds
    the user as a member when needed or promotes an existing
    member; billing history and the delete guards are untouched,
    so a sole-Owner user of an undeletable organization can be
    removed after another Owner exists."""
    granted = await admin_service.grant_organization_owner(db, org_id, actor.id, payload.email)
    if granted is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return granted


@router.post("/organizations/{org_id}/creator")
async def admin_transfer_organization_creator(
    org_id: uuid.UUID,
    payload: AdminGrantOrganizationOwnerRequest,
    actor: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Transfer the recorded creator to an existing account by email
    (batch 26.97). Platform admin only; also ensures Owner role."""
    transferred = await admin_service.transfer_organization_creator(
        db, org_id, actor.id, payload.email
    )
    if transferred is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return transferred


@router.delete("/organizations/{org_id}")
async def admin_delete_organization(
    org_id: uuid.UUID,
    actor: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Delete an organization and all of its data. Guards (409):
    the org has a paid payment order or an active paid
    subscription — billing history must be preserved. After the
    delete, its former sole-owner user can be deleted too (this
    unblocks the deadlock where neither the user nor the org could
    be removed)."""
    deleted = await admin_service.delete_organization(db, org_id, actor.id)
    if deleted is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return deleted


@router.get("/subscriptions")
async def admin_subscriptions(
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    plan_code: Annotated[str | None, Query(max_length=30)] = None,
    status: Annotated[str | None, Query(max_length=30)] = None,
):
    page, page_size = pagination
    items, total = await admin_service.list_subscriptions(
        db, page, page_size, plan_code=plan_code, status=status
    )
    return paginate(items, total, page, page_size)


@router.get("/payment-orders")
async def admin_payment_orders(
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    plan_code: Annotated[str | None, Query(max_length=30)] = None,
    status: Annotated[str | None, Query(max_length=30)] = None,
    provider: Annotated[str | None, Query(max_length=30)] = None,
):
    page, page_size = pagination
    items, total = await admin_service.list_payment_orders(
        db,
        page,
        page_size,
        plan_code=plan_code,
        status=status,
        provider=provider,
        settings=settings,
    )
    return paginate(items, total, page, page_size)


@router.get("/plans", response_model=list[AdminPlanResponse])
async def admin_plans(db: Annotated[AsyncSession, Depends(get_db)]):
    # Batch 26.68: the admin list shows EVERY plan, hidden ones
    # included (with ``is_hidden``), so a hidden plan can be
    # unhidden again. Customer-facing lists exclude hidden plans.
    plans = await billing_service.list_plans(db, include_hidden=True)
    return [
        AdminPlanResponse(id=str(plan.id), **billing_service.plan_response(plan)) for plan in plans
    ]


@router.post("/plans/{plan_id}/hide", response_model=AdminPlanResponse)
async def admin_hide_plan(
    plan_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Hide a plan (batch 26.68): it disappears from the public
    pricing page, the in-app plans page and the plan APIs, and
    can no longer be bought or assigned — but existing
    subscriptions keep working until they end and billing history
    is preserved. This is how a plan with subscriptions or orders
    (e.g. the live 2,000 VND "Siêu Khuyến Mãi" test plan) is
    retired, since the delete guard refuses it. The Free plan
    cannot be hidden (409). Written to the admin action log."""
    plan = await admin_service.set_plan_hidden(db, plan_id, user.id, True)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    return AdminPlanResponse(id=str(plan.id), **billing_service.plan_response(plan))


@router.post("/plans/{plan_id}/unhide", response_model=AdminPlanResponse)
async def admin_unhide_plan(
    plan_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Unhide a plan (batch 26.68): it appears again on the
    pricing page and in the plan APIs and can be bought or
    assigned again. Written to the admin action log."""
    plan = await admin_service.set_plan_hidden(db, plan_id, user.id, False)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    return AdminPlanResponse(id=str(plan.id), **billing_service.plan_response(plan))


@router.post("/plans", response_model=AdminPlanResponse, status_code=status.HTTP_201_CREATED)
async def admin_create_plan(
    payload: PlanCreateRequest,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Create a plan (batch #23). The code must be unique (409).
    Admin-created plans are not sample plans (``is_sample=False``)."""
    plan = await admin_service.create_plan(db, user.id, payload.model_dump())
    return AdminPlanResponse(id=str(plan.id), **billing_service.plan_response(plan))


@router.patch("/plans/{plan_id}", response_model=AdminPlanResponse)
async def admin_update_plan(
    plan_id: uuid.UUID,
    payload: PlanUpdateRequest,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Update a plan's price/limits. Only the plan row changes —
    no subscription row is touched (existing subscriptions keep
    their status and period). The change is written to the admin
    action log."""
    patch = payload.model_dump(exclude_unset=True)
    plan = await admin_service.update_plan(db, plan_id, user.id, patch)
    if plan is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    return AdminPlanResponse(id=str(plan.id), **billing_service.plan_response(plan))


@router.delete("/plans/{plan_id}")
async def admin_delete_plan(
    plan_id: uuid.UUID,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Delete a plan (batch #23). Refused (409) for a seeded plan
    (Free / Starter / Growth / Enterprise — the seeder would
    recreate it) and for any plan with a subscription or payment
    order (billing history must be preserved). Only an
    admin-created plan nobody ever bought can be deleted."""
    deleted = await admin_service.delete_plan(db, plan_id, user.id)
    if deleted is None:
        raise HTTPException(status_code=404, detail="Plan not found")
    return deleted


@router.get("/health")
async def admin_health(
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    return await admin_service.get_platform_health(settings, db)


@router.get("/activity")
async def admin_activity(
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    action: Annotated[str | None, Query(max_length=60)] = None,
):
    page, page_size = pagination
    items, total = await admin_service.list_admin_actions(db, page, page_size, action)
    return paginate(items, total, page, page_size)
