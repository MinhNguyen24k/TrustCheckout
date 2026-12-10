"""Billing service — SePay only (since the 2026-12-03 decision:
VNPay and PayOS were removed, MoMo/ZaloPay will not be built).

Rules (decided with the user, see ``docs/billing/DECISIONS.md``
and ``docs/sepay/DECISIONS.md``):

- One active subscription per organization. Repurchasing the SAME
  plan AND the SAME billing period while Active is a renewal: the
  same subscription extends by one billing period (1 month for
  monthly, 12 months for yearly). Changing to a DIFFERENT plan OR
  a different billing period is an upgrade / downgrade: it needs
  explicit confirmation at order time, and only after a verified
  callback the old subscription becomes Superseded and the new one
  becomes the single Active one.
- Billing periods (decided with the user 2026-12-04): "monthly"
  (1 month) and "yearly" (12 months). The yearly price is 10
  monthly payments — 2 months free — stored per plan as
  ``price_yearly_vnd`` (see ``YEARLY_MONTHS_CHARGED`` below) and
  never computed at runtime. The browser-scan limit is a MONTHLY
  quota: a yearly plan has the same monthly limit as the same
  plan bought monthly.
- Paid status comes ONLY from a verified SePay webhook. The
  transfer-instructions page never activates anything. The webhook
  is verified (HMAC-SHA256 signature, payment code, amount, order)
  and idempotent: a duplicate webhook for an already-paid order
  changes nothing.
- A new organization has no subscription row and is therefore on
  the Free plan until it buys one.
- Batch 26.28 (Alan's decision): every organization may register
  at most ONE website, regardless of plan
  (``MAX_WEBSITES_PER_ORGANIZATION``; archived websites do not
  count, so archiving frees the slot). Organizations that already
  have several websites keep them — only adding another is
  blocked. Audits have NO monthly limit anymore: the old
  ``max_audits_per_month`` quota is not enforced anywhere. The
  ``plans.max_websites`` / ``plans.max_audits_per_month`` columns
  stay in the database (no migration) but are legacy values that
  nothing reads for enforcement or display.
- The remaining plan limits are enforced where the backend
  already has a natural check: browser-scan creation
  (``DetectionRun`` rows with ``source="browser"`` created in the
  current UTC calendar month; one browser scan = one page).
  Organization creation is capped per USER (batch #22): the
  number of orgs a user owns may not exceed the best
  ``max_organizations`` across the plans of those orgs (Free 1,
  Starter 3, Growth 10, Enterprise 50). Platform admins bypass
  the organization cap (not the one-website rule).
"""

from __future__ import annotations

import calendar
import json
import secrets
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.billing import (
    BillingPeriod,
    PaymentOrder,
    PaymentProvider,
    PaymentStatus,
    Plan,
    Subscription,
    SubscriptionStatus,
)
from app.models.findings import DetectionRun
from app.models.identity import OrganizationMember, Role, User
from app.models.website import Website, WebsiteStatus
from app.services import activity_log_service, email_service, payment_providers, sepay

# Yearly billing (decided with the user 2026-12-04): a yearly
# period costs 10 monthly payments — the customer pays for 10
# months and uses 12 (2 months free). The stored
# ``price_yearly_vnd`` is the source of truth; this constant only
# documents how the seed values were derived.
YEARLY_MONTHS_CHARGED = 10
MONTHS_PER_YEAR = 12

# Batch 26.28: one website per organization, for every plan. This
# constant — not the legacy ``plans.max_websites`` column — is the
# enforced limit (see ``check_website_limit``).
MAX_WEBSITES_PER_ORGANIZATION = 1

# The four sample plans. Prices and limits are SAMPLE values (the
# prototype's), labelled as such everywhere they are shown — not
# surveyed market prices. This dict is the single source of truth:
# ``ensure_plans_seeded`` writes it into the ``plans`` table, and the
# Alembic migration seeds the same rows for production databases.
#
# Honesty rule for ``features`` (batch #21, 2026-12-06): the lists
# are DISPLAY-ONLY. Enforced entitlements are the
# one-website-per-org rule, ``max_browser_scans_per_month`` and
# the Process Mining premium switch
# ``process_mining_premium_enabled`` (batch 26.45: on unlocks every
# NEW premium feature, off locks them all; the existing mining
# views are never gated. See ``check_process_mining_premium``).
# The pricing cards render the switch from that field, so feature
# bullets stay generic and
# must never imply a gate that is not enforced.
# Descriptions must not state numbers that can drift — the limits
# live in ``max_organizations`` / ``max_browser_scans_per_month``
# and are admin-editable, so a number here would go stale the
# moment an admin changes a limit.
ANALYSIS_FEATURES: list[str] = [
    "Dark-pattern detection",
    "CSV import",
    "Customer journey analytics",
    "Process mining",
    "Risk assessment",
    "Recommendation engine",
    "Reports",
    "Overview",
]

