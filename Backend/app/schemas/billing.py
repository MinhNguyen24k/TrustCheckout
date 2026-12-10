"""Billing schemas — Phase B.

Amounts are integer VND. Batch 26.28: plans no longer expose
``max_websites`` / ``max_audits_per_month`` — every organization
may register at most 1 website regardless of plan, and audits
have no monthly limit. The DB columns stay (no migration) as
legacy values. The plan limits that remain are
``max_organizations`` and ``max_browser_scans_per_month``
(null = unlimited).
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class CreateOrderRequest(BaseModel):
    plan_code: str = Field(..., min_length=1, max_length=30)
    # Which gateway takes the payment: "sepay" only (SePay-only
    # decision 2026-12-03). Anything else is a 422.
    provider: str = Field(default="sepay", pattern="^(sepay)$")
    # Billing period: "monthly" (1 month) or "yearly" (12 months).
    # Anything else is a 422. The amount is the plan's stored
    # price for this period.
    billing_period: str = Field(default="monthly", pattern="^(monthly|yearly)$")
    # Where the browser goes after the order is created. Display
    # only — it never activates anything.
    return_url: str | None = Field(default=None, max_length=500)
    # Required when the purchase changes the plan of an active
    # subscription (upgrade/downgrade): the customer must confirm.
    confirm_plan_change: bool = False


class PlanResponse(BaseModel):
    code: str
    name: str
    price_monthly_vnd: int
    # Stored yearly price: 10 monthly payments (2 months free).
    price_yearly_vnd: int
    currency: str = "VND"
    # Max browser scans (one scan = one page) per month (batch #23,
    # task 3); None = unlimited (Enterprise).
    max_browser_scans_per_month: int | None
    # Max organizations one user may own (batch #22); None = unlimited.
    max_organizations: int | None
    description: str
    features: list[str]
    is_sample: bool
    is_featured: bool = False
    # Hidden (archived) plan (batch 26.68): never present in the
    # customer-facing plan lists; the admin list still shows it.
    is_hidden: bool = False
    # Process Mining premium switch (batch 26.45; gates only the
    # new premium features, never the existing views).
    process_mining_premium_enabled: bool = False


class SubscriptionResponse(BaseModel):
    id: str
    organization_id: str
    plan: PlanResponse
    status: str
    # "monthly" (1 month) or "yearly" (12 months).
    billing_period: str = "monthly"
    start_at: str | None
    end_at: str | None
    cancel_at_period_end: bool
    created_at: str | None


class PaymentOrderResponse(BaseModel):
    id: str
    organization_id: str
    plan_code: str
    plan_name: str
    amount_vnd: int
    currency: str
    # "monthly" (1 month) or "yearly" (12 months).
    billing_period: str = "monthly"
    # Which gateway took the payment ("sepay" only).
    provider: str = "sepay"
    txn_ref: str
    status: str
    payment_url: str
    order_info: str
    # SePay: the payment code the customer puts in the transfer
    # content, the SePay transaction id from the webhook, and the
    # transfer instructions (bank, account, amount, content, VietQR
    # URL) — derived from the order + server settings at response
    # time, never stored per order.
    sepay_payment_code: str | None = None
    sepay_transaction_id: int | None = None
    sepay_bank_name: str | None = None
    sepay_bank_code: str | None = None
    sepay_account_number: str | None = None
    sepay_account_holder: str | None = None
    sepay_transfer_content: str | None = None
    sepay_qr_url: str | None = None
    subscription_id: str | None
    # The current status of the subscription this order activated
    # (Active / Superseded / ...), or null when it activated none.
    subscription_status: str | None
    paid_at: str | None
    created_at: str | None


class PaymentProviderResponse(BaseModel):
    code: str
    name: str
    # False when the provider's credentials are not configured: the
    # frontend labels the method unavailable instead of letting the
    # customer pick it and hit a 503 afterwards.
    configured: bool


class EntitlementsResponse(BaseModel):
    plan: PlanResponse
    subscription: SubscriptionResponse | None
    websites_used: int
    # Always 1 since batch 26.28 (one website per organization,
    # every plan); kept so the usage line can render used/limit.
    websites_limit: int
    # Browser scans used in the current UTC calendar month vs the
    # plan limit (batch #23, task 3). One scan = one page; ``None``
    # limit means unlimited (Enterprise). The Audits page renders
    # this as a "Browser scans used/limit" line.
    browser_scans_used_this_month: int
    browser_scans_limit: int | None
    # Process Mining premium switch of the current plan (26.45).
    process_mining_premium_enabled: bool = False
    # Organization usage is per USER (batch #22): how many orgs the
    # requesting user owns vs the cap from the best plan across
    # those orgs. None when the caller has no user context.
    organizations_used: int | None = None
    organizations_limit: int | None = None
