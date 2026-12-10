"""Billing models — SePay only (since 2026-12-03).

- ``Plan``: the four sample plans (Free / Starter / Growth /
  Enterprise). Plans are *defined in code* (``PLANS`` in
  ``app.services.billing_service`` — the single source of truth) and
  stored in this table so subscriptions and orders can reference them
  by foreign key. ``ensure_plans_seeded`` creates the rows on demand,
  so the table is correct both under Alembic migrations and under the
  test suite (which uses ``create_all``, never migrations).
- ``Subscription``: one row per billing period. At most one row per
  organization is ``active`` — enforced in the service layer (a
  partial unique index would render differently on PostgreSQL and
  SQLite, so it is deliberately not a database constraint; see
  ``docs/billing/DECISIONS.md``).
- ``PaymentOrder``: one row per payment attempt (SePay bank
  transfer). ``provider`` is always ``sepay``; the order carries
  the SePay payment code and transaction id. The raw webhook
  payload is stored on the row for audit, and ``subscription_id``
  is set when a successful webhook activates a subscription, so
  the payment history shows which order is behind the current
  subscription.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, OrganizationScopedMixin


class SubscriptionStatus(enum.StrEnum):
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class BillingPeriod(enum.StrEnum):
    """How long one paid billing period lasts.

    Monthly = 1 calendar month, yearly = 12 calendar months.
    The yearly price is 10 monthly payments (2 months free) —
    see ``YEARLY_MONTHS_CHARGED`` in ``app.services.billing_service``.
    The browser-scan limit is a MONTHLY quota and does not change
    with the period (see ``docs/billing/DECISIONS.md``).
    """

    MONTHLY = "monthly"
    YEARLY = "yearly"


class PaymentStatus(enum.StrEnum):
    PENDING = "pending"
    PAID = "paid"
    FAILED = "failed"


class PaymentProvider(enum.StrEnum):
    """Which gateway a payment order went through. SePay is the
    only provider (VNPay and PayOS were removed 2026-12-03)."""

    SEPAY = "sepay"


class Plan(Base):
    """A sellable plan. Prices and limits are *sample* values (see
    ``docs/billing/DECISIONS.md``), not surveyed market prices."""

    __tablename__ = "plans"

    code: Mapped[str] = mapped_column(String(30), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    price_monthly_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    # Yearly price (12 months of service for 10 monthly payments —
    # 2 months free). 0 for Free. Stored, never computed at runtime.
    price_yearly_vnd: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Legacy columns (batch 26.28): every organization may register
    # at most 1 website regardless of plan and audits have no
    # monthly limit, so nothing reads these for enforcement or
    # display. They stay in the DB (no migration) with their old
    # values; new plan rows are written with 1 / None.
    max_websites: Mapped[int] = mapped_column(Integer, nullable=False)
    max_audits_per_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Max browser scans (one scan = one page) in the current UTC
    # calendar month (batch #23, task 3). None means unlimited
    # (Enterprise). Free 5, Starter 20, Growth 100.
    max_browser_scans_per_month: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Max organizations one user may OWN (batch #22). None means
    # unlimited. This is a per-USER limit, not per organization.
    max_organizations: Mapped[int | None] = mapped_column(Integer, nullable=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    features: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    is_sample: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # "Best value" badge on the pricing page (batch 26.29): admin
    # picks exactly one featured plan; not hardcoded to Growth.
    is_featured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Hidden (archived) plan (batch 26.68): hidden plans vanish
    # from every customer-facing plan list and can no longer be
    # bought or assigned, while existing subscriptions keep
    # working until they end and billing history is preserved.
    # The admin still sees them in Quản trị > Gói dịch vụ.
    is_hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Process Mining premium switch (batch 26.45), admin-editable:
    # on = every NEW premium feature unlocked, off = all of them
    # locked. The existing mining views are available on every plan.
    process_mining_premium_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )

    subscriptions: Mapped[list[Subscription]] = relationship("Subscription", back_populates="plan")


class Subscription(Base, OrganizationScopedMixin):
    __tablename__ = "subscriptions"

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[SubscriptionStatus] = mapped_column(
        Enum(
            SubscriptionStatus,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=SubscriptionStatus.ACTIVE,
        index=True,
    )
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Which period this subscription covers: "monthly" (1 month) or
    # "yearly" (12 months). A renewal extends by the same period; a
    # change of plan OR period replaces the subscription.
    billing_period: Mapped[BillingPeriod] = mapped_column(
        Enum(
            BillingPeriod,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=BillingPeriod.MONTHLY,
    )
    # Cancelled by the customer: stays active (and usable) until
    # ``end_at``, then expires instead of renewing.
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    plan: Mapped[Plan] = relationship("Plan", back_populates="subscriptions")


class PaymentOrder(Base, OrganizationScopedMixin):
    __tablename__ = "payment_orders"

    plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plans.id", ondelete="RESTRICT"), nullable=False
    )
    # Set when a successful webhook activates a subscription for this order.
    subscription_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("subscriptions.id", ondelete="SET NULL"), nullable=True
    )
    txn_ref: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    amount_vnd: Mapped[int] = mapped_column(Integer, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False, default="VND")
    # The billing period this order pays for. The amount is the
    # plan's price for that period, and activation extends the
    # subscription by 1 month (monthly) or 12 months (yearly).
    billing_period: Mapped[BillingPeriod] = mapped_column(
        Enum(
            BillingPeriod,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=BillingPeriod.MONTHLY,
    )
    provider: Mapped[PaymentProvider] = mapped_column(
        Enum(
            PaymentProvider,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=PaymentProvider.SEPAY,
        index=True,
    )
    # SePay: the payment code the customer puts in the transfer
    # content ("TC" + 8 digits, max 10 chars — the SePay limit), and
    # the SePay transaction id from the webhook (audit + duplicate
    # detection).
    sepay_payment_code: Mapped[str | None] = mapped_column(
        String(10), unique=True, nullable=True, index=True
    )
    sepay_transaction_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[PaymentStatus] = mapped_column(
        Enum(
            PaymentStatus,
            native_enum=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=PaymentStatus.PENDING,
        index=True,
    )
    order_info: Mapped[str] = mapped_column(String(300), nullable=False)
    payment_url: Mapped[str] = mapped_column(Text, nullable=False)
    return_url: Mapped[str] = mapped_column(String(500), nullable=False)
    # Raw SePay webhook payload, stored verbatim for audit.
    ipn_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    ipn_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    plan: Mapped[Plan] = relationship("Plan")
    subscription: Mapped[Subscription | None] = relationship("Subscription")
