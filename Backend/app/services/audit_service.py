"""Audit service — job creation, listing, cancel, report (Phase 5,
Workflow 3).

Business rules (the API layer only checks permissions; everything
here is enforced in the service):
- an audit may be created for **any registered, non-archived**
  website — the website's own site or a competitor's, no
  distinction. Ownership verification is NOT a prerequisite:
  it is an optional ownership proof (a badge) only. Changed
  2026-12-05 by Alan's explicit decision, superseding the old
  verified-only rule (master prompt §9 / Workflow 2 acceptance
  criteria). An archived website is a 409 — archived sites are
  never scanned;
- the optional ``start_url`` must be on the website's own domain;
- a job is created in status ``queued`` and is then dispatched by
  ``audit_dispatch`` (RQ when Redis is up, inline otherwise);
- a job may only be cancelled while it is ``queued`` or ``running``;
- every query is organization-scoped: a job is only ever read when
  its ``organization_id`` matches the caller's organization.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import (
    AuditEvidence,
    AuditJob,
    AuditJobStatus,
    AuditPage,
)
from app.models.website import Website, WebsiteStatus
from app.schemas.audits import (
    AuditEvidenceResponse,
    AuditJobResponse,
    AuditPageResponse,
    AuditReportResponse,
)
from app.services import activity_log_service, billing_service
from app.services.website_service import normalize_url

CANCELLABLE_STATUSES = {AuditJobStatus.QUEUED, AuditJobStatus.RUNNING}


def audit_job_response(job: AuditJob) -> dict:
    return {
        "id": str(job.id),
        "organization_id": str(job.organization_id),
        "website_id": str(job.website_id),
        "created_by_id": str(job.created_by_id) if job.created_by_id else None,
        "start_url": job.start_url,
        "config": job.config or {},
        "status": job.status.value,
        "progress": job.progress,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "failure_reason": job.failure_reason,
        "pages_collected": job.pages_collected,
        "pages_failed": job.pages_failed,
        "execution_mode": job.execution_mode,
    }


def audit_page_response(page: AuditPage) -> dict:
    return {
        "id": str(page.id),
        "url": page.url,
        "title": page.title,
        "status_code": page.status_code,
        "load_time_ms": page.load_time_ms,
        "depth": page.depth,
        "order_index": page.order_index,
        "status": page.status.value,
        "error": page.error,
        "collected_at": page.collected_at.isoformat() if page.collected_at else None,
    }


def audit_evidence_response(evidence: AuditEvidence) -> dict:
    return {
        "id": str(evidence.id),
        "audit_page_id": str(evidence.audit_page_id) if evidence.audit_page_id else None,
        "kind": evidence.kind.value,
        "stored_filename": evidence.stored_filename,
        "content_type": evidence.content_type,
        "size_bytes": evidence.size_bytes,
    }


async def create_audit(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website: Website,
    created_by_id: uuid.UUID,
    start_url: str | None,
    max_pages: int,
    max_depth: int,
    capture_screenshots: bool,
) -> AuditJob:
    # 2026-12-05 (Alan's decision): verification is optional, never
    # a blocker — any registered website may be audited, own site or
    # competitor's. Only an archived website is refused.
    if website.status == WebsiteStatus.ARCHIVED:
        raise HTTPException(
            status_code=409,
            detail="Website is archived and cannot be audited",
        )
    # Request validation first: an invalid start_url must be a 422
    # even when the org is also at its audit quota (a 403 would hide
    # the real error). The quota check runs after validation, before
    # the job row is created.
    if start_url is not None:
        try:
            normalized, domain = normalize_url(start_url)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if domain != website.domain:
            raise HTTPException(
                status_code=422,
                detail=f"start_url must be on the website's own domain ({website.domain})",
            )
    else:
        normalized = website.url
    # Phase B: the current plan's monthly audit quota (Free: 1/month).
    await billing_service.check_audit_limit(db, organization_id)
    job = AuditJob(
        organization_id=organization_id,
        website_id=website.id,
        created_by_id=created_by_id,
        start_url=normalized,
        config={
            "max_pages": max_pages,
            "max_depth": max_depth,
            "capture_screenshots": capture_screenshots,
        },
        status=AuditJobStatus.QUEUED,
        progress=0,
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    # Phase 11: the audit creation is a key action in the activity log.
    activity_log_service.record(
        db,
        organization_id,
        created_by_id,
        activity_log_service.ACTION_AUDIT_CREATED,
        "audit_job",
        job.id,
        {"website_id": str(website.id), "start_url": normalized},
    )
    await db.commit()
    return job


async def get_audit(
    db: AsyncSession,
    organization_id: uuid.UUID,
    audit_id: uuid.UUID,
    website_id: uuid.UUID | None = None,
) -> AuditJob:
    job = await db.get(AuditJob, audit_id)
    if (
        job is None
        or job.organization_id != organization_id
        or (website_id is not None and job.website_id != website_id)
    ):
        raise HTTPException(status_code=404, detail="Audit job not found")
    return job


async def get_audit_evidence(
    db: AsyncSession,
    audit_id: uuid.UUID,
    evidence_id: uuid.UUID,
) -> AuditEvidence:
    """One evidence row, only when it belongs to this audit job.

    The caller has already scoped the job to the org/website via
    ``get_audit``; an evidence id from another job (or another org)
    is a 404, never a leak of the row's existence."""
    row = await db.execute(
        select(AuditEvidence).where(
            AuditEvidence.id == evidence_id,
            AuditEvidence.audit_job_id == audit_id,
        )
    )
    evidence = row.scalar_one_or_none()
    if evidence is None:
        raise HTTPException(status_code=404, detail="Audit evidence not found")
    return evidence


