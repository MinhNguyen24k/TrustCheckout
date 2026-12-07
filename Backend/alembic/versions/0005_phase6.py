"""Phase 6 migration — dark-pattern detection (Workflow 4).

Creates: detection_runs, findings.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0005_phase6"
down_revision = "0004_phase5"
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
        "detection_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("audit_job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("website_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rules_version", sa.String(length=20), nullable=False),
        sa.Column(
            "status",
            sa.Enum("running", "completed", "failed", native_enum=False),
            nullable=False,
        ),
        sa.Column("pages_scanned", sa.Integer(), nullable=False),
        sa.Column("findings_created", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error", sa.String(length=500), nullable=True),
        sa.Column("triggered_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["audit_job_id"], ["audit_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["websites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["triggered_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_detection_runs_organization_id", "detection_runs", ["organization_id"], unique=False
    )
    op.create_index(
        "ix_detection_run_organization_id", "detection_runs", ["organization_id"], unique=False
    )
    op.create_index(
        "ix_detection_run_audit_job_id", "detection_runs", ["audit_job_id"], unique=False
    )

    op.create_table(
        "findings",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("detection_run_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("audit_job_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("audit_page_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("evidence_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("page_url", sa.String(length=2000), nullable=False),
        sa.Column(
            "category",
            sa.Enum("scarcity", "sneaking", "hidden_costs", "preselection", native_enum=False),
            nullable=False,
        ),
        sa.Column(
            "severity",
            sa.Enum("low", "medium", "high", native_enum=False),
            nullable=False,
        ),
        sa.Column("rule_id", sa.String(length=20), nullable=False),
        sa.Column("rule_name", sa.String(length=200), nullable=False),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("matched_text", sa.Text(), nullable=False),
        sa.Column("selector", sa.String(length=500), nullable=False),
        sa.Column("confidence", sa.Integer(), nullable=False),
        sa.Column(
            "status",
            sa.Enum("unreviewed", "confirmed", "dismissed", "false_positive", native_enum=False),
            nullable=False,
        ),
        sa.Column("reviewed_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["detection_run_id"], ["detection_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["audit_job_id"], ["audit_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["audit_page_id"], ["audit_pages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_id"], ["audit_evidences.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reviewed_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "detection_run_id", "audit_page_id", "rule_id", name="uq_finding_run_page_rule"
        ),
    )
    op.create_index("ix_findings_organization_id", "findings", ["organization_id"], unique=False)
    op.create_index("ix_finding_organization_id", "findings", ["organization_id"], unique=False)
    op.create_index("ix_finding_audit_job_id", "findings", ["audit_job_id"], unique=False)
    op.create_index("ix_finding_category", "findings", ["category"], unique=False)
    op.create_index("ix_finding_status", "findings", ["status"], unique=False)


def downgrade() -> None:
    op.drop_table("findings")
    op.drop_table("detection_runs")
