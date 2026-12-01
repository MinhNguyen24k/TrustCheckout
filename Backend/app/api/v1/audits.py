"""Audit routes (Phase 5). Thin handlers over
app/services/audit_service.py. All reads are allowed for every
role (Viewer included); start/cancel are writes (Owner/Admin/
Analyst only) and are enforced in the service layer.

Starting an audit returns 202 ``{job_id, status: "queued"}`` (the
job API pattern). When Redis is unreachable, the worker runs
synchronously in-process via FastAPI BackgroundTasks (same code
path — see app/workers/audit_worker.py), so the endpoint still
returns 202 and the job reaches a terminal state shortly after.
"""

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.v1.deps import get_current_user, get_db
from app.models.user import User
from app.schemas.audit import (
    AuditCreate,
    AuditFindingListResponse,
    AuditFindingOut,
    AuditJobListResponse,
    AuditJobOut,
    AuditPageListResponse,
    AuditPageOut,
    AuditStartResponse,
    EvidenceListResponse,
    EvidenceOut,
)
from app.services import audit_service
from app.workers.audit_worker import process_audit_job

router = APIRouter(tags=["audits"])


def _to_job_out(job, counts: dict | None = None) -> AuditJobOut:
    out = AuditJobOut.model_validate(job)
    if counts is not None:
        out.pages_total = counts.get("pages_total", 0)
        out.findings_count = counts.get("findings_count", 0)
        out.evidence_count = counts.get("evidence_count", 0)
    return out


@router.post(
    "/websites/{website_id}/audits",
    response_model=AuditStartResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start a website audit (queued, runs in the background)",
)
def start_audit(
    website_id: uuid.UUID,
    payload: AuditCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AuditStartResponse:
    job, needs_sync_fallback = audit_service.start_audit(
        db, website_id=website_id, user=user,
        start_url=payload.start_url, max_pages=payload.max_pages,
        max_depth=payload.max_depth,
        allowed_page_types=payload.allowed_page_types,
        per_page_timeout_seconds=payload.per_page_timeout_seconds,
    )
    if needs_sync_fallback:
        background_tasks.add_task(process_audit_job, str(job.id))
    return AuditStartResponse(job_id=job.id, status="queued")


@router.get("/websites/{website_id}/audits", response_model=AuditJobListResponse)
def list_audits(
    website_id: uuid.UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AuditJobListResponse:
    items, total = audit_service.list_audits_for_website(
        db, website_id=website_id, user=user, skip=skip, limit=limit,
    )
    return AuditJobListResponse(
        items=[_to_job_out(j) for j in items],
        total=total, skip=skip, limit=limit,
    )


@router.get("/audits/{audit_id}", response_model=AuditJobOut)
def get_audit(
    audit_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AuditJobOut:
    job, counts = audit_service.get_audit(db, audit_id=audit_id, user=user)
    return _to_job_out(job, counts)


@router.get("/audits/{audit_id}/pages", response_model=AuditPageListResponse)
def list_audit_pages(
    audit_id: uuid.UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AuditPageListResponse:
    items, total = audit_service.list_pages(
        db, audit_id=audit_id, user=user, skip=skip, limit=limit,
    )
    return AuditPageListResponse(
        items=[AuditPageOut.model_validate(p) for p in items],
        total=total, skip=skip, limit=limit,
    )


@router.get("/audits/{audit_id}/findings", response_model=AuditFindingListResponse)
def list_audit_findings(
    audit_id: uuid.UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AuditFindingListResponse:
    items, total = audit_service.list_findings(
        db, audit_id=audit_id, user=user, skip=skip, limit=limit,
    )
    return AuditFindingListResponse(
        items=[AuditFindingOut.model_validate(f) for f in items],
        total=total, skip=skip, limit=limit,
    )


@router.get("/audits/{audit_id}/evidence", response_model=EvidenceListResponse)
def list_audit_evidence(
    audit_id: uuid.UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> EvidenceListResponse:
    items, total = audit_service.list_evidence(
        db, audit_id=audit_id, user=user, skip=skip, limit=limit,
    )
    return EvidenceListResponse(
        items=[EvidenceOut.model_validate(e) for e in items],
        total=total, skip=skip, limit=limit,
    )


@router.get("/audits/{audit_id}/evidence/{evidence_id}/file")
def get_evidence_file(
    audit_id: uuid.UUID,
    evidence_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    evidence, data, media_type = audit_service.get_evidence_file(
        db, audit_id=audit_id, evidence_id=evidence_id, user=user,
    )
    filename = evidence.stored_path.rsplit("/", 1)[-1]
    return Response(
        content=data, media_type=media_type,
        headers={"Content-Disposition": f'inline; filename="{filename}"'},
    )


@router.post("/audits/{audit_id}/cancel", response_model=AuditJobOut)
def cancel_audit(
    audit_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> AuditJobOut:
    job = audit_service.cancel_audit(db, audit_id=audit_id, user=user)
    return _to_job_out(job)
