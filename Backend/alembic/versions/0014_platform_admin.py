"""Platform admin panel (2026-12-03) — merged into the app.

- Adds ``users.is_platform_admin`` (boolean, default false). The
  platform superadmin is a SEPARATE concept from the
  per-organization roles (Owner/Admin/Analyst/Viewer); the flag is
  set only by the ``promote_admin.py`` CLI script — there is no API
  to grant it and no default admin account.
- Creates ``admin_action_log`` (append-only, platform-level; see
  ``app.models.admin``). It has no organization requirement, unlike
  the per-org ``activity_log``.
"""

import sqlalchemy as sa
from sqlalchemy import JSON
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0014_platform_admin"
down_revision = "0013_remove_vnpay_payos"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_platform_admin", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_table(
        "admin_action_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("actor_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("entity_type", sa.String(length=60), nullable=False),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("detail", JSON, nullable=False, server_default="{}"),
        sa.ForeignKeyConstraint(["actor_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_admin_action_log_action", "admin_action_log", ["action"], unique=False)
    op.create_index(
        "ix_admin_action_log_created_at",
        "admin_action_log",
        ["created_at"],
        unique=False,
    )
    op.create_index("ix_admin_action_log_actor", "admin_action_log", ["actor_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_admin_action_log_actor", table_name="admin_action_log")
    op.drop_index("ix_admin_action_log_created_at", table_name="admin_action_log")
    op.drop_index("ix_admin_action_log_action", table_name="admin_action_log")
    op.drop_table("admin_action_log")
    op.drop_column("users", "is_platform_admin")