async def list_audits(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    page: int,
    page_size: int,
    status: AuditJobStatus | None = None,
) -> tuple[list[AuditJob], int]:
    stmt = select(AuditJob).where(
        AuditJob.organization_id == organization_id,
        AuditJob.website_id == website_id,
    )
    if status is not None:
        stmt = stmt.where(AuditJob.status == status)
    count = await db.execute(select(func.count()).select_from(stmt.subquery()))
    total = int(count.scalar_one())
    rows = await db.execute(
        stmt.order_by(AuditJob.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return list(rows.scalars().all()), total


async def cancel_audit(db: AsyncSession, job: AuditJob) -> AuditJob:
    if job.status not in CANCELLABLE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=f"Audit job in status {job.status.value} cannot be cancelled",
        )
    job.status = AuditJobStatus.CANCELLED
    job.failure_reason = "Audit cancelled by the user"
    # A queued job never started; a running job sees the flag at the
    # next page boundary (see audit_runner). Either way the report
    # shows a finish time.
    if job.finished_at is None:
        job.finished_at = datetime.now(UTC)
    job.progress = 100
    await db.commit()
    await db.refresh(job)
    return job


async def get_audit_report(
    db: AsyncSession,
    organization_id: uuid.UUID,
    audit_id: uuid.UUID,
    website_id: uuid.UUID | None = None,
) -> AuditReportResponse:
    job = await get_audit(db, organization_id, audit_id, website_id)
    pages_rows = await db.execute(
        select(AuditPage)
        .where(AuditPage.audit_job_id == job.id)
        .order_by(AuditPage.order_index.asc())
    )
    pages = list(pages_rows.scalars().all())
    evidence_rows = await db.execute(
        select(AuditEvidence).where(AuditEvidence.audit_job_id == job.id)
    )
    evidences = list(evidence_rows.scalars().all())
    duration_ms = None
    if job.started_at is not None and job.finished_at is not None:
        duration_ms = int((job.finished_at - job.started_at).total_seconds() * 1000)
    from app.services import detection_service

    findings_counts = await detection_service.finding_counts_by_category(
        db, organization_id, audit_id
    )
    runs_row = await db.execute(
        select(func.count())
        .select_from(detection_service.DetectionRun)
        .where(detection_service.DetectionRun.audit_job_id == job.id)
    )
    return AuditReportResponse(
        job=AuditJobResponse(**audit_job_response(job)),
        summary={
            "pages_collected": job.pages_collected,
            "pages_failed": job.pages_failed,
            "pages_attempted": job.pages_collected + job.pages_failed,
            "evidence_files": len(evidences),
            "evidence_bytes": sum(e.size_bytes for e in evidences),
            "duration_ms": duration_ms,
            # Phase 6: real counts from the findings table. Zero
            # means no findings were recorded for this audit (either
            # no detection run yet, or no rule matched) — never an
            # invented number, and never a claim that the site has
            # no dark patterns.
            "findings": findings_counts,
            "detection_runs": int(runs_row.scalar_one()),
        },
        pages=[AuditPageResponse(**audit_page_response(p)) for p in pages],
        evidences=[AuditEvidenceResponse(**audit_evidence_response(e)) for e in evidences],
    )


async def count_audits_for_org(db: AsyncSession, organization_id: uuid.UUID) -> int:
    row = await db.execute(
        select(func.count())
        .select_from(AuditJob)
        .where(AuditJob.organization_id == organization_id)
    )
    return int(row.scalar_one())
