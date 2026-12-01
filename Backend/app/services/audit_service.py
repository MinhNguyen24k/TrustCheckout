"""Audit service (Phase 5): start/list/get/cancel audits, read
pages, findings and evidence.

Rules:
- Tenant isolation first: a non-member gets 404 for a website/job
  in another org; a member without the write permission gets 403.
- Write permission is ``audits:manage`` (Owner/Admin/Analyst);
  Viewer is read-only (``audits:read``).
- An audit may start ONLY on a ``verified`` website, else 409.
  The start URL must be same-origin as the website's domain —
  audits never scan arbitrary URLs, only the verified website.
- Caps: max_pages default 20, max 100; max_depth default 2, max 3;
  per-page timeout default 30 s. Exceeding a cap is a 400.
- Audit runs are immutable once terminal (completed /
  partially_succeeded / failed / cancelled): there is no update
  endpoint, and cancel only works from queued/running (else 409).
- Starting only enqueues: the worker (app/workers/audit_worker)
  does the crawling. Enqueue failure (Redis unreachable) is NOT
  an error — the router runs the same worker function in-process
  via FastAPI BackgroundTasks (see docs/decisions/phase5-*).
"""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.core.exceptions import conflict, not_found, validation_error
from app.core.storage import get_storage_adapter
from app.models.audit import AuditJob
from app.models.user import User
from app.models.website import WebsiteStatus
from app.repositories.audit import (
    AuditFindingRepository,
    AuditJobRepository,
    AuditPageRepository,
    EvidenceRepository,
)
from app.repositories.organization import log_activity
from app.security.permissions import Role, require_permission
from app.security.ssrf import SSRFError, extract_domain, normalize_url, validate_website_url
from app.services.organization_service import get_membership_or_404
from app.services.website_service import _get_website_for_user

logger = logging.getLogger(__name__)

DEFAULT_MAX_PAGES = 20
MAX_MAX_PAGES = 100
DEFAULT_MAX_DEPTH = 2
MAX_MAX_DEPTH = 3
DEFAULT_PER_PAGE_TIMEOUT_SECONDS = 30
MAX_PER_PAGE_TIMEOUT_SECONDS = 120


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _get_job_for_user(
    db: Session, job_id: uuid.UUID, user: User
) -> tuple[AuditJob, object]:
    """Load a job + the caller's membership of its org (404 for
    non-members, exactly like the Phase 2 website lookups)."""
    job = AuditJobRepository(db).get_by_id(job_id)
    if job is None:
        raise not_found("Audit not found")
    member = get_membership_or_404(db, job.organization_id, user.id)
    return job, member


def _job_counts(db: Session, job: AuditJob) -> dict[str, int]:
    return {
        "pages_total": AuditPageRepository(db).count_for_audit(job.id),
        "findings_count": AuditFindingRepository(db).count_for_audit(job.id),
        "evidence_count": EvidenceRepository(db).count_for_audit(job.id),
    }


def start_audit(
    db: Session, *, website_id: uuid.UUID, user: User,
    start_url: str | None = None, max_pages: int = DEFAULT_MAX_PAGES,
    max_depth: int = DEFAULT_MAX_DEPTH,
    allowed_page_types: list[str] | None = None,
    per_page_timeout_seconds: int = DEFAULT_PER_PAGE_TIMEOUT_SECONDS,
) -> tuple[AuditJob, bool]:
    """Validate the request, create the queued AuditJob and enqueue
    it. Returns (job, needs_sync_fallback): when True the router
    must run the worker in-process via BackgroundTasks."""
    website, member = _get_website_for_user(db, website_id, user)
    require_permission(Role(member.role), "audits:manage")
    if website.status != WebsiteStatus.VERIFIED.value:
        raise conflict(
            "Website must be verified before an audit can start "
            f"(current status: '{website.status}')"
        )
    if not isinstance(max_pages, int) or isinstance(max_pages, bool) \
            or max_pages < 1 or max_pages > MAX_MAX_PAGES:
        raise validation_error(
            f"max_pages must be between 1 and {MAX_MAX_PAGES} (got {max_pages!r})"
        )
    if not isinstance(max_depth, int) or isinstance(max_depth, bool) \
            or max_depth < 0 or max_depth > MAX_MAX_DEPTH:
        raise validation_error(
            f"max_depth must be between 0 and {MAX_MAX_DEPTH} (got {max_depth!r})"
        )
    if not isinstance(per_page_timeout_seconds, int) \
            or isinstance(per_page_timeout_seconds, bool) \
            or per_page_timeout_seconds < 1 \
            or per_page_timeout_seconds > MAX_PER_PAGE_TIMEOUT_SECONDS:
        raise validation_error(
            "per_page_timeout_seconds must be between 1 and "
            f"{MAX_PER_PAGE_TIMEOUT_SECONDS} (got {per_page_timeout_seconds!r})"
        )
    page_types: list[str] = []
    if allowed_page_types is not None:
        if not isinstance(allowed_page_types, list) or not all(
            isinstance(t, str) and t.strip() for t in allowed_page_types
        ):
            raise validation_error(
                "allowed_page_types must be a list of non-empty strings"
            )
        seen: set[str] = set()
        for item in allowed_page_types:
            lowered = item.strip().lower()
            if lowered not in seen:
                seen.add(lowered)
                page_types.append(lowered)
    raw_start = (start_url or website.url).strip()
    try:
        start = normalize_url(validate_website_url(raw_start))
    except SSRFError as exc:
        raise validation_error(f"Invalid start URL: {exc}") from exc
    if extract_domain(start) != website.domain:
        raise validation_error(
            "Start URL must be on the verified website's domain "
            f"'{website.domain}' (got '{extract_domain(start)}')"
        )
    config = {
        "start_url": start,
        "max_pages": max_pages,
        "max_depth": max_depth,
        "allowed_page_types": page_types,
        "per_page_timeout_seconds": per_page_timeout_seconds,
    }
    job = AuditJobRepository(db).create(
        website_id=website.id, organization_id=website.organization_id,
        config=config, created_by=user.id,
    )
    log_activity(
        db, organization_id=website.organization_id, user_id=user.id,
        action="audit.started", entity_type="audit_job", entity_id=job.id,
    )
    db.commit()
    db.refresh(job)
    from app.workers.audit_worker import enqueue_audit_job

    enqueued = enqueue_audit_job(str(job.id))
    if not enqueued:
        logger.warning(
            "Audit job %s could not be enqueued on RQ; "
            "caller will run it synchronously instead", job.id,
        )
    return job, not enqueued


