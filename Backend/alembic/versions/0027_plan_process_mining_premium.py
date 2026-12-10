"""Process Mining premium on/off switch per plan (batch 26.45).

Replaces the 1-4 ``plans.process_mining_level`` (batches
26.43/26.44) with the boolean
``plans.process_mining_premium_enabled``: on unlocks every NEW
premium Process Mining feature, off locks them all; the existing
mining views stay available on every plan. Existing rows convert
from their old level: level > 1 becomes on, level 1 becomes off
(so Free stays off and Starter/Growth/Enterprise stay on).
"""

import sqlalchemy as sa

from alembic import op

revision = "0027_plan_process_mining_premium"
down_revision = "0026_process_premium"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "plans",
        sa.Column(
            "process_mining_premium_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.execute("UPDATE plans SET process_mining_premium_enabled = (process_mining_level > 1)")
    op.drop_column("plans", "process_mining_level")


def downgrade() -> None:
    op.add_column(
        "plans",
        sa.Column(
            "process_mining_level",
            sa.Integer(),
            nullable=False,
            server_default="1",
        ),
    )
    op.execute(
        "UPDATE plans SET process_mining_level = "
        "CASE WHEN process_mining_premium_enabled THEN 4 ELSE 1 END"
    )
    op.drop_column("plans", "process_mining_premium_enabled")
