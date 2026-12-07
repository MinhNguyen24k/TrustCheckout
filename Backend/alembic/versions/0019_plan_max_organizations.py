"""Per-user organization-creation limit (batch #22, 2026-12-06).

The loophole: website limits (``max_websites``) and audit limits
(``max_audits_per_month``) are enforced PER ORGANIZATION, but
organization creation itself was unlimited — so a Free user could
create endless orgs and keep getting more websites and audits.
This migration adds ``plans.max_organizations`` (NULL = unlimited)
and seeds it: Free 1, Starter 3, Growth 10, Enterprise 50.

Only the new column is touched — prices, ``max_websites``,
``max_audits_per_month`` and ``features`` are left exactly as they
are, including any admin edits. The limit is enforced at org
creation (``billing_service.check_organization_limit``): the count
is the organizations where the user is OWNER, the effective limit
is the MAX across the plans of those orgs, and platform admins
bypass it. Existing orgs are never deleted or blocked.
"""

import sqlalchemy as sa

from alembic import op

revision = "0019_plan_max_organizations"
down_revision = "0018_plan_features_truthful"
branch_labels = None
depends_on = None

# plan code -> max organizations a user may own (None = unlimited).
NEW_VALUES = {
    "free": 1,
    "starter": 3,
    "growth": 10,
    "enterprise": 50,
}


def upgrade() -> None:
    op.add_column("plans", sa.Column("max_organizations", sa.Integer(), nullable=True))
    plans = sa.table(
        "plans",
        sa.column("code", sa.String),
        sa.column("max_organizations", sa.Integer),
    )
    bind = op.get_bind()
    for code, value in NEW_VALUES.items():
        bind.execute(plans.update().where(plans.c.code == code).values(max_organizations=value))


def downgrade() -> None:
    op.drop_column("plans", "max_organizations")
