"""Yearly billing period (2026-12-04, Alan's decision).

- ``plans.price_yearly_vnd``: the stored yearly price. Yearly = 10
  monthly payments (2 months free), so the backfill is
  ``price_monthly_vnd * 10`` (Free stays 0). The value is stored,
  never computed at runtime — the API reads this column.
- ``subscriptions.billing_period`` / ``payment_orders.billing_period``:
  "monthly" (1 month) or "yearly" (12 months), default "monthly"
  for every pre-existing row (all old orders were monthly).
- Website/audit limits are MONTHLY quotas and do not change with
  the period; no limit column is touched.
"""

import sqlalchemy as sa

from alembic import op

revision = "0015_yearly_billing"
down_revision = "0014_platform_admin"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "plans",
        sa.Column("price_yearly_vnd", sa.Integer(), server_default="0", nullable=False),
    )
    op.execute("UPDATE plans SET price_yearly_vnd = price_monthly_vnd * 10")
    op.add_column(
        "subscriptions",
        sa.Column("billing_period", sa.String(length=10), server_default="monthly", nullable=False),
    )
    op.add_column(
        "payment_orders",
        sa.Column("billing_period", sa.String(length=10), server_default="monthly", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("payment_orders", "billing_period")
    op.drop_column("subscriptions", "billing_period")
    op.drop_column("plans", "price_yearly_vnd")