PLANS: dict[str, dict] = {
    "free": {
        "process_mining_premium_enabled": False,
        "name": "Free",
        "price_monthly_vnd": 0,
        "price_yearly_vnd": 0,
        "max_browser_scans_per_month": 5,
        "max_organizations": 1,
        "description": "Try TrustCheckout for free.",
        # No limit count entries here: the pricing cards already
        # render the organization / browser-scan limits from
        # max_organizations / max_browser_scans_per_month, and
        # listing them again would show each limit twice. (Older
        # databases still carry the old lists; the frontend
        # filters count-like entries out.)
        "features": list(ANALYSIS_FEATURES),
    },
    "starter": {
        "process_mining_premium_enabled": True,
        "name": "Starter",
        "price_monthly_vnd": 299_000,
        "price_yearly_vnd": 299_000 * YEARLY_MONTHS_CHARGED,
        "max_browser_scans_per_month": 20,
        "max_organizations": 3,
        "description": "For a small shop getting started with trust analytics.",
        "features": list(ANALYSIS_FEATURES),
    },
    "growth": {
        "process_mining_premium_enabled": True,
        "name": "Growth",
        "price_monthly_vnd": 799_000,
        "price_yearly_vnd": 799_000 * YEARLY_MONTHS_CHARGED,
        "max_browser_scans_per_month": 100,
        "max_organizations": 10,
        "description": "For a growing store that audits and analyses continuously.",
        "features": list(ANALYSIS_FEATURES),
    },
    "enterprise": {
        "process_mining_premium_enabled": True,
        "name": "Enterprise",
        "price_monthly_vnd": 2_990_000,
        "price_yearly_vnd": 2_990_000 * YEARLY_MONTHS_CHARGED,
        "max_browser_scans_per_month": None,
        "max_organizations": 50,
        "description": "For larger businesses with custom needs.",
        "features": [
            *ANALYSIS_FEATURES,
            "Custom limits on request",
            "Hỗ trợ ưu tiên",
        ],
    },
}

FREE_PLAN_CODE = "free"


def generate_txn_ref() -> str:
    """Unique merchant transaction reference, e.g. ``TC9F2A1B4C8D3E``.

    The reference is unique per order; a 12-hex-digit random suffix
    makes a collision negligible.
    """
    return "TC" + secrets.token_hex(6).upper()


def add_months(moment: datetime, months: int) -> datetime:
    """Add calendar months, clamping the day (Jan 31 + 1 month = Feb 28)."""
    month_index = moment.month - 1 + months
    year = moment.year + month_index // 12
    month = month_index % 12 + 1
    day = min(moment.day, calendar.monthrange(year, month)[1])
    return moment.replace(year=year, month=month, day=day)


async def ensure_plans_seeded(db: AsyncSession) -> dict[str, Plan]:
    """Create the four plan rows if missing; return code -> Plan."""
    rows = await db.execute(select(Plan))
    existing = {plan.code: plan for plan in rows.scalars().all()}
    for code, spec in PLANS.items():
        if code not in existing:
            plan = Plan(
                code=code,
                name=spec["name"],
                price_monthly_vnd=spec["price_monthly_vnd"],
                price_yearly_vnd=spec["price_yearly_vnd"],
                # Legacy columns (batch 26.28): kept in the DB, no
                # longer read for enforcement or display.
                max_websites=MAX_WEBSITES_PER_ORGANIZATION,
                max_audits_per_month=None,
                max_browser_scans_per_month=spec["max_browser_scans_per_month"],
                max_organizations=spec["max_organizations"],
                description=spec["description"],
                features=spec["features"],
                is_sample=True,
                is_featured=(code == "growth"),
                process_mining_premium_enabled=spec["process_mining_premium_enabled"],
            )
            db.add(plan)
            existing[code] = plan
    await db.flush()
    return existing


async def get_plan(db: AsyncSession, plan_code: str) -> Plan:
    plans = await ensure_plans_seeded(db)
    plan = plans.get(plan_code)
    if plan is None:
        raise HTTPException(status_code=404, detail=f"Unknown plan: {plan_code}")
    return plan


