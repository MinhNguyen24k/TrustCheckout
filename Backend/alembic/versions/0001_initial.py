"""Initial migration — Phase 1.

Creates nothing except the pgcrypto extension (required for UUID
generation by Phase 2 tables) and the alembic_version baseline.
No business tables are created in Phase 1, by design.
"""

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # pgcrypto is a PostgreSQL extension; on SQLite (dev/test) there is
    # nothing to create and the statement would fail, so skip it there.
    if op.get_bind().dialect.name == "postgresql":
        op.execute('CREATE EXTENSION IF NOT EXISTS "pgcrypto"')


def downgrade() -> None:
    # pgcrypto is shared infrastructure; removing it could break other
    # objects, so downgrade intentionally leaves it in place.
    pass
