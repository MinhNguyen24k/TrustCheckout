"""Organization creator snapshot (batch 26.67).

Adds ``organizations.created_by_name`` / ``created_by_email`` —
nullable name/email snapshot of who created the org. Before this,
deleting the creator account nulled ``created_by_id`` (FK ON DELETE
SET NULL) and the org collapsed into the Admin "unknown creator"
group even though it was perfectly intact. New orgs record the
snapshot at creation; deleting a user refreshes it on the orgs they
created; Admin then shows the historical creator marked as a
deleted account.

Backfill: from the creator user row where it still exists.
Organizations whose creator was already deleted before this
migration keep NULL and honestly display as unknown — there is no
remaining link to recover them from.
"""

import sqlalchemy as sa

from alembic import op

revision = "0028_org_creator_snapshot"
down_revision = "0027_plan_process_mining_premium"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("created_by_name", sa.String(120), nullable=True))
    op.add_column("organizations", sa.Column("created_by_email", sa.String(320), nullable=True))
    op.execute(
        sa.text(
            "UPDATE organizations SET"
            " created_by_name = (SELECT u.name FROM users u"
            "  WHERE u.id = organizations.created_by_id),"
            " created_by_email = (SELECT u.email FROM users u"
            "  WHERE u.id = organizations.created_by_id)"
            " WHERE created_by_id IS NOT NULL"
        )
    )


def downgrade() -> None:
    op.drop_column("organizations", "created_by_email")
    op.drop_column("organizations", "created_by_name")
