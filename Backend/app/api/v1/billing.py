"""Billing API — SePay only (since 2026-12-03; VNPay and PayOS
were removed, MoMo/ZaloPay will not be built).

- GET   /billing/plans — the four sample plans (any verified user).
- GET   /billing/public/plans — the same four plans, no login
  required (plan prices/limits are public marketing data, so the
  landing page can show real prices to anonymous visitors).
- GET   /billing/providers — SePay and whether it is configured
  (any verified user).
- POST  /organizations/{org_id}/billing/orders — create a SePay
  payment order, returns the bank transfer instructions
  (Owner/Admin). ``provider`` must be "sepay" (anything else is
  422); ``billing_period`` is "monthly" (1 month, default) or
  "yearly" (12 months, yearly price); anything else is 422. 503
  ``sepay_not_configured`` when SePay's settings are not set. A
  SePay order has no redirect URL — the response carries the
  transfer instructions instead.
- GET   /organizations/{org_id}/billing/orders — payment history.
- GET   /organizations/{org_id}/billing/orders/{order_id}
- GET   /organizations/{org_id}/billing/subscription — current plan.
- POST  /organizations/{org_id}/billing/subscription/cancel — cancel
  at period end (Owner/Admin).
- GET   /organizations/{org_id}/billing/entitlements — plan + usage.
- POST  /billing/sepay/webhook — SePay server-to-server webhook.
  The ONLY place a SePay payment becomes Paid, after HMAC-SHA256
  verification of the raw body + payment code + amount. Always
  answers HTTP 200; a processed webhook answers exactly
  ``{"success": true}`` (any other body counts as failed delivery
  at SePay), a rejected one ``{"success": false, "code": "..",
  "message": ".."}``. There is no SePay return URL: the customer
  transfers manually and watches the transfer-instructions page
  (frontend ``/app/billing/sepay-transfer``), which polls the
  order until the webhook activates it.

The webhook endpoint is public (SePay calls it without a
TrustCheckout login); it carries no TrustCheckout credentials and
never trusts the caller — it verifies the gateway signature
before touching any order.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import get_current_verified_user, require_permission
from app.models.identity import User
from app.schemas.billing import (
    CreateOrderRequest,
    EntitlementsResponse,
    PaymentOrderResponse,
    PaymentProviderResponse,
    PlanResponse,
    SubscriptionResponse,
)
from app.schemas.pagination import page_params, paginate
from app.services import billing_service

router = APIRouter(prefix="/billing", tags=["billing"])
org_router = APIRouter(prefix="/organizations/{org_id}/billing", tags=["billing"])


@router.get("/plans", response_model=list[PlanResponse])
async def list_plans(
    user: Annotated[User, Depends(get_current_verified_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    plans = await billing_service.list_plans(db)
    return [PlanResponse(**billing_service.plan_response(plan)) for plan in plans]


@router.get("/public/plans", response_model=list[PlanResponse])
async def list_public_plans(db: Annotated[AsyncSession, Depends(get_db)]):
    """Public plans — no login required.

    Plan prices and limits are public marketing data, so the
    landing page can show real prices to anonymous visitors.
    Same PlanResponse shape as the authenticated endpoint; no
    other data is exposed.
    """
    plans = await billing_service.list_plans(db)
    return [PlanResponse(**billing_service.plan_response(plan)) for plan in plans]


@router.get("/providers", response_model=list[PaymentProviderResponse])
async def list_providers(
    user: Annotated[User, Depends(get_current_verified_user)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Payment methods and whether each is configured on the server."""
    return [
        PaymentProviderResponse(**provider) for provider in billing_service.list_providers(settings)
    ]


