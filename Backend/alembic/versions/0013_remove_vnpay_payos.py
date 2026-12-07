"""Remove VNPay/PayOS migration — SePay-only billing (2026-12-03).

Drops the provider-specific columns that belonged to the removed
gateways from ``payment_orders``:

- PayOS: ``payos_order_code`` (plus its unique index),
  ``payos_payment_link_id``, ``payos_reference``.
- VNPay: ``vnp_transaction_no``, ``vnp_response_code``,
  ``bank_code`` (the VNPay-only bank pre-select).

Also changes the ``provider`` column's server default from
``"vnpay"`` to ``"sepay"`` (the column stays a plain string — see
``0011_payos.py`` — so no enum value needs changing at the
database level; "only sepay is valid" is enforced by the
``PaymentProvider`` enum and ``is_known_provider`` in code).

Fresh database required for pre-existing data: any database that
already holds ``vnpay`` or ``payos`` orders cannot be migrated
losslessly — those orders reference providers and columns that no
longer exist. Start from a fresh database instead (Alan's live
test database only ever held a SePay order, so this is fine).
"""

import sqlalchemy as sa

from alembic import op

revision = "0013_remove_vnpay_payos"
down_revision = "0012_sepay"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_index("ix_payment_orders_payos_order_code", table_name="payment_orders")
    with op.batch_alter_table("payment_orders", recreate="always") as batch_op:
        batch_op.drop_column("payos_order_code")
        batch_op.drop_column("payos_payment_link_id")
        batch_op.drop_column("payos_reference")
        batch_op.drop_column("vnp_transaction_no")
        batch_op.drop_column("vnp_response_code")
        batch_op.drop_column("bank_code")
        batch_op.alter_column("provider", server_default="sepay")


def downgrade() -> None:
    with op.batch_alter_table("payment_orders", recreate="always") as batch_op:
        batch_op.add_column(sa.Column("bank_code", sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column("vnp_transaction_no", sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column("vnp_response_code", sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column("payos_order_code", sa.BigInteger(), nullable=True))
        batch_op.add_column(sa.Column("payos_payment_link_id", sa.String(length=40), nullable=True))
        batch_op.add_column(sa.Column("payos_reference", sa.String(length=40), nullable=True))
        batch_op.alter_column("provider", server_default="vnpay")
    op.create_index(
        "ix_payment_orders_payos_order_code",
        "payment_orders",
        ["payos_order_code"],
        unique=True,
    )
