"""Hidden (archived) plan flag (batch 26.68).

Adds ``plans.is_hidden`` (default false). A hidden plan disappears
from every customer-facing plan list — the public pricing page,
the in-app plans page, the public/authenticated plan APIs and the
public chatbot's pricing answer — and can no longer be bought or
assigned to a new subscription. Existing subscriptions on the
plan keep working until they end or are cancelled, and payment
orders / subscriptions keep referencing the plan row, so billing
history is preserved. The platform admin still sees hidden plans
in Quản trị > Gói dịch vụ with a "Đã ẩn" label and can unhide
them. This is the escape hatch for the live 2,000 VND
"Siêu Khuyến Mãi" test plan, which cannot be deleted while a
subscription references it.
"""

import sqlalchemy as sa

from alembic import op

revision = "0029_plan_is_hidden"
down_revision = "0028_org_creator_snapshot"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "plans",
        sa.Column("is_hidden", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("plans", "is_hidden")
