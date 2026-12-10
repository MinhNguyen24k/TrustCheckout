"""Process Mining premium level per plan (batches 26.43/26.44).

Adds ``plans.process_mining_level``. Since batch 26.44 the level
gates only the NEW premium Process Mining features (1 none,
2 automatic collection + alerts, 3 + journey segments / step
configuration / simulation, 4 + remediation + dark-pattern
impact); the existing mining views are available at every level.
Existing plans are backfilled so the demo keeps working without
admin configuration: seeded codes map Free 1 / Starter 2 /
Growth 3 / Enterprise 4, and admin-created plans derive a level
from their monthly price (free 1, paid below Growth's price 2,
below Enterprise's price 3, otherwise 4). Admins can adjust the
level per plan afterwards.
"""

import sqlalchemy as sa

from alembic import op

revision = "0025_plan_process_mining_level"
down_revision = "0024_user_notifications"
branch_labels = None
depends_on = None


def upgrade() -> None:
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
        """
        UPDATE plans SET process_mining_level = CASE
            WHEN code = 'free' THEN 1
            WHEN code = 'starter' THEN 2
            WHEN code = 'growth' THEN 3
            WHEN code = 'enterprise' THEN 4
            WHEN price_monthly_vnd <= 0 THEN 1
            WHEN price_monthly_vnd < 799000 THEN 2
            WHEN price_monthly_vnd < 2990000 THEN 3
            ELSE 4
        END
        """
    )


def downgrade() -> None:
    op.drop_column("plans", "process_mining_level")