async def list_plans(db: AsyncSession, include_hidden: bool = False) -> list[Plan]:
    """All plans: the four seeded plans first (in ``PLANS`` order),
    then any admin-created plans (batch #23) oldest first. A custom
    plan must show up here, or the admin could create a plan and
    never see it again — and customers could never buy it.

    Batch 26.68: hidden plans are excluded by default, so every
    customer-facing caller (public/authenticated plan APIs, the
    pricing page, the in-app plans page) never offers them for a
    new purchase. Only the platform-admin list passes
    ``include_hidden=True``. Internal callers that resolve a
    customer's CURRENT plan (``get_current_plan``,
    ``get_entitlements``) never go through this function, so an
    existing subscription on a hidden plan keeps working and
    keeps displaying its plan until it ends or is cancelled."""
    plans = await ensure_plans_seeded(db)
    seeded = [plans[code] for code in PLANS]
    extra = sorted(
        (plan for code, plan in plans.items() if code not in PLANS),
        key=lambda plan: plan.created_at,
    )
    all_plans = seeded + extra
    if include_hidden:
        return all_plans
    return [plan for plan in all_plans if not plan.is_hidden]


async def list_hidden_plan_codes(db: AsyncSession) -> frozenset[str]:
    """Codes of the currently hidden plans (batch 26.68). The
    public chatbot's pricing answer is built from the static
    ``PLANS`` dict, not from this list, so it needs the hidden
    codes separately to stop quoting a hidden seeded plan."""
    plans = await ensure_plans_seeded(db)
    return frozenset(code for code, plan in plans.items() if plan.is_hidden)


async def get_active_subscription(
    db: AsyncSession, organization_id: uuid.UUID
) -> Subscription | None:
    """The org's active subscription, or None.

    An active subscription whose ``end_at`` has passed is expired:
    the row is moved to ``expired`` (and committed) so later reads
    see the Free plan instead of a stale paid one.
    """
    result = await db.execute(
        select(Subscription).where(
            Subscription.organization_id == organization_id,
            Subscription.status == SubscriptionStatus.ACTIVE,
        )
    )
    subscription = result.scalar_one_or_none()
    if subscription is None:
        return None
    end = subscription.end_at
    if end.tzinfo is None:
        end = end.replace(tzinfo=UTC)
    if end <= datetime.now(UTC):
        subscription.status = SubscriptionStatus.EXPIRED
        await db.commit()
        return None
    return subscription


async def get_current_plan(
    db: AsyncSession, organization_id: uuid.UUID
) -> tuple[Plan, Subscription | None]:
    """(plan, active subscription or None). No subscription row means Free."""
    subscription = await get_active_subscription(db, organization_id)
    if subscription is None:
        return await get_plan(db, FREE_PLAN_CODE), None
    plan = await db.get(Plan, subscription.plan_id)
    assert plan is not None  # a subscription always references a seeded plan
    return plan, subscription


async def _count_websites(db: AsyncSession, organization_id: uuid.UUID) -> int:
    result = await db.execute(
        select(func.count())
        .select_from(Website)
        .where(
            Website.organization_id == organization_id,
            Website.status != WebsiteStatus.ARCHIVED,
        )
    )
    return int(result.scalar_one())


async def _count_browser_scans_this_month(db: AsyncSession, organization_id: uuid.UUID) -> int:
    """Browser scans used in the current UTC calendar month.

    One browser scan = one page: each ``DetectionRun`` with
    ``source="browser"`` counts as 1, per organization. Audit runs
    (``source="audit"``) never count here.
    """
    now = datetime.now(UTC)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    result = await db.execute(
        select(func.count())
        .select_from(DetectionRun)
        .where(
            DetectionRun.organization_id == organization_id,
            DetectionRun.source == "browser",
            DetectionRun.created_at >= month_start,
        )
    )
    return int(result.scalar_one())


async def get_entitlements(
    db: AsyncSession,
    organization_id: uuid.UUID,
    user_id: uuid.UUID | None = None,
) -> dict:
    plan, subscription = await get_current_plan(db, organization_id)
    entitlements = {
        "plan": plan,
        "subscription": subscription,
        "websites_used": await _count_websites(db, organization_id),
        # One website per organization for every plan (26.28) —
        # never the legacy plan column.
        "websites_limit": MAX_WEBSITES_PER_ORGANIZATION,
        "browser_scans_used_this_month": await _count_browser_scans_this_month(db, organization_id),
        "browser_scans_limit": plan.max_browser_scans_per_month,
        "process_mining_premium_enabled": plan.process_mining_premium_enabled,
    }
    # Organization usage is per USER, not per org, so it is only
    # filled in when the caller passes the requesting user (the
    # billing endpoint does; the chat/admin callers do not need it
    # and get None here).
    if user_id is not None:
        entitlements.update(await get_organization_usage(db, user_id))
    else:
        entitlements.update({"organizations_used": None, "organizations_limit": None})
    return entitlements


