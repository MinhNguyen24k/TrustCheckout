"""Plan features rewritten to match reality (batch #21, 2026-12-06).

The seeded ``features`` lists implied per-plan gating that the code
never enforced: the only real entitlements are ``max_websites`` and
``max_audits_per_month`` (see ``billing_service.check_website_limit``
/ ``check_audit_limit``), so a Free org can already use CSV import,
journey, process mining, risk, recommendations and reports. The old
lists ("Basic dark-pattern detection" on Free, "Funnel analytics" /
"Basic reports" on Starter, "Advanced reports" on Growth,
"Everything in Growth" on Enterprise) therefore misdescribed the
product. This migration sets all four plans to the SAME analysis
feature set — the plans differ only in limits and price — and drops
the number from the Free description ("Try TrustCheckout on one
website."), which went stale the moment an admin changed the limit.

One-time data migration, not a startup sync: the admin can edit
``features`` via PATCH, and a startup sync would silently overwrite
those edits. Only ``features`` (and the Free ``description``) are
touched — prices, ``max_websites`` and ``max_audits_per_month`` are
left exactly as they are, including any admin edits (e.g. a Free
row raised to 3 websites / 19 audits per month keeps those values).
"""

import sqlalchemy as sa

from alembic import op

revision = "0018_plan_features_truthful"
down_revision = "0017_org_created_by"
branch_labels = None
depends_on = None

ANALYSIS_FEATURES = [
    "Dark-pattern detection",
    "CSV import",
    "Customer journey analytics",
    "Process mining",
    "Risk assessment",
    "Recommendation engine",
    "Reports",
    "Overview",
]

# code -> (features, description or None to leave it unchanged)
NEW_VALUES = {
    "free": (list(ANALYSIS_FEATURES), "Try TrustCheckout for free."),
    "starter": (list(ANALYSIS_FEATURES), None),
    "growth": (list(ANALYSIS_FEATURES), None),
    "enterprise": (
        [*ANALYSIS_FEATURES, "Custom limits on request", "Priority support (sample)"],
        None,
    ),
}

OLD_VALUES = {
    "free": (["Basic dark-pattern detection", "Overview"], "Try TrustCheckout on one website."),
    "starter": (
        ["Dark-pattern detection", "CSV import", "Funnel analytics", "Basic reports"],
        None,
    ),
    "growth": (
        [
            "Customer journey analytics",
            "Process mining",
            "Risk assessment",
            "Recommendation engine",
            "Advanced reports",
        ],
        None,
    ),
    "enterprise": (
        ["Everything in Growth", "Custom limits on request", "Priority support (sample)"],
        None,
    ),
}


def _apply(values: dict[str, tuple[list[str], str | None]]) -> None:
    plans = sa.table(
        "plans",
        sa.column("code", sa.String),
        sa.column("description", sa.String),
        sa.column("features", sa.JSON),
    )
    bind = op.get_bind()
    for code, (features, description) in values.items():
        changes: dict = {"features": features}
        if description is not None:
            changes["description"] = description
        bind.execute(plans.update().where(plans.c.code == code).values(**changes))


def upgrade() -> None:
    _apply(NEW_VALUES)


def downgrade() -> None:
    _apply(OLD_VALUES)
