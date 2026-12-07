"""SePay migration — adds the third billing provider to
``payment_orders``.

Adds: ``sepay_payment_code`` (the "TC" + 8 digits code the customer
puts in the transfer content, unique per payment — SePay codes are
at most 10 characters) and ``sepay_transaction_id`` (the SePay
transaction id from the webhook, audit + duplicate detection).
Both are null on VNPay/PayOS orders. The ``provider`` column is a
plain string (see ``0011_payos.py``), so no enum value needs
adding at the database level.
"""

import sqlalchemy as sa

from alembic import op

revision = "0012_sepay"
down_revision = "0011_payos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "payment_orders", sa.Column("sepay_payment_code", sa.String(length=10), nullable=True)
    )
    op.add_column(
        "payment_orders", sa.Column("sepay_transaction_id", sa.BigInteger(), nullable=True)
    )
    op.create_index(
        "ix_payment_orders_sepay_payment_code",
        "payment_orders",
        ["sepay_payment_code"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_payment_orders_sepay_payment_code", table_name="payment_orders")
    op.drop_column("payment_orders", "sepay_transaction_id")
    op.drop_column("payment_orders", "sepay_payment_code")