async def _owned_organization_ids(db: AsyncSession, user_id: uuid.UUID) -> list[uuid.UUID]:
    """Ids of organizations where the user is OWNER.

    Memberships with any other role are NOT returned: being invited
    to someone else's org must neither consume the caller's own
    org quota nor raise the caller's org cap.
    """
    result = await db.execute(
        select(OrganizationMember.organization_id).where(
            OrganizationMember.user_id == user_id,
            OrganizationMember.role == Role.OWNER,
        )
    )
    return [row[0] for row in result.all()]


async def get_organization_usage(db: AsyncSession, user_id: uuid.UUID) -> dict:
    """``{organizations_used, organizations_limit, organizations_limit_plan}``.

    ``used`` counts organizations the user OWNS. ``limit`` is the
    MAX ``max_organizations`` across the plans of those owned orgs
    (a Starter org raises the cap to 3); a user who owns no org yet
    gets the Free plan's limit, so creating the first org is always
    allowed; None on any owned org's plan means unlimited.
    ``limit_plan`` names the plan that sets the cap (Free when the
    user owns no org yet, None when unlimited) so the 403 message
    can say which plan applies.
    """
    owned_org_ids = await _owned_organization_ids(db, user_id)
    if not owned_org_ids:
        free_plan = await get_plan(db, FREE_PLAN_CODE)
        return {
            "organizations_used": 0,
            "organizations_limit": free_plan.max_organizations,
            "organizations_limit_plan": free_plan.name,
        }
    best_limit: int | None = None
    best_plan_name: str | None = None
    for org_id in owned_org_ids:
        plan, _ = await get_current_plan(db, org_id)
        if plan.max_organizations is None:
            return {
                "organizations_used": len(owned_org_ids),
                "organizations_limit": None,
                "organizations_limit_plan": None,
            }
        if best_limit is None or plan.max_organizations > best_limit:
            best_limit = plan.max_organizations
            best_plan_name = plan.name
    return {
        "organizations_used": len(owned_org_ids),
        "organizations_limit": best_limit,
        "organizations_limit_plan": best_plan_name,
    }


async def check_organization_limit(db: AsyncSession, user: User) -> None:
    """Raise 403 when the user already owns their whole org quota.

    Platform admins bypass the limit. Existing orgs are never
    deleted or blocked by this — only creating a NEW org is gated,
    so a user who already owns more orgs than their limit (e.g. an
    older test account) keeps using them and just cannot create
    more. The detail is English, like the website/browser-scan
    limit errors it sits next to; the frontend surfaces it
    verbatim.
    """
    if user.is_platform_admin:
        return
    usage = await get_organization_usage(db, user.id)
    limit = usage["organizations_limit"]
    if limit is not None and usage["organizations_used"] >= limit:
        raise HTTPException(
            status_code=403,
            detail=(
                f"Organization limit reached for the {usage['organizations_limit_plan']} plan "
                f"({usage['organizations_used']}/{limit}). "
                "Upgrade the plan to create more organizations."
            ),
        )


async def check_website_limit(db: AsyncSession, organization_id: uuid.UUID) -> None:
    """Raise 403 when the org already has its one website.

    Batch 26.28: the cap is one non-archived website per
    organization for EVERY plan — the legacy
    ``plans.max_websites`` value is ignored. Organizations that
    already have several websites keep them; only creating
    another one is blocked. Archiving a website frees the slot.
    """
    used = await _count_websites(db, organization_id)
    if used >= MAX_WEBSITES_PER_ORGANIZATION:
        raise HTTPException(
            status_code=403,
            detail=(
                "Each organization can register at most 1 website, "
                "regardless of plan. Archive the current website or "
                "create another organization to register a new website."
            ),
        )


async def check_browser_scan_limit(db: AsyncSession, organization_id: uuid.UUID) -> None:
    """Raise 403 when the org already used its monthly browser-scan quota.

    One browser scan = one page. ``None`` limit (Enterprise) means
    unlimited. The detail is English, like the website limit
    error it sits next to; the frontend surfaces it verbatim.
    """
    entitlements = await get_entitlements(db, organization_id)
    limit = entitlements["browser_scans_limit"]
    if limit is not None and entitlements["browser_scans_used_this_month"] >= limit:
        plan = entitlements["plan"]
        raise HTTPException(
            status_code=403,
            detail=(
                f"Monthly browser scan limit reached for the {plan.name} plan "
                f"({entitlements['browser_scans_used_this_month']}/{limit}). "
                "Upgrade the plan to run more browser scans."
            ),
        )