@router.post("/sepay/webhook")
async def sepay_webhook(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """SePay webhook. The only SePay activation path.

    SePay POSTs the transaction JSON and signs the RAW body
    (``X-SePay-Signature: sha256={hmac}`` over
    ``"{timestamp}.{raw_body}"``, ``X-SePay-Timestamp``) — the
    handler reads the raw bytes and verifies them before parsing
    anything, because re-serialising parsed JSON would not
    reproduce the signature. Always answers HTTP 200 (SePay
    retries up to 7× on a non-2xx answer). A processed webhook
    answers exactly ``{"success": true}`` — SePay counts any other
    body as a failed delivery, even with HTTP 200, so the outcome
    code/message are NOT included on success; rejected webhooks
    answer ``{"success": false, "code": ..., "message": ...}``
    (the detail aids debugging, retries of a rejection are
    harmless: verification is stateless and activation is
    idempotent). The ``code`` vocabulary is ``00`` processed,
    ``01`` order not found, ``04`` invalid amount, ``97`` invalid
    signature.
    """
    raw_body = await request.body()
    code, message = await billing_service.process_sepay_webhook(
        db,
        settings,
        raw_body,
        request.headers.get("x-sepay-signature"),
        request.headers.get("x-sepay-timestamp"),
    )
    if code == "00":
        return JSONResponse(content={"success": True})
    return JSONResponse(content={"success": False, "code": code, "message": message})


@org_router.post("/orders", response_model=PaymentOrderResponse, status_code=201)
async def create_order(
    body: CreateOrderRequest,
    request: Request,
    org_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("billing.purchase"))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, member = org_and_member
    ip_addr = request.client.host if request.client else "127.0.0.1"
    order = await billing_service.create_order(
        db,
        settings,
        org.id,
        member.user_id,
        body.plan_code,
        body.return_url,
        body.confirm_plan_change,
        ip_addr,
        provider=body.provider,
        billing_period=body.billing_period,
    )
    return PaymentOrderResponse(**await billing_service.order_response(db, order, settings))


@org_router.get("/orders")
async def list_orders(
    org_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("billing.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
):
    org, _ = org_and_member
    page, page_size = pagination
    orders, total = await billing_service.list_orders(db, org.id, page, page_size)
    items = [
        PaymentOrderResponse(**await billing_service.order_response(db, order, settings))
        for order in orders
    ]
    return paginate(items, total, page, page_size)


@org_router.get("/orders/{order_id}", response_model=PaymentOrderResponse)
async def get_order(
    order_id: uuid.UUID,
    org_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("billing.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    org, _ = org_and_member
    order = await billing_service.get_order(db, org.id, order_id)
    return PaymentOrderResponse(**await billing_service.order_response(db, order, settings))


@org_router.get("/subscription", response_model=SubscriptionResponse | None)
async def get_subscription(
    org_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("billing.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    plan, subscription = await billing_service.get_current_plan(db, org.id)
    if subscription is None:
        return None
    return SubscriptionResponse(
        **billing_service.subscription_response(subscription, plan)  # type: ignore[arg-type]
    )


@org_router.post("/subscription/cancel", response_model=SubscriptionResponse)
async def cancel_subscription(
    org_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("billing.purchase"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, member = org_and_member
    subscription = await billing_service.cancel_subscription(db, org.id, member.user_id)
    plan, _ = await billing_service.get_current_plan(db, org.id)
    return SubscriptionResponse(
        **billing_service.subscription_response(subscription, plan)  # type: ignore[arg-type]
    )


@org_router.get("/entitlements", response_model=EntitlementsResponse)
async def get_entitlements(
    org_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("billing.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, member = org_and_member
    entitlements = await billing_service.get_entitlements(db, org.id, member.user_id)
    plan = entitlements["plan"]
    subscription = entitlements["subscription"]
    return EntitlementsResponse(
        plan=PlanResponse(**billing_service.plan_response(plan)),
        subscription=(
            SubscriptionResponse(
                **billing_service.subscription_response(subscription, plan)  # type: ignore[arg-type]
            )
            if subscription is not None
            else None
        ),
        websites_used=entitlements["websites_used"],
        websites_limit=entitlements["websites_limit"],
        audits_used_this_month=entitlements["audits_used_this_month"],
        audits_limit=entitlements["audits_limit"],
        browser_scans_used_this_month=entitlements["browser_scans_used_this_month"],
        browser_scans_limit=entitlements["browser_scans_limit"],
        organizations_used=entitlements["organizations_used"],
        organizations_limit=entitlements["organizations_limit"],
    )
