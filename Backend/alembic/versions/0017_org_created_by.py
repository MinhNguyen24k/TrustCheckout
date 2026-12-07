"""Organization creator (batch #14, additional scope, 2026-12-06).

Adds ``organizations.created_by_id`` — a nullable FK to ``users.id``
(ON DELETE SET NULL). The admin panel shows who created each
organization; without it the admin could not tell which account an
org belonged to, and the sole-owner delete guard (409) left a
deadlock: the owner could not be deleted while the org existed,
and the org could not be deleted at all.

Backfill: the earliest OWNER membership of each org (by
``organization_members.created_at``); orgs with no owner
membership keep NULL and display "—".

PostgreSQL note (2026-12-07, Render deploy fix): the original
version used ``batch_alter_table(..., recreate="always")`` on
``organizations``. On PostgreSQL batch mode drops the table's
primary-key constraint to rebuild the table, and that fails here
because many tables (websites, organization_members,
subscriptions, ...) have foreign keys referencing
``organizations``'s PK. Plain ``ADD COLUMN`` / ``CREATE FOREIGN
KEY`` do the same work on PostgreSQL without touching the PK, so
they are used there; the batch blocks are kept only for SQLite,
which cannot add a foreign key to an existing table any other way.
"""

import sqlalchemy as sa

from alembic import op

revision = "0017_org_created_by"
down_revision = "0016_browser_scan"
branch_labels = None
depends_on = None


def _is_sqlite() -> bool:
    return op.get_bind().dialect.name == "sqlite"


def upgrade() -> None:
    if _is_sqlite():
        with op.batch_alter_table("organizations", recreate="always") as batch_op:
            batch_op.add_column(sa.Column("created_by_id", sa.Uuid(), nullable=True))
        # Backfill before the FK is created: the earliest owner of each org.
        op.execute(
            sa.text(
                "UPDATE organizations SET created_by_id = ("
                " SELECT m.user_id FROM organization_members m"
                " WHERE m.organization_id = organizations.id AND m.role = 'owner'"
                " ORDER BY m.created_at ASC, m.user_id ASC LIMIT 1)"
            )
        )
        with op.batch_alter_table("organizations", recreate="always") as batch_op:
            batch_op.create_foreign_key(
                "fk_organizations_created_by_id",
                "users",
                ["created_by_id"],
                ["id"],
                ondelete="SET NULL",
            )
        return
    op.add_column("organizations", sa.Column("created_by_id", sa.Uuid(), nullable=True))
    # Backfill before the FK is created: the earliest owner of each org.
    op.execute(
        sa.text(
            "UPDATE organizations SET created_by_id = ("
            " SELECT m.user_id FROM organization_members m"
            " WHERE m.organization_id = organizations.id AND m.role = 'owner'"
            " ORDER BY m.created_at ASC, m.user_id ASC LIMIT 1)"
        )
    )
    op.create_foreign_key(
        "fk_organizations_created_by_id",
        "organizations",
        "users",
        ["created_by_id"],
        ["id"],
        ondelete="SET NULL",
    )


def downgrade() -> None:
    if _is_sqlite():
        with op.batch_alter_table("organizations", recreate="always") as batch_op:
            batch_op.drop_constraint("fk_organizations_created_by_id", type_="foreignkey")
            batch_op.drop_column("created_by_id")
        return
    op.drop_constraint("fk_organizations_created_by_id", "organizations", type_="foreignkey")
    op.drop_column("organizations", "created_by_id")