async def check_process_mining_premium(db: AsyncSession, organization_id: uuid.UUID) -> None:
    """Raise 403 when the org's plan has premium switched off.

    Batch 26.45: ``process_mining_premium_enabled`` is a plain
    on/off switch gating only the NEW premium Process Mining
    features (automatic event collection, process alerts, journey
    segments, standard-step SLA/cost/owner configuration,
    simulation, automatic remediation tasks and dark-pattern
    impact) — on unlocks all of them, off locks all of them. The
    existing mining views (DFG, variants, bottlenecks,
    conformance, case-times, insights, compare) are available on
    every plan and never call this. The switch lives on the plan
    row and is admin-editable; seeded defaults: Free off,
    Starter/Growth/Enterprise on.
    """
    plan, _ = await get_current_plan(db, organization_id)
    if not plan.process_mining_premium_enabled:
        raise HTTPException(
            status_code=403,
            detail=(
                "Process Mining premium features are not activated on "
                f"the current plan ({plan.name}). Upgrade the plan to "
                "unlock them."
            ),
        )


def plan_response(plan: Plan) -> dict:
    return {
        "code": plan.code,
        "name": plan.name,
        "price_monthly_vnd": plan.price_monthly_vnd,
        "price_yearly_vnd": plan.price_yearly_vnd,
        "currency": "VND",
        "max_browser_scans_per_month": plan.max_browser_scans_per_month,
        "max_organizations": plan.max_organizations,
        "description": plan.description,
        "features": list(plan.features or []),
        "is_sample": plan.is_sample,
        "is_featured": plan.is_featured,
        # Hidden (archived) plan (batch 26.68): the admin list
        # shows it with a "Đã ẩn" label; customer-facing lists
        # never receive it (see ``list_plans``).
        "is_hidden": plan.is_hidden,
        "process_mining_premium_enabled": plan.process_mining_premium_enabled,
    }


def subscription_response(subscription: Subscription | None, plan: Plan | None) -> dict | None:
    if subscription is None:
        return None
    return {
        "id": str(subscription.id),
        "organization_id": str(subscription.organization_id),
        "plan": plan_response(plan) if plan is not None else {"code": "unknown"},
        "status": subscription.status.value,
        "billing_period": subscription.billing_period.value,
        "start_at": subscription.start_at.isoformat() if subscription.start_at else None,
        "end_at": subscription.end_at.isoformat() if subscription.end_at else None,
        "cancel_at_period_end": subscription.cancel_at_period_end,
        "created_at": subscription.created_at.isoformat() if subscription.created_at else None,
    }


async def order_response(
    db: AsyncSession, order: PaymentOrder, settings: Settings | None = None
) -> dict:
    plan = await db.get(Plan, order.plan_id)
    subscription_status = None
    if order.subscription_id is not None:
        subscription = await db.get(Subscription, order.subscription_id)
        if subscription is not None:
            subscription_status = subscription.status.value
    response = {
        "id": str(order.id),
        "organization_id": str(order.organization_id),
        "plan_code": plan.code if plan else "unknown",
        "plan_name": plan.name if plan else "unknown",
        "amount_vnd": order.amount_vnd,
        "currency": order.currency,
        "billing_period": order.billing_period.value,
        "provider": order.provider.value,
        "txn_ref": order.txn_ref,
        "status": order.status.value,
        "payment_url": order.payment_url,
        "order_info": order.order_info,
        "sepay_payment_code": order.sepay_payment_code,
        "sepay_transaction_id": order.sepay_transaction_id,
        "subscription_id": str(order.subscription_id) if order.subscription_id else None,
        "subscription_status": subscription_status,
        "paid_at": order.paid_at.isoformat() if order.paid_at else None,
        "created_at": order.created_at.isoformat() if order.created_at else None,
    }
    # SePay transfer instructions are derived from the order + the
    # server settings (the merchant's receiving bank) at response
    # time — the same bank details serve every SePay order, so they
    # are not stored per order.
    if settings is not None and order.provider == PaymentProvider.SEPAY:
        transfer_content = sepay.build_transfer_content(order.sepay_payment_code or "")
        response.update(
            {
                "sepay_bank_name": settings.sepay_bank_name,
                "sepay_bank_code": settings.sepay_bank_code,
                "sepay_account_number": settings.sepay_account_number,
                "sepay_account_holder": settings.sepay_account_holder,
                "sepay_transfer_content": transfer_content,
                "sepay_qr_url": sepay.build_vietqr_url(
                    bank_code=settings.sepay_bank_code,
                    account_number=settings.sepay_account_number,
                    amount_vnd=order.amount_vnd,
                    transfer_content=transfer_content,
                    account_holder=settings.sepay_account_holder,
                ),
            }
        )
    return response


def _sepay_configured(settings: Settings) -> bool:
    """SePay needs its webhook secret (HMAC verification) AND the
    receiving bank details (transfer instructions) to take orders.
    A half-configured SePay is reported as unconfigured, never
    offered to the customer."""
    return bool(
        settings.sepay_webhook_secret
        and settings.sepay_bank_code
        and settings.sepay_bank_name
        and settings.sepay_account_number
        and settings.sepay_account_holder
    )


