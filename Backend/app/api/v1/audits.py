"""Audit API — /api/v1/organizations/{org_id}/websites/{website_id}/audits
(Phase 5, Workflow 3). All routes are organization-scoped and
role-checked. Creating an audit returns 202 with the queued job; the
job itself is executed by the RQ worker (or inline when Redis is
down — see audit_dispatch). Dark-pattern findings are produced by
Phase 6: detection runs automatically when the job finishes, and
the report's ``summary.findings`` carries the real counts.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import require_permission
from app.models.audit import AuditJobStatus
from app.schemas.audits import (
    AuditCreate,
    AuditJobResponse,
    AuditReportResponse,
)
from app.schemas.pagination import page_params, paginate
from app.services import audit_service as service
from app.services import website_service
from app.services.audit_dispatch import dispatch_audit_job

router = APIRouter(prefix="/organizations/{org_id}/websites/{website_id}/audits", tags=["audits"])


@router.post("", status_code=202)
async def create_audit(
    payload: AuditCreate,
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("audit.create"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    org, member = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    job = await service.create_audit(
        db,
        org.id,
        website,
        member.user_id,
        str(payload.start_url) if payload.start_url is not None else None,
        payload.max_pages,
        payload.max_depth,
        payload.capture_screenshots,
    )
    mode = await dispatch_audit_job(db, job, settings=settings)
    # Inline dispatch runs the crawl in the background; refresh
    # so the response shows the job as queued/running instead of
    # the stale row — the final status arrives via polling.
    if mode == "inline":
        await db.refresh(job)
    return {
        "job": service.audit_job_response(job),
        "execution_mode": mode,
    }


@router.get("")
async def list_audits(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("audit.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    status: Annotated[AuditJobStatus | None, Query()] = None,
):
    org, _ = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    page, page_size = pagination
    rows, total = await service.list_audits(db, org.id, website.id, page, page_size, status)
    return paginate([service.audit_job_response(j) for j in rows], total, page, page_size)


@router.get("/{audit_id}", response_model=AuditJobResponse)
async def get_audit(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    audit_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("audit.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    job = await service.get_audit(db, org.id, audit_id, website.id)
    return AuditJobResponse(**service.audit_job_response(job))


@router.get("/{audit_id}/report", response_model=AuditReportResponse)
async def get_audit_report(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    audit_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("audit.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    return await service.get_audit_report(db, org.id, audit_id, website.id)


@router.get("/{audit_id}/evidence/{evidence_id}")
async def get_audit_evidence_file(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    audit_id: uuid.UUID,
    evidence_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("audit.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Serve one stored evidence file (screenshot PNG or HTML snapshot).

    Batch #8 (2026-12-06): screenshots were always captured and
    stored, but the app never showed them — the report only
    rendered two summary counts and no endpoint could fetch a
    file. The file is served inline (a screenshot opens in the
    browser; an HTML snapshot can be saved with the frontend's
    download link). ``stored_filename`` is server-generated
    ("audits/{job_id}/page-NNN.png"), but the resolved path is
    still checked to stay under the storage root, so a tampered
    row can never escape it (path traversal guard)."""
    org, _ = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    job = await service.get_audit(db, org.id, audit_id, website.id)
    evidence = await service.get_audit_evidence(db, job.id, evidence_id)
    storage_root = Path(settings.storage_path).resolve()
    path = (storage_root / evidence.stored_filename).resolve()
    if not path.is_relative_to(storage_root) or not path.is_file():
        raise HTTPException(status_code=404, detail="Audit evidence file not found")
    return FileResponse(path, media_type=evidence.content_type)


@router.post("/{audit_id}/cancel", response_model=AuditJobResponse)
async def cancel_audit(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    audit_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("audit.cancel"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    job = await service.get_audit(db, org.id, audit_id, website.id)
    job = await service.cancel_audit(db, job)
    return AuditJobResponse(**service.audit_job_response(job))
