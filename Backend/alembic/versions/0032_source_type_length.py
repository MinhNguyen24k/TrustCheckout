"""Widen recommendations.source_type to VARCHAR(20) (batch 26.79).

Root cause of the live 500 after batch 26.78: the column created in
0007 is VARCHAR(10) because SQLAlchemy sizes a non-native enum to its
longest value at creation time ("bottleneck"). Batch 26.78 added
"premium_issue" (13 chars) and migration 0031 only replaced the CHECK
constraint, so PostgreSQL rejected premium recommendation inserts
with "value too long for type character varying(10)". SQLite ignores
VARCHAR length, which is why local tests passed.

0031 is also fixed in place for fresh installs; this migration
repairs databases that already ran the original 0031 (production).
Idempotent: widening an already-wide column is a no-op in effect.
"""

import sqlalchemy as sa

from alembic import op

revision = "0032_source_type_length"
down_revision = "0031_premium_issue_source"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "recommendations",
            "source_type",
            type_=sa.String(length=20),
            existing_type=sa.String(length=10),
            existing_nullable=False,
        )
    else:
        with op.batch_alter_table("recommendations") as batch_op:
            batch_op.alter_column(
                "source_type",
                type_=sa.String(length=20),
                existing_type=sa.String(length=10),
                existing_nullable=False,
            )


def downgrade() -> None:
    # VARCHAR(13) still fits every current value including
    # "premium_issue"; never shrink back to the broken 10.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "recommendations",
            "source_type",
            type_=sa.String(length=13),
            existing_type=sa.String(length=20),
            existing_nullable=False,
        )
    else:
        with op.batch_alter_table("recommendations") as batch_op:
            batch_op.alter_column(
                "source_type",
                type_=sa.String(length=13),
                existing_type=sa.String(length=20),
                existing_nullable=False,
            )