def list_providers(settings: Settings) -> list[dict]:
    """Every implemented provider with whether it is configured.

    The frontend uses this to label a method unavailable instead of
    letting the customer pick it and hit a 503 afterwards.
    """
    configured = {
        "sepay": _sepay_configured(settings),
    }
    return [
        {
            "code": code,
            "name": payment_providers.PROVIDER_NAMES[code],
            "configured": configured[code],
        }
        for code in payment_providers.PROVIDERS
    ]


async def _unique_sepay_payment_code(db: AsyncSession) -> str:
    """A SePay payment code no existing order uses.

    The code is random (see ``sepay.generate_payment_code``), so
    this loop is a safety net, not the uniqueness mechanism.
    """
    for _ in range(10):
        code = sepay.generate_payment_code()
        result = await db.execute(
            select(PaymentOrder).where(PaymentOrder.sepay_payment_code == code)
        )
        if result.scalar_one_or_none() is None:
            return code
    raise HTTPException(status_code=503, detail="Could not generate a unique SePay payment code")


async def create_order(
    db: AsyncSession,
    settings: Settings,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    plan_code: str,
    return_url: str | None,
    confirm_plan_change: bool,
    ip_addr: str,
    provider: str = "sepay",
    billing_period: str = "monthly",
) -> PaymentOrder:
    """Create a pending SePay payment order.

    Nothing is activated here — activation happens only in
    :func:`process_sepay_webhook` after a verified webhook. A SePay
    order has no redirect URL — the response carries the transfer
    instructions instead. ``billing_period`` is "monthly" (1 month)
    or "yearly" (12 months); the order amount is the plan's stored
    price for that period.
    """
    if not payment_providers.is_known_provider(provider):
        raise HTTPException(status_code=422, detail=f"Unknown payment provider: {provider}")
    if billing_period not in (BillingPeriod.MONTHLY.value, BillingPeriod.YEARLY.value):
        raise HTTPException(status_code=422, detail=f"Unknown billing period: {billing_period}")
    plan = await get_plan(db, plan_code)
    if plan.code == FREE_PLAN_CODE:
        raise HTTPException(
            status_code=422, detail="The Free plan needs no payment — it is the default plan"
        )
    # Batch 26.68: a hidden plan cannot be bought — not even as a
    # renewal of an existing subscription on it. The existing
    # subscription keeps working until ``end_at`` (or cancellation)
    # and then falls back to Free. Orders created BEFORE the plan
    # was hidden are unaffected: the SePay webhook still activates
    # them (``process_sepay_webhook`` does not re-check this flag),
    # because the customer already paid for that order.
    if plan.is_hidden:
        raise HTTPException(
            status_code=422,
            detail=f"The {plan.name} plan is hidden and no longer available for purchase",
        )
    current, current_plan = None, None
    subscription = await get_active_subscription(db, organization_id)
    if subscription is not None:
        current = subscription
        current_plan = await db.get(Plan, subscription.plan_id)
    if current is not None and current_plan is not None:
        # A change of plan OR of billing period replaces the
        # subscription; only the same plan in the same period is a
        # renewal (no confirmation needed).
        period_changed = current.billing_period.value != billing_period
        if current_plan.code != plan.code or period_changed:
            if not confirm_plan_change:
                changed = (
                    f"billing period from {current.billing_period.value} to {billing_period}"
                    if period_changed and current_plan.code == plan.code
                    else f"plan from {current_plan.name} to {plan.name}"
                )
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Changing {changed} replaces the "
                        "current subscription. Repeat the request with "
                        "confirm_plan_change=true to confirm the change."
                    ),
                )
    order = await _create_sepay_order(
        db, settings, organization_id, user_id, plan, return_url, billing_period
    )
    db.add(order)
    await db.commit()
    await db.refresh(order)
    return order


