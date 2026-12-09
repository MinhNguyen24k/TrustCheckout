"""Featured (best value) plan flag (batch 26.29).

Adds ``plans.is_featured``; Growth is featured by default when it
exists. The admin can move the flag to any other plan; exactly one
plan is featured at a time (enforced in admin_service.update_plan).
"""

import sqlalchemy as sa

from alembic import op

revision = "0023_plan_is_featured"
down_revision = "0022_password_resets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "plans",
        sa.Column("is_featured", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute("UPDATE plans SET is_featured = true WHERE code = 'growth'")


def downgrade() -> None:
    op.drop_column("plans", "is_featured")
