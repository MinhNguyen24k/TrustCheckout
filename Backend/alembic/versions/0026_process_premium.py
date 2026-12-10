"""Process Mining premium features (batch 26.44).

Adds the tables behind the NEW premium capabilities gated by
``plans.process_mining_level`` (level 2 automatic collection +
alerts, level 3 journey segments / step configuration /
simulation, level 4 remediation + dark-pattern impact). The
existing Process Mining endpoints stay available at every level;
this migration only adds tables, it changes no existing data.

* ``tracking_keys`` — hashed ingest keys (plain key shown once).
* ``process_step_configs`` — standard steps with SLA / cost / owner.
* ``process_alerts`` — alerts from real data, deduped per
  organization + website + dedupe_key.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0026_process_premium"
down_revision = "0025_plan_process_mining_level"
branch_labels = None
depends_on = None


def _base_columns() -> list[sa.Column]:
    return [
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
    ]


def upgrade() -> None:
    op.create_table(
        "tracking_keys",
        *_base_columns(),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("website_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("key_prefix", sa.String(length=20), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["websites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_tracking_key_organization_id", "tracking_keys", ["organization_id"], unique=False
    )
    op.create_index("ix_tracking_key_website_id", "tracking_keys", ["website_id"], unique=False)
    op.create_index("ix_tracking_key_key_hash", "tracking_keys", ["key_hash"], unique=False)

    op.create_table(
        "process_step_configs",
        *_base_columns(),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("website_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("activity", sa.String(length=200), nullable=False),
        sa.Column("sla_minutes", sa.Float(), nullable=True),
        sa.Column("cost_per_case", sa.Float(), nullable=True),
        sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_standard", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["websites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["owner_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "website_id",
            "activity",
            name="uq_process_step_config_org_website_activity",
        ),
    )
    op.create_index(
        "ix_process_step_config_organization_id",
        "process_step_configs",
        ["organization_id"],
        unique=False,
    )
    op.create_index(
        "ix_process_step_config_website_id",
        "process_step_configs",
        ["website_id"],
        unique=False,
    )

    op.create_table(
        "process_alerts",
        *_base_columns(),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("website_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("type", sa.String(length=60), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False, server_default="medium"),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=False),
        sa.Column("dedupe_key", sa.String(length=300), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False, server_default="open"),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["websites.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "organization_id",
            "website_id",
            "dedupe_key",
            name="uq_process_alert_org_website_dedupe",
        ),
    )
    op.create_index(
        "ix_process_alert_organization_id", "process_alerts", ["organization_id"], unique=False
    )
    op.create_index("ix_process_alert_website_id", "process_alerts", ["website_id"], unique=False)
    op.create_index("ix_process_alert_status", "process_alerts", ["status"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_process_alert_status", table_name="process_alerts")
    op.drop_index("ix_process_alert_website_id", table_name="process_alerts")
    op.drop_index("ix_process_alert_organization_id", table_name="process_alerts")
    op.drop_table("process_alerts")
    op.drop_index("ix_process_step_config_website_id", table_name="process_step_configs")
    op.drop_index("ix_process_step_config_organization_id", table_name="process_step_configs")
    op.drop_table("process_step_configs")
    op.drop_index("ix_tracking_key_key_hash", table_name="tracking_keys")
    op.drop_index("ix_tracking_key_website_id", table_name="tracking_keys")
    op.drop_index("ix_tracking_key_organization_id", table_name="tracking_keys")
    op.drop_table("tracking_keys")