async def _create_sepay_order(
    db: AsyncSession,
    settings: Settings,
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    plan: Plan,
    return_url: str | None,
    billing_period: str = "monthly",
) -> PaymentOrder:
    """A pending SePay order: no hosted payment page, no API call.

    SePay is bank transfer: the customer transfers the plan amount
    to the merchant's bank account with the payment code in the
    transfer content, and SePay webhooks the backend when the money
    arrives. This only mints the payment code — the transfer
    instructions (bank, account, VietQR URL) are derived from the
    order + settings in :func:`order_response`, and activation
    happens only in :func:`process_sepay_webhook`. The amount is the
    plan's STORED price for the requested billing period.
    """
    if not _sepay_configured(settings):
        raise HTTPException(
            status_code=503,
            detail=(
                "sepay_not_configured: set SEPAY_WEBHOOK_SECRET, SEPAY_BANK_CODE, "
                "SEPAY_BANK_NAME, SEPAY_ACCOUNT_NUMBER and SEPAY_ACCOUNT_HOLDER"
            ),
        )
    payment_code = await _unique_sepay_payment_code(db)
    period = BillingPeriod(billing_period)
    amount = plan.price_yearly_vnd if period == BillingPeriod.YEARLY else plan.price_monthly_vnd
    order_info = f"TrustCheckout {plan.name} subscription ({billing_period})"
    return PaymentOrder(
        organization_id=organization_id,
        plan_id=plan.id,
        provider=PaymentProvider.SEPAY,
        txn_ref=generate_txn_ref(),
        sepay_payment_code=payment_code,
        amount_vnd=amount,
        currency="VND",
        billing_period=period,
        status=PaymentStatus.PENDING,
        order_info=order_info,
        # SePay has no payment URL: the customer transfers manually.
        # An empty string (not a fake URL) — the frontend shows the
        # transfer instructions from the SePay fields instead.
        payment_url="",
        return_url=return_url or f"{settings.frontend_base_url}/app/billing/sepay-transfer",
        created_by_id=user_id,
    )


async def _activate_subscription(
    db: AsyncSession, order: PaymentOrder, actor_id: uuid.UUID | None
) -> Subscription:
    """Apply a paid order: renew the same plan or replace the plan.

    Called only from :func:`_activate_paid_order`, after the
    gateway callback is verified.
    """
    now = datetime.now(UTC)
    plan = await db.get(Plan, order.plan_id)
    assert plan is not None
    # The order's stored period decides the length: 1 month for
    # monthly, 12 months for yearly. The amount was already
    # verified against the order in the webhook handler.
    months = MONTHS_PER_YEAR if order.billing_period == BillingPeriod.YEARLY else 1
    active = await get_active_subscription(db, order.organization_id)
    if (
        active is not None
        and active.plan_id == plan.id
        and active.billing_period == order.billing_period
    ):
        # Renewal: the same plan in the same period — the same
        # subscription extends by one period, from its current end
        # (or from now if it somehow already ended).
        end = active.end_at
        if end.tzinfo is None:
            end = end.replace(tzinfo=UTC)
        active.end_at = add_months(max(end, now), months)
        active.cancel_at_period_end = False
        subscription = active
    else:
        if active is not None:
            # Plan change or period change: the old subscription is
            # superseded.
            active.status = SubscriptionStatus.SUPERSEDED
        subscription = Subscription(
            organization_id=order.organization_id,
            plan_id=plan.id,
            status=SubscriptionStatus.ACTIVE,
            billing_period=order.billing_period,
            start_at=now,
            end_at=add_months(now, months),
            cancel_at_period_end=False,
            created_by_id=actor_id,
        )
        db.add(subscription)
        await db.flush()
    # NB: assign AFTER the flush — ``Subscription.id`` is a
    # ``default=uuid4`` value that only exists once the row is
    # inserted. Assigning before the flush would store NULL.
    order.subscription_id = subscription.id
    await db.flush()
    return subscription


async def _activate_paid_order(
    db: AsyncSession, settings: Settings, order: PaymentOrder
) -> Subscription:
    """Shared tail of a verified SePay payment.

    The caller must already have verified the webhook (signature,
    payment code, amount, order), set ``status=PAID`` and
    ``paid_at``, and filled in the SePay fields. This applies the
    paid order (renewal or plan change), records the activity log,
    commits, and sends the payment receipt.
    """
    subscription = await _activate_subscription(db, order, order.created_by_id)
    plan = await db.get(Plan, order.plan_id)
    activity_log_service.record(
        db,
        order.organization_id,
        order.created_by_id,
        activity_log_service.ACTION_PAYMENT_COMPLETED,
        "payment_order",
        order.id,
        {
            "txn_ref": order.txn_ref,
            "amount_vnd": order.amount_vnd,
            "plan_code": plan.code if plan else "unknown",
            "billing_period": order.billing_period.value,
            "provider": order.provider.value,
            "sepay_payment_code": order.sepay_payment_code,
        },
    )
    activity_log_service.record(
        db,
        order.organization_id,
        order.created_by_id,
        activity_log_service.ACTION_SUBSCRIPTION_CHANGED,
        "subscription",
        subscription.id,
        {
            "plan_code": plan.code if plan else "unknown",
            "billing_period": subscription.billing_period.value,
            "status": "active",
        },
    )
    await db.commit()
    # Payment receipt, best effort: a mail failure must never undo
    # the activation above (the commit already happened).
    if settings.email_configured() and order.created_by_id is not None:
        payer = await db.get(User, order.created_by_id)
        if payer is not None and plan is not None:
            await email_service.send_payment_receipt_email(db, settings, order, plan, payer)
    return subscription


