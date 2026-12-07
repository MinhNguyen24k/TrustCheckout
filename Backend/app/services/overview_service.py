"""Business overview service — Phase 3, extended in Phases 4–11.

Aggregates only data that actually exists in the database (Phase 2
organizations, memberships, websites, verification attempts; Phase 4
datasets; Phase 5 audits; Phase 6 findings; Phase 7 journey sessions;
Phase 8 traces; Phase 9 assessments; Phase 10 recommendations;
Phase 11 reports). Every module now has a real data source, so no
module is reported as ``not_implemented`` any more.
"""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.data import Dataset
from app.models.identity import Organization, OrganizationMember, Role
from app.models.website import Website, WebsiteStatus, WebsiteVerification
from app.services import (
    audit_service,
    detection_service,
    journey_service,
    process_mining_service,
    recommendation_service,
    report_service,
    risk_service,
    website_service,
)

# Modules with no data source yet: none — every module in the
# overview now has a real data source (reports arrived in Phase 11).
NOT_IMPLEMENTED_MODULES: tuple[tuple[str, int, str], ...] = ()

# How many recent items the overview returns. Fixed, not user-supplied:
# the overview is a snapshot, not a list endpoint (lists stay paginated).
RECENT_LIMIT = 5


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


async def get_overview(db: AsyncSession, org: Organization) -> dict:
    org_id = org.id

    # --- Websites: one GROUP BY, counted from real rows. ----------------
    status_rows = await db.execute(
        select(Website.status, func.count())
        .where(Website.organization_id == org_id)
        .group_by(Website.status)
    )
    by_status = {status.value: 0 for status in WebsiteStatus}
    for status, count in status_rows.all():
        by_status[status.value] = int(count)
    total_websites = sum(by_status.values())
    verified = by_status[WebsiteStatus.VERIFIED.value]
    verified_percentage = round(100 * verified / total_websites, 1) if total_websites else None

    # --- Members: one GROUP BY. ------------------------------------------
    role_rows = await db.execute(
        select(OrganizationMember.role, func.count())
        .where(OrganizationMember.organization_id == org_id)
        .group_by(OrganizationMember.role)
    )
    by_role = {role.value: 0 for role in Role}
    for role, count in role_rows.all():
        by_role[role.value] = int(count)
    total_members = sum(by_role.values())

    # --- Recent websites (newest first). ---------------------------------
    recent_rows = await db.execute(
        select(Website)
        .where(Website.organization_id == org_id)
        .order_by(Website.created_at.desc())
        .limit(RECENT_LIMIT)
    )
    recent_websites = [website_service.website_response(w) for w in recent_rows.scalars().all()]

    # --- Verification attempts: only rows with at least one attempt. -----
    attempt_rows = await db.execute(
        select(WebsiteVerification, Website)
        .join(Website, Website.id == WebsiteVerification.website_id)
        .where(
            Website.organization_id == org_id,
            WebsiteVerification.attempts > 0,
        )
        .order_by(WebsiteVerification.last_attempt_at.desc())
        .limit(RECENT_LIMIT)
    )
    recent_attempts = [
        {
            "website_id": str(website.id),
            "website_name": website.name,
            "domain": website.domain,
            "website_status": website.status.value,
            "method": verification.method.value,
            "attempts": verification.attempts,
            "last_attempt_at": _iso(verification.last_attempt_at),
            "verified_at": _iso(verification.verified_at),
            "last_error": verification.last_error,
            "verified": verification.verified_at is not None,
        }
        for verification, website in attempt_rows.all()
    ]
    total_attempts_row = await db.execute(
        select(func.coalesce(func.sum(WebsiteVerification.attempts), 0))
        .join(Website, Website.id == WebsiteVerification.website_id)
        .where(Website.organization_id == org_id)
    )
    total_attempts = int(total_attempts_row.scalar_one())
    successful_row = await db.execute(
        select(func.count())
        .select_from(WebsiteVerification)
        .join(Website, Website.id == WebsiteVerification.website_id)
        .where(
            Website.organization_id == org_id,
            WebsiteVerification.verified_at.is_not(None),
        )
    )
    successful_verifications = int(successful_row.scalar_one())
    attempted_row = await db.execute(
        select(func.count(func.distinct(WebsiteVerification.website_id)))
        .join(Website, Website.id == WebsiteVerification.website_id)
        .where(
            Website.organization_id == org_id,
            WebsiteVerification.attempts > 0,
        )
    )
    websites_with_attempts = int(attempted_row.scalar_one())

    # --- Datasets (Phase 4): a real count of validated datasets. -------
    dataset_count_row = await db.execute(
        select(func.count()).select_from(Dataset).where(Dataset.organization_id == org_id)
    )
    dataset_count = int(dataset_count_row.scalar_one())

    modules: dict[str, dict] = {
        key: {
            "status": "not_implemented",
            "phase": phase,
            "label": f"{label} is not implemented yet (Phase {phase}). "
            "No data exists for this organization.",
            "count": None,
        }
        for key, phase, label in NOT_IMPLEMENTED_MODULES
    }
    modules["datasets"] = {
        "status": "available",
        "phase": 4,
        "label": "Data Management (CSV import) is available.",
        "count": dataset_count,
    }
    modules["audits"] = {
        "status": "available",
        "phase": 5,
        "label": "Website Audit (Playwright crawl) is available.",
        "count": await audit_service.count_audits_for_org(db, org_id),
    }
    modules["dark_patterns"] = {
        "status": "available",
        "phase": 6,
        "label": "Dark Pattern Detection (rule-based findings) is available.",
        "count": await detection_service.count_findings_for_org(db, org_id),
    }
    modules["customer_journey"] = {
        "status": "available",
        "phase": 7,
        "label": "Customer Journey Analytics is available.",
        "count": await journey_service.count_sessions_for_org(db, org_id),
    }
    modules["process_mining"] = {
        "status": "available",
        "phase": 8,
        "label": "Process Mining is available.",
        "count": await process_mining_service.count_traces_for_org(db, org_id),
    }
    modules["risk_assessments"] = {
        "status": "available",
        "phase": 9,
        "label": "Risk Assessment (TRS) is available.",
        "count": await risk_service.count_assessments_for_org(db, org_id),
    }
    modules["recommendations"] = {
        "status": "available",
        "phase": 10,
        "label": "Recommendation Engine (BPS) is available.",
        "count": await recommendation_service.count_recommendations_for_org(db, org_id),
    }
    modules["reports"] = {
        "status": "available",
        "phase": 11,
        "label": "Reports and Settings are available.",
        "count": await report_service.count_reports_for_org(db, org_id),
    }

    return {
        "organization": {"id": str(org.id), "name": org.name, "slug": org.slug},
        "generated_at": datetime.now(UTC).isoformat(),
        "websites": {
            "total": total_websites,
            "by_status": by_status,
            "verified": verified,
            "pending_verification": by_status[WebsiteStatus.PENDING_VERIFICATION.value],
            "verification_failed": by_status[WebsiteStatus.VERIFICATION_FAILED.value],
            "suspended": by_status[WebsiteStatus.SUSPENDED.value],
            "archived": by_status[WebsiteStatus.ARCHIVED.value],
            "verified_percentage": verified_percentage,
        },
        "members": {"total": total_members, "by_role": by_role},
        "recent_websites": recent_websites,
        "verification": {
            "total_attempts": total_attempts,
            "successful_verifications": successful_verifications,
            "websites_with_attempts": websites_with_attempts,
            "recent_attempts": recent_attempts,
        },
        "modules": modules,
    }
