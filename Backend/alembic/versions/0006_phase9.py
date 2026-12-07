"""Phase 9 migration — Risk Assessment (Workflow 8).

Creates: risk_assessments.
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0006_phase9"
down_revision = "0005_phase6"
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
        "risk_assessments",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        *_timestamps(),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("website_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("audit_job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("formula_version", sa.String(length=20), nullable=False),
        # Null score = no usable input (insufficient_data), not "safe".
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("band", sa.String(length=20), nullable=True),
        sa.Column("components", sa.JSON(), nullable=False),
        sa.Column("inputs", sa.JSON(), nullable=False),
        sa.Column("scope", sa.JSON(), nullable=False),
        sa.Column("computed_by_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["websites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["audit_job_id"], ["audit_jobs.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["computed_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_risk_assessment_organization_id", "risk_assessments", ["organization_id"], unique=False
    )
    op.create_index(
        "ix_risk_assessment_website_id", "risk_assessments", ["website_id"], unique=False
    )
    op.create_index(
        "ix_risk_assessment_computed_at", "risk_assessments", ["computed_at"], unique=False
    )


def downgrade() -> None:
    op.drop_table("risk_assessments")