async def process_sepay_webhook(
    db: AsyncSession,
    settings: Settings,
    raw_body: bytes,
    signature: str | None,
    timestamp: str | None,
) -> tuple[str, str]:
    """Process one SePay webhook call. Returns ``(code, desc)``
    (``00`` processed, ``01`` order not found, ``04`` invalid
    amount, ``97`` invalid signature); the router always answers
    HTTP 200 — SePay retries up to 7× on a non-2xx answer, so
    a rejected webhook must not trigger a retry storm.

    Order of checks: signature (HMAC-SHA256 over the RAW body)
    first, then payload, transfer direction, order, duplicate,
    amount, then activation. The payment code comes from the
    payload's ``code`` field (SePay's own parse) with a fallback
    to extracting it from ``content``. A duplicate webhook for an
    already-paid order answers ``00`` and changes nothing.

    SePay has no "failed payment" signal: a transfer either
    arrives or it does not. A mismatched amount leaves the order
    pending (the customer can retry the transfer with the right
    amount) — the order is never marked failed by this webhook.
    """
    if not settings.sepay_webhook_secret:
        return "97", "Invalid signature"
    now_unix = int(datetime.now(UTC).timestamp())
    if not sepay.verify_webhook_signature(
        raw_body, signature, timestamp, settings.sepay_webhook_secret, now_unix=now_unix
    ):
        return "97", "Invalid signature"
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return "01", "Invalid payload"
    if not isinstance(payload, dict):
        return "01", "Invalid payload"
    if payload.get("transferType") != "in":
        # Money leaving the account is not a payment to us.
        return "00", "Ignored non-incoming transfer"
    code = payload.get("code") or sepay.extract_payment_code(payload.get("content"))
    if not code:
        return "01", "Order not found"
    result = await db.execute(
        select(PaymentOrder).where(PaymentOrder.sepay_payment_code == str(code))
    )
    order = result.scalar_one_or_none()
    if order is None:
        return "01", "Order not found"
    if order.status == PaymentStatus.PAID:
        return "00", "Already confirmed"
    # The money must have landed in OUR account: a transfer to a
    # different (test) account with the right code is not our
    # payment. The check is skipped when the payload carries no
    # account number at all. BIDV personal accounts receive via a
    # virtual account (VA): the QR shows the VA number while the
    # payload's accountNumber is the main account and subAccount
    # carries the VA, so either field matching is accepted.
    account_number = payload.get("accountNumber")
    sub_account = payload.get("subAccount")
    if account_number and settings.sepay_account_number not in (
        str(account_number),
        str(sub_account or ""),
    ):
        return "01", "Order not found"
    try:
        amount = int(payload.get("transferAmount") or 0)
    except (TypeError, ValueError):
        return "04", "Invalid amount"
    if amount != order.amount_vnd:
        return "04", "Invalid amount"
    now = datetime.now(UTC)
    order.ipn_payload = dict(payload)
    order.ipn_received_at = now
    transaction_id = payload.get("id")
    try:
        order.sepay_transaction_id = int(transaction_id) if transaction_id is not None else None
    except (TypeError, ValueError):
        order.sepay_transaction_id = None
    order.status = PaymentStatus.PAID
    order.paid_at = now
    await _activate_paid_order(db, settings, order)
    return "00", "Success"


async def get_order(
    db: AsyncSession, organization_id: uuid.UUID, order_id: uuid.UUID
) -> PaymentOrder:
    order = await db.get(PaymentOrder, order_id)
    if order is None or order.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="Payment order not found")
    return order


async def list_orders(
    db: AsyncSession, organization_id: uuid.UUID, page: int, page_size: int
) -> tuple[list[PaymentOrder], int]:
    stmt = select(PaymentOrder).where(PaymentOrder.organization_id == organization_id)
    count = await db.execute(select(func.count()).select_from(stmt.subquery()))
    rows = await db.execute(
        stmt.order_by(PaymentOrder.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows.scalars().all()), int(count.scalar_one())


async def cancel_subscription(
    db: AsyncSession, organization_id: uuid.UUID, user_id: uuid.UUID
) -> Subscription:
    """Cancel at period end: the subscription stays active and usable
    until ``end_at``, then expires instead of renewing."""
    subscription = await get_active_subscription(db, organization_id)
    if subscription is None:
        raise HTTPException(status_code=404, detail="No active paid subscription to cancel")
    subscription.cancel_at_period_end = True
    activity_log_service.record(
        db,
        organization_id,
        user_id,
        activity_log_service.ACTION_SUBSCRIPTION_CHANGED,
        "subscription",
        subscription.id,
        {"cancel_at_period_end": True},
    )
    await db.commit()
    await db.refresh(subscription)
    return subscription
