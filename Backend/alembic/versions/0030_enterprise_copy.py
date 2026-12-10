"""Enterprise copy without "(sample)" labels (batch 26.68).

Existing databases still carry the seeded Enterprise copy with
"(sample terms)" in the description and "Priority support
(sample)" in the features list; new databases get the new copy
from ``billing_service.PLANS``. This migration updates ONLY
those two exact strings on the Enterprise row, in place, so any
admin edit to the plan's prices, limits or other features is
left untouched (a blanket rewrite would silently overwrite
those edits, the same reason migration 0018 only touched
``features`` / description).

New copy: description "For larger businesses with custom
needs." and the support feature "Hỗ trợ ưu tiên".
"""

import sqlalchemy as sa

from alembic import op

revision = "0030_enterprise_copy"
down_revision = "0029_plan_is_hidden"
branch_labels = None
depends_on = None

OLD_DESCRIPTION = "For larger businesses with custom needs (sample terms)."
NEW_DESCRIPTION = "For larger businesses with custom needs."
OLD_FEATURE = "Priority support (sample)"
NEW_FEATURE = "Hỗ trợ ưu tiên"


def _apply(description_from: str, description_to: str, feature_from: str, feature_to: str) -> None:
    plans = sa.table(
        "plans",
        sa.column("code", sa.String),
        sa.column("description", sa.String),
        sa.column("features", sa.JSON),
    )
    bind = op.get_bind()
    rows = bind.execute(
        sa.select(plans.c.description, plans.c.features).where(plans.c.code == "enterprise")
    ).all()
    for row in rows:
        changes: dict = {}
        if row.description == description_from:
            changes["description"] = description_to
        features = list(row.features or [])
        if feature_from in features:
            changes["features"] = [feature_to if f == feature_from else f for f in features]
        if changes:
            bind.execute(plans.update().where(plans.c.code == "enterprise").values(**changes))


def upgrade() -> None:
    _apply(OLD_DESCRIPTION, NEW_DESCRIPTION, OLD_FEATURE, NEW_FEATURE)


def downgrade() -> None:
    _apply(NEW_DESCRIPTION, OLD_DESCRIPTION, NEW_FEATURE, OLD_FEATURE)
