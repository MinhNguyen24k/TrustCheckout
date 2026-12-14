"""Add sessions.revoked_reason (batch 26.86).

Refresh-token rotation revokes the old session. When the rotation
response is lost (timeout, backend restart) or another tab rotates
first, the browser keeps presenting the previous token and every
request fails with 401 "Authentication required" even though the
30-day refresh cookie should still work. Recording *why* a session
was revoked lets the refresh endpoint give a short grace window to
recently rotated tokens only, while logout / logout-all / password
reset stay immediately final. Existing rows keep NULL, which means
no grace — the safe default.
"""

import sqlalchemy as sa

from alembic import op

revision = "0033_session_revoked_reason"
down_revision = "0032_source_type_length"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "sessions",
        sa.Column("revoked_reason", sa.String(length=20), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("sessions", "revoked_reason")
