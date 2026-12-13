"""Recommendation source premium_issue (batch 26.78).

Premium organizations get Draft recommendations generated from
Premium Process Mining issues; they carry source_type
``premium_issue``. The column is a non-native enum (VARCHAR + CHECK
constraint), so widening the allowed values means replacing the
check constraint. The existing constraint name is discovered from
the catalog instead of assumed, and SQLite (tests/local) is handled
through batch mode.
"""

import sqlalchemy as sa

from alembic import op

revision = "0031_premium_issue_source"
down_revision = "0030_enterprise_copy"
branch_labels = None
depends_on = None

OLD_VALUES = ("finding", "journey", "bottleneck")
NEW_VALUES = ("finding", "journey", "bottleneck", "premium_issue")
CONSTRAINT_NAME = "ck_recommendations_source_type"


def _check_sql(values: tuple[str, ...]) -> str:
    listed = ", ".join(f"'{value}'" for value in values)
    return f"source_type IN ({listed})"


def _existing_source_constraints(bind) -> list[str]:
    if bind.dialect.name != "postgresql":
        return []
    rows = bind.execute(
        sa.text(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid = 'recommendations'::regclass "
            "AND contype = 'c' "
            "AND pg_get_constraintdef(oid) LIKE '%source_type%'"
        )
    ).all()
    return [row[0] for row in rows]


def _replace(values: tuple[str, ...]) -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        for name in _existing_source_constraints(bind):
            op.drop_constraint(name, "recommendations", type_="check")
        # The original column is VARCHAR(10) (longest value then was
        # "bottleneck"); "premium_issue" is 13 chars and PostgreSQL
        # rejects it with "value too long" (batch 26.79 root cause —
        # SQLite tests never saw it). Widen with headroom.
        op.alter_column(
            "recommendations",
            "source_type",
            type_=sa.String(length=20),
            existing_type=sa.String(length=10),
            existing_nullable=False,
        )
        op.create_check_constraint(CONSTRAINT_NAME, "recommendations", _check_sql(values))
    else:
        with op.batch_alter_table("recommendations") as batch_op:
            batch_op.alter_column(
                "source_type",
                type_=sa.String(length=20),
                existing_type=sa.String(length=10),
                existing_nullable=False,
            )
            batch_op.create_check_constraint(CONSTRAINT_NAME, _check_sql(values))


def upgrade() -> None:
    _replace(NEW_VALUES)


def downgrade() -> None:
    # Premium-issue rows would violate the old constraint; they are
    # generated Drafts/work items, so downgrade removes them first.
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM recommendations WHERE source_type = 'premium_issue'"))
    _replace(OLD_VALUES)
