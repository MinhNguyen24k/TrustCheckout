"""Billing migration — Phase B (VNPay Sandbox first).

Creates: plans, subscriptions, payment_orders. Seeds the four sample
plans (the same values as ``PLANS`` in
``app.services.billing_service``, the single source of truth).

One active subscription per organization is enforced in the service
layer, not by a partial unique index: a ``postgresql_where`` partial
index would render differently on PostgreSQL and SQLite (the test
suite runs on SQLite), so the invariant lives in
``billing_service._activate_subscription`` and is covered by tests.
"""

import uuid

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0009_billing"
down_revision = "0008_phase11"
branch_labels = None
depends_on = None

PLANS = [
    {
        "code": "free",
        "name": "Free",
        "price_monthly_vnd": 0,
        "max_websites": 1,
        "max_audits_per_month": 1,
        "description": "Try TrustCheckout on one website.",
        # No website/audit count entries: the pricing cards render
        # those limits from the numeric columns already.
        "features": ["Basic dark-pattern detection", "Overview"],
    },
    {
        "code": "starter",
        "name": "Starter",
        "price_monthly_vnd": 299000,
        "max_websites": 3,
        "max_audits_per_month": 4,
        "description": "For a small shop getting started with trust analytics.",
        "features": [
            "Dark-pattern detection",
            "CSV import",
            "Funnel analytics",
            "Basic reports",
        ],
    },
    {
        "code": "growth",
        "name": "Growth",
        "price_monthly_vnd": 799000,
        "max_websites": 10,
        "max_audits_per_month": None,
        "description": "For a growing store that audits and analyses continuously.",
        "features": [
            "Customer journey analytics",
            "Process mining",
            "Risk assessment",
            "Recommendation engine",
            "Advanced reports",
        ],
    },
    {
        "code": "enterprise",
        "name": "Enterprise",
        "price_monthly_vnd": 2990000,
        "max_websites": 50,
        "max_audits_per_month": None,
        "description": "For larger businesses with custom needs (sample terms).",
        "features": [
            "Everything in Growth",
            "Custom limits on request",
            "Priority support (sample)",
        ],
    },
]


def _timestamps():
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "plans",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.Column("code", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("price_monthly_vnd", sa.Integer(), nullable=False),
        sa.Column("max_websites", sa.Integer(), nullable=False),
        sa.Column("max_audits_per_month", sa.Integer(), nullable=True),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.Column("is_sample", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index("ix_plans_code", "plans", ["code"], unique=True)

    op.create_table(
        "subscriptions",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "active",
                "superseded",
                "expired",
                "cancelled",
                name="subscriptionstatus",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("start_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cancel_at_period_end", sa.Boolean(), nullable=False),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_subscriptions_organization_id", "subscriptions", ["organization_id"], unique=False
    )
    op.create_index("ix_subscriptions_status", "subscriptions", ["status"], unique=False)

    op.create_table(
        "payment_orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("plan_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("subscription_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("txn_ref", sa.String(length=40), nullable=False),
        sa.Column("amount_vnd", sa.Integer(), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("bank_code", sa.String(length=20), nullable=True),
        sa.Column(
            "status",
            sa.Enum("pending", "paid", "failed", name="paymentstatus", native_enum=False),
            nullable=False,
        ),
        sa.Column("order_info", sa.String(length=300), nullable=False),
        sa.Column("payment_url", sa.Text(), nullable=False),
        sa.Column("return_url", sa.String(length=500), nullable=False),
        sa.Column("vnp_transaction_no", sa.String(length=40), nullable=True),
        sa.Column("vnp_response_code", sa.String(length=10), nullable=True),
        sa.Column("ipn_payload", sa.JSON(), nullable=True),
        sa.Column("ipn_received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["subscription_id"], ["subscriptions.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("txn_ref"),
    )
    op.create_index(
        "ix_payment_orders_organization_id", "payment_orders", ["organization_id"], unique=False
    )
    op.create_index("ix_payment_orders_status", "payment_orders", ["status"], unique=False)

    plans_table = sa.table(
        "plans",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String(length=30)),
        sa.column("name", sa.String(length=60)),
        sa.column("price_monthly_vnd", sa.Integer()),
        sa.column("max_websites", sa.Integer()),
        sa.column("max_audits_per_month", sa.Integer()),
        sa.column("description", sa.String(length=500)),
        sa.column("features", sa.JSON()),
        sa.column("is_sample", sa.Boolean()),
    )
    op.bulk_insert(
        plans_table,
        [{**plan, "id": uuid.uuid4(), "is_sample": True} for plan in PLANS],
    )


def downgrade() -> None:
    op.drop_table("payment_orders")
    op.drop_table("subscriptions")
    op.drop_table("plans")
