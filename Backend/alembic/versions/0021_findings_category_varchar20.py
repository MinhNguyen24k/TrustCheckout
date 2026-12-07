"""Widen findings.category for the Mathur 7 taxonomy (batch #25, 2026-12-07).

Batch #25 expands ``PatternCategory`` from 4 values to 7 new ones
(plus the 2 deprecated ones kept for old findings). The column was
created in migration 0005 as ``sa.Enum(..., native_enum=False)``,
which SQLAlchemy renders as plain VARCHAR sized to the longest
value — 12 characters (``hidden_costs`` / ``preselection``) on the
live PostgreSQL. The new category ``forced_action`` is 13
characters, so inserting a PR-01/02/03 or FA-01 finding on live
PostgreSQL would fail with ``value too long for type character
varying(12)`` — silently, since every other new category fits in
12 characters and only forced_action findings would be lost.

This migration widens the column to VARCHAR(20) on PostgreSQL.
No data is changed and no CHECK constraint exists to widen (the
enum is non-native, so values were only ever validated in
application code). On SQLite the step is a no-op: SQLite ignores
VARCHAR length, and this project's alembic env has no
``render_as_batch``, so an ALTER COLUMN TYPE would fail there.
"""

import sqlalchemy as sa

from alembic import op

revision = "0021_findings_category_varchar20"
down_revision = "0020_plan_max_browser_scans"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.alter_column("findings", "category", type_=sa.String(length=20))


def downgrade() -> None:
    # Deliberately a no-op: findings created under batch #25 may
    # carry the 13-character "forced_action" value, which would not
    # fit back into VARCHAR(12). Narrowing would either fail or
    # destroy data; leaving the wider column is harmless.
    pass
