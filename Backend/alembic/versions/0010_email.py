"""Email migration — creates the ``email_log`` delivery log.

No email body is stored in this table (see
``app.models.email.EmailLog``): only recipient, template, subject,
status and a short failure reason.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0010_email"
down_revision = "0009_billing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "email_log",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("recipient", sa.String(length=320), nullable=False),
        sa.Column("template", sa.String(length=60), nullable=False),
        sa.Column("subject", sa.String(length=300), nullable=False),
        sa.Column(
            "status",
            sa.Enum("sent", "failed", name="emaillogstatus", native_enum=False),
            nullable=False,
        ),
        sa.Column("error", sa.String(length=1000), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_email_log_organization_id", "email_log", ["organization_id"], unique=False)
    op.create_index("ix_email_log_recipient", "email_log", ["recipient"], unique=False)
    op.create_index("ix_email_log_status", "email_log", ["status"], unique=False)


def downgrade() -> None:
    op.drop_table("email_log")
