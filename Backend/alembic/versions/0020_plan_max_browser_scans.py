"""Browser-scan quota per plan (batch #23, task 3, 2026-12-07).

A browser scan is one scanned page: the user submits a page's URL
+ rendered HTML (pasted in the app or captured by the Chrome
extension) and the rule engine runs over it. Before this batch a
browser scan consumed no quota at all — no AuditJob is created, so
the monthly audit quota never counted it — so a Free org could scan
unlimited pages. This migration adds
``plans.max_browser_scans_per_month`` (NULL = unlimited) and seeds
it: Free 5, Starter 20, Growth 100, Enterprise unlimited.

Only the new column is touched — prices, ``max_websites``,
``max_audits_per_month``, ``max_organizations`` and ``features``
are left exactly as they are, including any admin edits. The limit
is enforced at scan creation
(``billing_service.check_browser_scan_limit``, called from
``create_browser_scan`` in ``app.api.v1.findings``): the count is
the ``DetectionRun`` rows with ``source="browser"`` created in the
current UTC calendar month, per organization. Audit runs never
count here, and browser scans never count toward the audit quota.
Over the limit the request is rejected with 403 before anything is
stored or scanned, so a rejected request consumes nothing.
"""

import sqlalchemy as sa

from alembic import op

revision = "0020_plan_max_browser_scans"
down_revision = "0019_plan_max_organizations"
branch_labels = None
depends_on = None

# plan code -> max browser scans per month (None = unlimited).
NEW_VALUES = {
    "free": 5,
    "starter": 20,
    "growth": 100,
    "enterprise": None,
}


def upgrade() -> None:
    op.add_column("plans", sa.Column("max_browser_scans_per_month", sa.Integer(), nullable=True))
    plans = sa.table(
        "plans",
        sa.column("code", sa.String),
        sa.column("max_browser_scans_per_month", sa.Integer),
    )
    bind = op.get_bind()
    for code, value in NEW_VALUES.items():
        bind.execute(plans.update().where(plans.c.code == code).values(max_browser_scans_per_month=value))


def downgrade() -> None:
    op.drop_column("plans", "max_browser_scans_per_month")
