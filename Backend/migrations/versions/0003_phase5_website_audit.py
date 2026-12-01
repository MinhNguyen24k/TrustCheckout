"""Phase 5 — website audit.

Creates: audit_jobs, audit_pages, audit_evidence, audit_findings.

Notes:
- ``audit_jobs.config`` freezes the start-request snapshot
  (start_url, max_pages, max_depth, allowed page types, per-page
  timeout), so a later change to defaults cannot change what an
  already-started run does.
- Evidence files are never stored in the database;
  ``audit_evidence.stored_path`` is a relative path inside the
  storage adapter root
  (``audits/<audit_id>/<page_id>/screenshot.png`` or
  ``.../snapshot.html``).
- ``audit_evidence.finding_id`` is a plain UUID column (no FK):
  ``audit_findings.evidence_id`` already references
  ``audit_evidence``, so a second FK would create a mutual FK cycle
  between the two tables. The link is maintained by the worker,
  which writes both sides in one commit.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-01
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("website_id", sa.Uuid(), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=32), server_default="queued", nullable=False),
        sa.Column("progress", sa.Integer(), server_default="0", nullable=False),
        sa.Column("config", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("pages_collected", sa.Integer(), server_default="0", nullable=False),
        sa.Column("pages_failed", sa.Integer(), server_default="0", nullable=False),
        sa.Column("robots_respected", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["websites.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_jobs_website_id", "audit_jobs", ["website_id"])
    op.create_index("ix_audit_jobs_organization_id", "audit_jobs", ["organization_id"])

    op.create_table(
        "audit_pages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("website_id", sa.Uuid(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=True),
        sa.Column("status_code", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), server_default="pending", nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("load_ms", sa.Integer(), nullable=True),
        sa.Column("has_meta_description", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("forms_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("buttons_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["audit_id"], ["audit_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["website_id"], ["websites.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_pages_audit_id", "audit_pages", ["audit_id"])
    op.create_index("ix_audit_pages_website_id", "audit_pages", ["website_id"])

    # Created before audit_findings (audit_findings.evidence_id
    # references this table); finding_id is a plain column, no FK
    # (see the module docstring above).
    op.create_table(
        "audit_evidence",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("page_id", sa.Uuid(), nullable=True),
        sa.Column("finding_id", sa.Uuid(), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("stored_path", sa.Text(), nullable=False),
        sa.Column("selector", sa.String(length=512), nullable=True),
        sa.Column("excerpt_text", sa.Text(), nullable=True),
        sa.Column("captured_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["audit_id"], ["audit_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["page_id"], ["audit_pages.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_evidence_audit_id", "audit_evidence", ["audit_id"])
    op.create_index("ix_audit_evidence_page_id", "audit_evidence", ["page_id"])

    op.create_table(
        "audit_findings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("audit_id", sa.Uuid(), nullable=False),
        sa.Column("page_id", sa.Uuid(), nullable=False),
        sa.Column("check_code", sa.String(length=64), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
        sa.ForeignKeyConstraint(["audit_id"], ["audit_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["page_id"], ["audit_pages.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["evidence_id"], ["audit_evidence.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_findings_audit_id", "audit_findings", ["audit_id"])
    op.create_index("ix_audit_findings_page_id", "audit_findings", ["page_id"])


def downgrade() -> None:
    op.drop_table("audit_findings")
    op.drop_table("audit_evidence")
    op.drop_table("audit_pages")
    op.drop_table("audit_jobs")
