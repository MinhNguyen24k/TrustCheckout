"""Admin panel schemas — platform superadmin only.

Plan updates are validated here: prices and limits are never
negative. ``max_organizations: null`` (batch #22) and
``max_browser_scans_per_month: null`` (batch #23) mean unlimited.
Batch 26.28: ``max_websites`` / ``max_audits_per_month`` are no
longer plan fields — every organization may register at most 1
website regardless of plan and audits have no monthly limit.
The DB columns stay (no migration) as legacy values.

Browser-scan quota (confirmed with Alan 2026-12-07, batch #23):
Free 5 / Starter 20 / Growth 100 / Enterprise unlimited (null).
The ``max_browser_scans_per_month`` column exists since
migration 0020; the seed values live in
``billing_service.PLANS``.

User management (2026-12-05, two-tier RBAC: Super admin +
Customer): the superadmin creates users directly (verified +
active, no org yet), edits name/email, locks/unlocks accounts and
grants/revokes the platform-admin flag. The guards live in
``admin_service`` (never in the schemas); see
``docs/admin/DECISIONS.md``.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class PlanCreateRequest(BaseModel):
    """Create a plan (batch #23). The code is the stable identifier
    (lowercase letters, digits, ``-``/``_``); it can never change
    afterwards, so subscriptions and orders keep referencing the
    same plan. Admin-created plans are NOT sample plans
    (``is_sample=False``) — their prices/limits are set by the
    admin, not the prototype's sample values."""

    code: str = Field(min_length=1, max_length=30, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(min_length=1, max_length=60)
    price_monthly_vnd: int = Field(ge=0)
    price_yearly_vnd: int = Field(ge=0)
    max_organizations: int | None = Field(default=None, ge=0)
    # Browser scans per month (batch #23); null = unlimited.
    max_browser_scans_per_month: int | None = Field(default=None, ge=0)
    # Process Mining premium switch (batch 26.45; gates only the
    # new premium features, never the existing views).
    process_mining_premium_enabled: bool = False
    description: str = Field(min_length=1, max_length=500)
    features: list[str] = Field(default_factory=list)


class PlanUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=60)
    price_monthly_vnd: int | None = Field(default=None, ge=0)
    price_yearly_vnd: int | None = Field(default=None, ge=0)
    max_organizations: int | None = Field(default=None, ge=0)
    # Browser scans per month (batch #23); null = unlimited. An
    # explicitly-sent null sets a nullable limit to unlimited —
    # see ``admin_service.update_plan``.
    max_browser_scans_per_month: int | None = Field(default=None, ge=0)
    description: str | None = Field(default=None, min_length=1, max_length=500)
    features: list[str] | None = None
    # Batch 26.29: setting True makes this the single featured
    # ("best value") plan and clears the flag on every other plan.
    is_featured: bool | None = None
    # Process Mining premium switch (batch 26.45; gates only the
    # new premium features, never the existing views).
    process_mining_premium_enabled: bool | None = None


class AdminPlanResponse(BaseModel):
    """PlanResponse plus the database id — the admin edit form
    PATCHes /admin/plans/{id}, so the list must expose it."""

    id: str
    code: str
    name: str
    price_monthly_vnd: int
    price_yearly_vnd: int
    currency: str = "VND"
    max_organizations: int | None
    # Browser scans per month (batch #23); null = unlimited.
    max_browser_scans_per_month: int | None = None
    description: str
    features: list[str]
    is_sample: bool
    is_featured: bool = False
    # Hidden (archived) plan (batch 26.68): the admin list shows
    # it with a "Đã ẩn" label; customer lists never receive it.
    is_hidden: bool = False
    process_mining_premium_enabled: bool = False


class AdminCreateOrganizationWithPlanRequest(BaseModel):
    """Create an organization for a user AND assign it a paid plan
    in one call (admin "create org + assign plan"). The user becomes
    the org's Owner. The Free plan cannot be assigned (422) — it is
    the implicit default; the org limit of ``create_organization``
    still applies (a user who already owns an org on the Free plan
    gets 403). If assigning the plan fails, the org is rolled back
    too — no orphan org without a plan."""

    name: str = Field(min_length=1, max_length=200)
    plan_code: str = Field(min_length=1, max_length=30)
    billing_period: str = Field(default="monthly", pattern="^(monthly|yearly)$")


class AdminAssignSubscriptionRequest(BaseModel):
    """Assign a plan to an organization without payment (batch
    #23). The new subscription becomes the single Active one; an
    existing Active subscription is superseded (same rule as a
    paid plan change). ``end_at`` overrides the period-derived
    end date when given; otherwise the period decides it (1 month
    for monthly, 12 months for yearly). The Free plan cannot be
    assigned — it is the implicit default for orgs with no
    subscription row, so an org goes back to Free by cancelling
    its paid subscription instead."""

    plan_code: str = Field(min_length=1, max_length=30)
    billing_period: str = Field(default="monthly", pattern="^(monthly|yearly)$")
    end_at: datetime | None = None


class AdminUpdateSubscriptionRequest(BaseModel):
    """Edit a customer's subscription (batch #23): change the plan
    and/or the billing period and/or the end date, in place. This
    is an admin override, not a purchase — no payment, no order.
    Only an Active subscription can be edited."""

    plan_code: str | None = Field(default=None, min_length=1, max_length=30)
    billing_period: str | None = Field(default=None, pattern="^(monthly|yearly)$")
    end_at: datetime | None = None


class AdminCreateUserRequest(BaseModel):
    """Create a user directly. The account is created verified and
    active and belongs to no organization yet — the user creates
    their org at first login, like a normal registration."""

    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(min_length=8, max_length=100)


class AdminUpdateUserRequest(BaseModel):
    """Edit name and/or email. Changing the email resets email
    verification (the new address was never verified); the user
    must verify it before signing in again."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    email: EmailStr | None = None


class AdminLockRequest(BaseModel):
    """Lock (``is_active=false``) or unlock an account. A locked
    account cannot log in and its refresh tokens stop working
    (``auth_service`` and ``deps`` both reject inactive users)."""

    is_active: bool


class AdminPlatformAdminRequest(BaseModel):
    """Grant (``is_platform_admin=true``) or revoke the platform
    superadmin flag."""

    is_platform_admin: bool


class AdminGrantOrganizationOwnerRequest(BaseModel):
    """Grant organization Owner to an existing account by email
    (batch 26.66, platform admin only). Adds the user as a member
    when needed, or promotes an existing member to Owner — the
    escape hatch when an organization cannot be deleted because
    paid billing history must be preserved and its sole Owner
    cannot be deleted either."""

    email: EmailStr
