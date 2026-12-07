"""Audit runner (Phase 5, Workflow 3).

``run_audit_job`` executes one AuditJob: it breadth-first crawls the
registered website starting from the job's ``start_url``, collects each
page with the collector (real Playwright by default), stores an HTML
snapshot per page under ``STORAGE_PATH/audits/<job_id>/`` and records
one AuditPage (+ AuditEvidence) row per URL.

Boundaries, all enforced here and not in the API layer:
- only pages on the website's own domain, http/https only;
- robots.txt Disallow rules for our crawler are honoured;
- at most ``max_pages`` pages and ``max_depth`` hops;
- total evidence is capped (``audit_max_evidence_mb``);
- the job is re-read before each page, so a cancel request stops
  the crawl between pages;
- a page failure never aborts the crawl — it is recorded as a failed
  AuditPage and the crawl continues. The job only fails outright
  when *no* page could be collected (or the browser is missing).

The runner takes an ``AsyncSession`` and a collector. The API's
inline fallback and the RQ worker each pass a fresh session from
their own factory (see ``app.worker``) — the inline crawl runs as
a background task in the API process, so it cannot reuse the
request session, which is closed when the response returns.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import deque
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models.audit import (
    AuditEvidence,
    AuditJob,
    AuditJobStatus,
    AuditPage,
    AuditPageStatus,
    EvidenceKind,
)
from app.models.website import Website
from app.services import audit_collector as collector_module
from app.services.audit_collector import (
    WINDOWS_LOOP_FAILURE_HINT,
    PlaywrightNotAvailableError,
    fetch_robots_txt,
    is_allowed_by_robots,
    is_in_scope,
    normalize_page_url,
)


def _evidence_dir(settings: Settings, job_id: uuid.UUID) -> Path:
    return Path(settings.storage_path) / "audits" / str(job_id)


def _truncate(message: str, limit: int = 500) -> str:
    return message if len(message) <= limit else message[: limit - 3] + "..."


async def _refresh_job(db: AsyncSession, job: AuditJob) -> AuditJob:
    """Re-read the job row so an external cancel is seen. ``refresh``
    is the async-safe way to do this — ``expire_all`` is sync and
    would leave the row expired but unreadable in an async session."""
    await db.refresh(job)
    return job


async def _mark_failed_unexpected(
    db: AsyncSession, job_id: uuid.UUID, reason: str
) -> AuditJob | None:
    """Safety net: record an unexpected runner failure on the job.

    Returns the re-read job, or None when the row cannot be read.
    A job that already reached a terminal status is left untouched —
    a late failure (for example a refresh after the final commit)
    must not rewrite a good outcome as FAILED. The commit itself is
    best-effort: when the database is the thing that broke there is
    nothing left to persist, and the caller still returns the job
    instead of raising into the API.
    """
    logger = logging.getLogger(__name__)
    try:
        await db.rollback()
    except Exception:
        pass
    try:
        job = await db.get(AuditJob, job_id)
    except Exception:
        logger.exception("Could not re-read audit job %s after an unexpected failure", job_id)
        return None
    if job is None:
        return None
    if job.status in {
        AuditJobStatus.COMPLETED,
        AuditJobStatus.PARTIALLY_COMPLETED,
        AuditJobStatus.FAILED,
        AuditJobStatus.CANCELLED,
    }:
        return job
    job.status = AuditJobStatus.FAILED
    job.failure_reason = _truncate(reason)
    job.progress = 100
    if job.finished_at is None:
        job.finished_at = datetime.now(UTC)
    try:
        await db.commit()
    except Exception:
        logger.exception("Could not persist FAILED status for audit job %s", job_id)
        try:
            await db.rollback()
        except Exception:
            pass
        return job
    try:
        await db.refresh(job)
    except Exception:
        pass
    return job


async def run_audit_job(
    db: AsyncSession,
    job_id: uuid.UUID,
    *,
    settings: Settings,
    collector=None,
) -> AuditJob:
    """Run one audit job to completion. Never raises for a failed
    crawl — the failure is recorded on the job. Raises only for a
    missing job row (a programming error in the caller).

    Safety net (2026-12-05): everything after the job is marked
    RUNNING runs inside a guard, so an unexpected exception — a
    driver-start failure, a page-store failure, a refresh/commit
    failure — marks the job FAILED with the truncated exception as
    ``failure_reason`` instead of leaving it stuck RUNNING. (Before
    the background inline dispatch, that raise also 500ed
    POST /audits; now it fails the background job instead.)"""
    job = await db.get(AuditJob, job_id)
    if job is None:
        raise ValueError(f"Audit job {job_id} not found")
    if job.status == AuditJobStatus.CANCELLED:
        # Cancelled while queued, before the worker picked it up:
        # do not scan anything.
        if job.finished_at is None:
            job.finished_at = datetime.now(UTC)
        job.progress = 100
        await db.commit()
        return job
    website = await db.get(Website, job.website_id)
    if website is None:
        job.status = AuditJobStatus.FAILED
        job.failure_reason = "Website no longer exists"
        job.finished_at = datetime.now(UTC)
        await db.commit()
        return job

    # 2026-12-05 (Alan's decision): ownership verification is no
    # longer a precondition for auditing — any registered,
    # non-archived website may be crawled, own site or competitor's.
    # The old "no longer verified" re-check was removed here.

    config = job.config or {}
    max_pages = int(config.get("max_pages", settings.audit_max_pages))
    max_depth = int(config.get("max_depth", settings.audit_max_depth))
    capture_screenshots = bool(config.get("capture_screenshots", False))
    max_evidence_bytes = settings.audit_max_evidence_mb * 1024 * 1024

    job.status = AuditJobStatus.RUNNING
    job.started_at = datetime.now(UTC)
    job.progress = 0
    await db.commit()

    try:
        own_collector = collector is None
        if own_collector:
            collector = collector_module.build_collector(settings)

        collected = 0
        failed = 0
        evidence_bytes = 0
        order_index = 0
        failure_reason: str | None = None
        cancelled = False

        start_url = normalize_page_url(job.start_url) or job.start_url
        domain = website.domain
        disallowed = await fetch_robots_txt(website.url)
        queue: deque[tuple[str, int]] = deque([(start_url, 0)])
        visited: set[str] = {start_url}

        async def store_page(result, depth: int, index: int) -> None:
            """Persist one collected page and its HTML snapshot."""
            nonlocal evidence_bytes
            page = AuditPage(
                audit_job_id=job.id,
                url=result.url,
                title=result.title,
                status_code=result.status_code,
                load_time_ms=result.load_time_ms,
                depth=depth,
                order_index=index,
                status=AuditPageStatus.COLLECTED,
                collected_at=datetime.now(UTC),
            )
            db.add(page)
            await db.flush()
            if result.html is not None and evidence_bytes < max_evidence_bytes:
                html_bytes = result.html.encode("utf-8")
                if evidence_bytes + len(html_bytes) <= max_evidence_bytes:
                    evidence_dir = _evidence_dir(settings, job.id)
                    evidence_dir.mkdir(parents=True, exist_ok=True)
                    filename = f"page-{index:03d}.html"
                    (evidence_dir / filename).write_bytes(html_bytes)
                    db.add(
                        AuditEvidence(
                            audit_job_id=job.id,
                            audit_page_id=page.id,
                            kind=EvidenceKind.HTML_SNAPSHOT,
                            stored_filename=f"audits/{job.id}/{filename}",
                            content_type="text/html",
                            size_bytes=len(html_bytes),
                        )
                    )
                    evidence_bytes += len(html_bytes)
            if result.screenshot is not None and evidence_bytes < max_evidence_bytes:
                if evidence_bytes + len(result.screenshot) <= max_evidence_bytes:
                    evidence_dir = _evidence_dir(settings, job.id)
                    evidence_dir.mkdir(parents=True, exist_ok=True)
                    filename = f"page-{index:03d}.png"
                    (evidence_dir / filename).write_bytes(result.screenshot)
                    db.add(
                        AuditEvidence(
                            audit_job_id=job.id,
                            audit_page_id=page.id,
                            kind=EvidenceKind.SCREENSHOT,
                            stored_filename=f"audits/{job.id}/{filename}",
                            content_type="image/png",
                            size_bytes=len(result.screenshot),
                        )
                    )
                    evidence_bytes += len(result.screenshot)

        try:
            entered = False
            if own_collector:
                try:
                    await collector.__aenter__()
                    entered = True
                except PlaywrightNotAvailableError as exc:
                    # The browser is missing: nothing can be collected.
                    # This is a job failure, not an exception for the caller.
                    failure_reason = str(exc)
            while failure_reason is None and queue and collected + failed < max_pages:
                current = await _refresh_job(db, job)
                job = current
                if job.status == AuditJobStatus.CANCELLED:
                    cancelled = True
                    break
                url, depth = queue.popleft()
                if not is_in_scope(url, domain) or not is_allowed_by_robots(url, disallowed):
                    continue
                try:
                    result = await collector.fetch(url, capture_screenshot=capture_screenshots)
                except PlaywrightNotAvailableError as exc:
                    failure_reason = str(exc)
                    break
                except Exception as exc:  # noqa: BLE001 — one bad page must not kill the crawl
                    failed += 1
                    db.add(
                        AuditPage(
                            audit_job_id=job.id,
                            url=url,
                            title=None,
                            status_code=None,
                            load_time_ms=None,
                            depth=depth,
                            order_index=order_index,
                            status=AuditPageStatus.FAILED,
                            error=_truncate(str(exc)),
                            collected_at=datetime.now(UTC),
                        )
                    )
                    order_index += 1
                    job.pages_failed = failed
                    job.progress = int(100 * (collected + failed) / max_pages)
                    await db.commit()
                    continue
                if result.status_code is not None and result.status_code >= 400:
                    failed += 1
                    db.add(
                        AuditPage(
                            audit_job_id=job.id,
                            url=result.url,
                            title=result.title,
                            status_code=result.status_code,
                            load_time_ms=result.load_time_ms,
                            depth=depth,
                            order_index=order_index,
                            status=AuditPageStatus.FAILED,
                            error=f"HTTP {result.status_code}",
                            collected_at=datetime.now(UTC),
                        )
                    )
                    order_index += 1
                    job.pages_failed = failed
                    job.progress = int(100 * (collected + failed) / max_pages)
                    await db.commit()
                    continue
                await store_page(result, depth, order_index)
                order_index += 1
                collected += 1
                job.pages_collected = collected
                job.progress = int(100 * (collected + failed) / max_pages)
                await db.commit()
                if depth < max_depth:
                    for link in result.links:
                        normalized = normalize_page_url(link)
                        if (
                            normalized is not None
                            and normalized not in visited
                            and is_in_scope(normalized, domain)
                            and is_allowed_by_robots(normalized, disallowed)
                        ):
                            visited.add(normalized)
                            queue.append((normalized, depth + 1))
                if settings.audit_request_delay_seconds > 0:
                    await asyncio.sleep(settings.audit_request_delay_seconds)
        finally:
            if own_collector and entered:
                try:
                    await collector.__aexit__(None, None, None)
                except Exception:
                    pass

        job = await _refresh_job(db, job)
        if cancelled:
            job.status = AuditJobStatus.CANCELLED
            job.failure_reason = "Audit cancelled by the user"
        elif failure_reason is not None:
            # The browser itself is unavailable: nothing could be collected.
            job.status = AuditJobStatus.FAILED
            job.failure_reason = failure_reason
        elif collected == 0:
            job.status = AuditJobStatus.FAILED
            job.failure_reason = "No page could be collected"
        elif failed > 0:
            job.status = AuditJobStatus.PARTIALLY_COMPLETED
            job.failure_reason = f"{failed} page(s) failed to collect"
        else:
            job.status = AuditJobStatus.COMPLETED
            job.failure_reason = None
        job.pages_collected = collected
        job.pages_failed = failed
        job.progress = 100
        job.finished_at = datetime.now(UTC)
        await db.commit()
        await db.refresh(job)
        if job.status in {AuditJobStatus.COMPLETED, AuditJobStatus.PARTIALLY_COMPLETED}:
            # Phase 6: detection runs automatically when an audit
            # finishes, over the HTML snapshots just stored. Best
            # effort — a detection failure must never rewrite the
            # audit's own outcome, so it is logged and swallowed here;
            # the manual POST .../detect endpoint can re-run it.
            try:
                from app.services import detection_service

                await detection_service.run_detection(db, job, settings=settings)
            except Exception:
                import logging

                logging.getLogger(__name__).exception(
                    "Automatic detection failed for audit %s", job.id
                )
            # Email: notify org owners when they opted in
            # (``notify_audit_completed``). Best effort, like detection
            # above — a mail failure never rewrites the audit outcome.
            try:
                from app.services import email_service

                await email_service.notify_audit_completed(db, settings, job)
            except Exception:
                import logging

                logging.getLogger(__name__).exception(
                    "Audit-completed notification failed for audit %s", job.id
                )
        return job
    except Exception as exc:  # noqa: BLE001 — safety net: a stuck RUNNING job / 500 is worse than a failed job
        # Safety net (2026-12-05): any unexpected failure after
        # the RUNNING commit fails the job with a reason instead
        # of leaving it stuck RUNNING and 500ing the request.
        # A bare exception (e.g. the Windows Selector-loop
        # NotImplementedError) has an empty str() — keep the class
        # name so the reason still says what happened. A
        # NotImplementedError also names the loop problem (with
        # the --loop fix), so the reason is actionable wherever
        # it surfaces, not just when the collector raises it.
        detail = str(exc) or type(exc).__name__
        if isinstance(exc, NotImplementedError):
            reason = f"Unexpected audit failure: {detail} — {WINDOWS_LOOP_FAILURE_HINT}"
        else:
            reason = f"Unexpected audit failure: {detail}"
        try:
            failed = await _mark_failed_unexpected(db, job.id, reason)
        except Exception:
            failed = None
        return failed if failed is not None else job
