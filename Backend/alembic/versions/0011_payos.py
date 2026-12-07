"""PayOS migration — adds the second billing provider to
``payment_orders``.

Adds: ``provider`` (``"vnpay"`` / ``"payos"``, server default
``"vnpay"`` so every pre-existing VNPay order stays a VNPay order),
``payos_order_code`` (the numeric order code payOS requires, unique
per payment), ``payos_payment_link_id`` and ``payos_reference``
(bank reference from the webhook). All three payOS columns are null
on VNPay orders.
"""

import sqlalchemy as sa

from alembic import op

revision = "0011_payos"
down_revision = "0010_email"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "payment_orders",
        sa.Column("provider", sa.String(length=20), server_default="vnpay", nullable=False),
    )
    op.add_column("payment_orders", sa.Column("payos_order_code", sa.BigInteger(), nullable=True))
    op.add_column(
        "payment_orders", sa.Column("payos_payment_link_id", sa.String(length=40), nullable=True)
    )
    op.add_column(
        "payment_orders", sa.Column("payos_reference", sa.String(length=40), nullable=True)
    )
    op.create_index("ix_payment_orders_provider", "payment_orders", ["provider"], unique=False)
    op.create_index(
        "ix_payment_orders_payos_order_code",
        "payment_orders",
        ["payos_order_code"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_payment_orders_payos_order_code", table_name="payment_orders")
    op.drop_index("ix_payment_orders_provider", table_name="payment_orders")
    op.drop_column("payment_orders", "payos_reference")
    op.drop_column("payment_orders", "payos_payment_link_id")
    op.drop_column("payment_orders", "payos_order_code")
    op.drop_column("payment_orders", "provider")
