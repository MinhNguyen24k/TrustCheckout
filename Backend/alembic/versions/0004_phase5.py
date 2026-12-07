"""Phase 5 migration — website audit (Workflow 3).

Creates: audit_jobs, audit_pages, audit_evidences.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0004_phase5"
down_revision = "0003_phase4"
branch_labels = None
depends_on = None


def _timestamps():
    return [
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    ]


def upgrade() -> None:
    op.create_table(
        "audit_jobs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("website_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("start_url", sa.String(length=2000), nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "queued",
                "running",
                "completed",
                "partially_completed",
                "failed",
                "cancelled",
                native_enum=False,
            ),
            nullable=False,
        ),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.String(length=500), nullable=True),
        sa.Column("pages_collected", sa.Integer(), nullable=False),
        sa.Column("pages_failed", sa.Integer(), nullable=False),
        sa.Column("execution_mode", sa.String(length=20), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["websites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_audit_jobs_organization_id", "audit_jobs", ["organization_id"], unique=False
    )
    op.create_index("ix_audit_job_organization_id", "audit_jobs", ["organization_id"], unique=False)
    op.create_index("ix_audit_job_website_id", "audit_jobs", ["website_id"], unique=False)
    op.create_index("ix_audit_job_status", "audit_jobs", ["status"], unique=False)

    op.create_table(
        "audit_pages",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.Column("audit_job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("url", sa.String(length=2000), nullable=False),
        sa.Column("title", sa.String(length=500), nullable=True),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("load_time_ms", sa.Integer(), nullable=True),
        sa.Column("depth", sa.Integer(), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("collected", "failed", native_enum=False),
            nullable=False,
        ),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["audit_job_id"], ["audit_jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_pages_audit_job_id", "audit_pages", ["audit_job_id"], unique=False)
    op.create_index("ix_audit_page_audit_job_id", "audit_pages", ["audit_job_id"], unique=False)
    op.create_index("ix_audit_page_url", "audit_pages", ["audit_job_id", "url"], unique=False)

    op.create_table(
        "audit_evidences",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.Column("audit_job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("audit_page_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "kind",
            sa.Enum("html_snapshot", "screenshot", native_enum=False),
            nullable=False,
        ),
        sa.Column("stored_filename", sa.String(length=500), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["audit_job_id"], ["audit_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["audit_page_id"], ["audit_pages.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_audit_evidences_audit_job_id", "audit_evidences", ["audit_job_id"], unique=False
    )
    op.create_index(
        "ix_audit_evidence_audit_job_id", "audit_evidences", ["audit_job_id"], unique=False
    )


def downgrade() -> None:
    op.drop_table("audit_evidences")
    op.drop_table("audit_pages")
    op.drop_table("audit_jobs")