def list_audits_for_website(
    db: Session, *, website_id: uuid.UUID, user: User, skip: int = 0, limit: int = 20,
) -> tuple[list[AuditJob], int]:
    website, member = _get_website_for_user(db, website_id, user)
    require_permission(Role(member.role), "audits:read")
    return AuditJobRepository(db).list_for_website(website.id, skip=skip, limit=limit)


def get_audit(
    db: Session, *, audit_id: uuid.UUID, user: User,
) -> tuple[AuditJob, dict[str, int]]:
    job, member = _get_job_for_user(db, audit_id, user)
    require_permission(Role(member.role), "audits:read")
    return job, _job_counts(db, job)


def list_pages(
    db: Session, *, audit_id: uuid.UUID, user: User, skip: int = 0, limit: int = 20,
):
    job, member = _get_job_for_user(db, audit_id, user)
    require_permission(Role(member.role), "audits:read")
    return AuditPageRepository(db).list_for_audit(job.id, skip=skip, limit=limit)


def list_findings(
    db: Session, *, audit_id: uuid.UUID, user: User, skip: int = 0, limit: int = 20,
):
    job, member = _get_job_for_user(db, audit_id, user)
    require_permission(Role(member.role), "audits:read")
    return AuditFindingRepository(db).list_for_audit(job.id, skip=skip, limit=limit)


def list_evidence(
    db: Session, *, audit_id: uuid.UUID, user: User, skip: int = 0, limit: int = 20,
):
    job, member = _get_job_for_user(db, audit_id, user)
    require_permission(Role(member.role), "audits:read")
    return EvidenceRepository(db).list_for_audit(job.id, skip=skip, limit=limit)


def get_evidence_file(
    db: Session, *, audit_id: uuid.UUID, evidence_id: uuid.UUID, user: User,
) -> tuple[object, bytes, str]:
    """Return (evidence, file bytes, media type). The file is served
    only to members of the audit's organisation; a missing stored
    file is a 404, not a 500."""
    job, member = _get_job_for_user(db, audit_id, user)
    require_permission(Role(member.role), "audits:read")
    evidence = EvidenceRepository(db).get_by_id(evidence_id)
    if evidence is None or evidence.audit_id != job.id:
        raise not_found("Evidence not found")
    media_type = {
        "screenshot": "image/png",
        "html_snapshot": "text/html",
        "text_excerpt": "text/plain",
    }.get(evidence.kind, "application/octet-stream")
    try:
        data = get_storage_adapter().read_bytes(evidence.stored_path)
    except (FileNotFoundError, OSError, ValueError) as exc:
        raise not_found("Evidence file is missing from storage") from exc
    return evidence, data, media_type


def cancel_audit(db: Session, *, audit_id: uuid.UUID, user: User) -> AuditJob:
    """Cancel a queued/running audit. Terminal jobs (completed /
    partially_succeeded / failed / already cancelled) → 409: audit
    runs are immutable once finished."""
    job, member = _get_job_for_user(db, audit_id, user)
    require_permission(Role(member.role), "audits:manage")
    if job.status not in ("queued", "running"):
        raise conflict(
            f"Cannot cancel an audit in status '{job.status}' "
            "(only 'queued' or 'running' audits can be cancelled)"
        )
    AuditJobRepository(db).update(
        job, status="cancelled", finished_at=_utcnow(),
    )
    log_activity(
        db, organization_id=job.organization_id, user_id=user.id,
        action="audit.cancelled", entity_type="audit_job", entity_id=job.id,
    )
    db.commit()
    db.refresh(job)
    return job
