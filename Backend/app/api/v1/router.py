"""Versioned API router (/api/v1). Phase 8: health + auth + organizations
+ overview + websites + data management (CSV import / datasets) +
website audits (Playwright worker) + dark-pattern detection +
customer journey analytics (funnel / sessions) + process mining
(DFG / variants / bottlenecks / conformance)."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1 import (
    admin,
    audits,
    auth,
    billing,
    chat,
    datasets,
    findings,
    health,
    journey,
    notifications,
    organizations,
    overview,
    process_mining,
    process_premium,
    recommendations,
    reports,
    risk,
    settings,
    websites,
)
from app.core.config import Settings, get_settings

router = APIRouter()


@router.get("/health")
async def api_health(settings: Settings = Depends(get_settings)):
    """Readiness: 200 while the database is up and a configured
    Redis (if any) answers, 503 otherwise. A blank REDIS_URL means
    the audit worker is not enabled here (``disabled``), which never
    makes the service degraded on its own (batch 26.73)."""
    from fastapi.responses import JSONResponse

    db_ok, db_detail = await health.check_database(settings)
    redis_status, redis_detail = await health.check_redis(settings)
    status = health.overall_status(db_ok, redis_status)
    payload = {
        "status": status,
        "service": "trustcheckout-api",
        "checks": {
            "database": {"status": "ok" if db_ok else "down", "detail": db_detail},
            "redis": {"status": redis_status, "detail": redis_detail},
        },
    }
    return JSONResponse(status_code=200 if status == "ok" else 503, content=payload)


router.include_router(admin.router)
router.include_router(auth.router)
router.include_router(organizations.router)
router.include_router(overview.router)
router.include_router(websites.router)
router.include_router(datasets.router)
router.include_router(audits.router)
router.include_router(findings.router)
router.include_router(journey.router)
router.include_router(process_mining.router)
router.include_router(process_premium.router)
router.include_router(process_premium.tracking_router)
router.include_router(recommendations.router)
router.include_router(risk.router)
router.include_router(reports.router)
router.include_router(settings.router)
router.include_router(billing.router)
router.include_router(billing.org_router)
router.include_router(chat.router)
router.include_router(notifications.router)
