"""Browser-assisted scan (batch #13, 2026-12-06).

A browser scan is a dark-pattern detection run over HTML the user
supplied — pasted in the app or captured by the Chrome extension
from the page they are viewing in their own browser. It has no
audit job (server-side Playwright never ran), so:

- ``detection_runs.audit_job_id`` / ``findings.audit_job_id`` /
  ``findings.audit_page_id`` become nullable (a browser scan has
  neither a job nor a collected page row);
- ``detection_runs.source`` marks the origin: "audit" (every row
  created before this migration, and every audit detection run)
  or "browser";
- ``detection_runs.html_path`` records where the submitted HTML is
  stored on disk (``browser-scans/<run-id>.html`` under the storage
  root), so a scan is reproducible from the stored evidence.

No AuditJob row is created by a browser scan, so the monthly audit
quota (which counts AuditJob rows) is never consumed by one.
"""

import sqlalchemy as sa

from alembic import op

revision = "0016_browser_scan"
down_revision = "0015_yearly_billing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("detection_runs", recreate="always") as batch_op:
        batch_op.alter_column("audit_job_id", nullable=True)
        batch_op.add_column(
            sa.Column("source", sa.String(length=20), server_default="audit", nullable=False),
        )
        batch_op.add_column(sa.Column("html_path", sa.String(length=500), nullable=True))
    with op.batch_alter_table("findings", recreate="always") as batch_op:
        batch_op.alter_column("audit_job_id", nullable=True)
        batch_op.alter_column("audit_page_id", nullable=True)


def downgrade() -> None:
    with op.batch_alter_table("findings", recreate="always") as batch_op:
        batch_op.alter_column("audit_page_id", nullable=False)
        batch_op.alter_column("audit_job_id", nullable=False)
    with op.batch_alter_table("detection_runs", recreate="always") as batch_op:
        batch_op.drop_column("html_path")
        batch_op.drop_column("source")
        batch_op.alter_column("audit_job_id", nullable=False)
