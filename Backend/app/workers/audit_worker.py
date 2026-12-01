"""RQ audit worker (Phase 5).

Entry points (both run the same function):
- ``python -m app.workers.audit_worker`` — starts an RQ worker
  listening on the ``audits`` queue (used by the ``audit-worker``
  service in Infra/docker-compose.yml).
- The ``rq worker audits`` CLI — the function is importable as
  ``app.workers.audit_worker.process_audit_job``.
- Tests / the synchronous fallback call ``process_audit_job``
  directly (with an explicit session in tests).

Collector design: the production collector is ``collect_page``
(Playwright, headless Chromium — imported LAZILY inside the
function, so importing this module / running ``pytest`` never
requires Playwright to be installed). ``process_audit_job`` takes
an injectable ``collector`` parameter (``url -> CollectedPage``)
and a ``robots_fetcher`` parameter, so tests run with a fake
collector and no browser or network at all. A module-level
``COLLECTOR`` / ``ROBOTS_FETCHER`` override exists for the same
reason: the API's synchronous fallback calls
``process_audit_job(job_id)`` with no arguments, and tests can
point the module-level override at a fake collector.

Safety rules (Workflow 3): same-origin crawl only (BFS from the
start URL, dedupe by normalised URL, caps from the job config);
EVERY URL is validated with ``validate_url_for_fetch`` before the
production collector fetches it, and the final (post-redirect)
URL must still be on the website's domain; robots.txt is fetched
first (SSRF-guarded) and its Disallow rules are honoured; forms
are never submitted, orders never placed, auth never bypassed.
Only objective checks run here (missing_title,
missing_meta_description, http_error, broken_link) — no scores,
no severity numbers, no dark-pattern detection.
"""

import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import SessionLocal
from app.core.storage import get_storage_adapter
from app.models.audit import AuditJobStatus, AuditPage
from app.repositories.audit import (
    AuditFindingRepository,
    AuditJobRepository,
    AuditPageRepository,
    EvidenceRepository,
)
from app.repositories.organization import log_activity
from app.repositories.website import WebsiteRepository
from app.security.ssrf import (
    FetchError,
    SSRFError,
    extract_domain,
    normalize_url,
    validate_url_for_fetch,
)

logger = logging.getLogger(__name__)

QUEUE_NAME = "audits"

# Overridable session factory: production code uses SessionLocal;
# tests rebind this to their in-memory TestingSessionLocal so the
# worker sees the same database as the API under test.
SESSION_FACTORY = SessionLocal

# Module-level overrides for the collector / robots fetcher, used
# when process_audit_job is called without explicit arguments
# (the RQ worker and the API sync fallback). Tests point these at
# fakes; production leaves them None (real Playwright + httpx).
COLLECTOR = None
ROBOTS_FETCHER = None

MAX_HTML_SNAPSHOT_BYTES = 2_000_000

# File-extension -> page-type mapping used by the
# ``allowed_page_types`` config filter. Extensionless paths and
# .html/.htm count as "html".
_EXTENSION_TO_PAGE_TYPE = {
    "": "html",
    "html": "html",
    "htm": "html",
    "php": "html",
    "pdf": "pdf",
    "jpg": "image",
    "jpeg": "image",
    "png": "image",
    "gif": "image",
    "webp": "image",
    "svg": "image",
}


@dataclass
class CollectedPage:
    """One page as returned by a collector (production or fake).

    ``error`` is set when the page could not be collected at all
    (navigation raised); ``status_code`` >= 400 is a collected page
    that answered with an error status. ``links`` are absolute URLs
    found on the page (the worker filters them to same-origin).
    """

    url: str
    final_url: str | None = None
    title: str | None = None
    status_code: int | None = None
    load_ms: int | None = None
    has_meta_description: bool = False
    forms_count: int = 0
    buttons_count: int = 0
    console_errors: list[str] = field(default_factory=list)
    failed_requests: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    html: bytes | None = None
    screenshot: bytes | None = None
    error: str | None = None


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _page_type_of(url: str) -> str:
    path = urlparse(url).path
    suffix = path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""
    return _EXTENSION_TO_PAGE_TYPE.get(suffix, suffix or "html")


def _is_disallowed(path: str, disallowed: set[str]) -> bool:
    return any(path == prefix or path.startswith(prefix) for prefix in disallowed)


def parse_robots_txt(body: str) -> set[str]:
    """Disallow path prefixes for the ``User-agent: *`` group
    (plus a TrustCheckout group, if present). Empty Disallow means
    "allow everything" and is ignored."""
    disallowed: set[str] = set()
    applies = False
    seen_group = False
    for raw_line in body.splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip()
        if key == "user-agent":
            seen_group = True
            applies = value in ("*", "trustcheckout")
        elif key == "disallow" and applies and value:
            disallowed.add(value)
    if not seen_group:
        return set()
    return disallowed


def fetch_robots_disallow(origin: str) -> tuple[set[str], bool]:
    """Fetch ``<origin>/robots.txt`` (SSRF-guarded) and return
    (disallowed path prefixes, robots_respected). ``robots_respected``
    is True when the file was fetched (including a 404, which means
    "no restrictions") and its rules will be honoured; False when
    the fetch itself failed, in which case the crawl still proceeds
    but the flag records that robots.txt could not be consulted."""
    robots_url = origin.rstrip("/") + "/robots.txt"
    try:
        validate_url_for_fetch(robots_url)
        import httpx

        response = httpx.get(
            robots_url,
            timeout=10.0,
            follow_redirects=False,
            headers={"User-Agent": "TrustCheckout/0.5 audit"},
        )
        if response.status_code == 404:
            return set(), True
        if response.status_code != 200:
            logger.warning(
                "robots.txt returned HTTP %s; proceeding without robots rules",
                response.status_code,
            )
            return set(), False
        return parse_robots_txt(response.text), True
    except (SSRFError, FetchError) as exc:
        logger.warning("Could not fetch robots.txt (%s); proceeding", exc)
        return set(), False
    except Exception as exc:  # noqa: BLE001 - any httpx failure
        logger.warning("Could not fetch robots.txt (%s); proceeding", exc)
        return set(), False


def collect_page(
    url: str, *, timeout_seconds: int = 30, domain: str | None = None,
) -> CollectedPage:
    """Production collector: Playwright, headless Chromium.

    Playwright is imported lazily here, so importing this module
    never requires it. Validates the URL (SSRF) before navigating
    and re-checks the final URL after redirects: it must still be
    on the website's domain. Never submits forms or clicks anything
    that could place an order — it only loads the page and reads
    the rendered DOM.
    """
    validate_url_for_fetch(url)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is not installed in this environment; "
            "install it and run `playwright install chromium` "
            "(see docs/phase5-local-dev.md)"
        ) from exc
    started = time.monotonic()
    console_errors: list[str] = []
    failed_requests: list[str] = []
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.on("console", lambda msg: console_errors.append(msg.text)
                    if msg.type == "error" else None)
            page.on("requestfailed", lambda req: failed_requests.append(req.url))
            response = page.goto(
                url, timeout=timeout_seconds * 1000, wait_until="domcontentloaded"
            )
            final_url = page.url
            if domain is not None and extract_domain(final_url) != domain:
                raise FetchError(
                    f"Redirect left the website's domain: {final_url}"
                )
            validate_url_for_fetch(final_url)
            title = page.title() or None
            meta = page.locator('meta[name="description"]').first
            has_meta = False
            try:
                has_meta = meta.count() > 0 and bool(
                    (meta.get_attribute("content") or "").strip()
                )
            except Exception:  # noqa: BLE001 - meta read must not fail the page
                has_meta = False
            try:
                forms_count = page.locator("form").count()
                buttons_count = page.locator("button, input[type='submit']").count()
            except Exception:  # noqa: BLE001 - counts are best-effort
                forms_count, buttons_count = 0, 0
            try:
                links = page.eval_on_selector_all(
                    "a[href]", "els => els.map(e => e.href)"
                )
            except Exception:  # noqa: BLE001 - links are best-effort
                links = []
            html = page.content().encode("utf-8", errors="replace")
            if len(html) > MAX_HTML_SNAPSHOT_BYTES:
                html = html[:MAX_HTML_SNAPSHOT_BYTES]
            screenshot = page.screenshot(type="png")
            load_ms = int((time.monotonic() - started) * 1000)
            return CollectedPage(
                url=url,
                final_url=final_url,
                title=title,
                status_code=response.status if response is not None else None,
                load_ms=load_ms,
                has_meta_description=has_meta,
                forms_count=forms_count,
                buttons_count=buttons_count,
                console_errors=console_errors[:20],
                failed_requests=failed_requests[:20],
                links=[str(link) for link in links],
                html=html,
                screenshot=screenshot,
            )
        finally:
            browser.close()


def enqueue_audit_job(job_id: str) -> bool:
    """Enqueue ``process_audit_job`` on RQ. Returns False (instead
    of raising) when Redis/RQ is unavailable, so the caller can fall
    back to running the job synchronously in-process."""
    try:
        from redis import Redis
        from rq import Queue

        from app.core.config import get_settings

        queue = Queue(QUEUE_NAME, connection=Redis.from_url(get_settings().redis_url))
        queue.enqueue("app.workers.audit_worker.process_audit_job", job_id)
        logger.info("Enqueued audit job %s on queue '%s'", job_id, QUEUE_NAME)
        return True
    except Exception as exc:  # noqa: BLE001 - any Redis/RQ/URL failure means fallback
        logger.warning(
            "Could not enqueue audit job %s on RQ (%s); "
            "caller will run it synchronously instead",
            job_id, exc,
        )
        return False


def process_audit_job(
    audit_id: str, db: Session | None = None,
    collector=None, robots_fetcher=None,
) -> dict:
    """Run one audit job to completion. Returns a small status dict;
    never raises for a deterministic failure (the job is marked
    ``failed`` with ``error_message`` instead — RQ must not retry a
    deterministically bad audit forever).

    ``db`` is injectable for tests; otherwise a fresh session is
    opened from SESSION_FACTORY and closed here. ``collector`` /
    ``robots_fetcher`` are injectable for tests; when omitted the
    module-level ``COLLECTOR`` / ``ROBOTS_FETCHER`` overrides apply,
    falling back to the production Playwright collector / httpx
    robots fetch.
    """
    own_session = db is None
    session = db if db is not None else SESSION_FACTORY()
    try:
        return _run(session, uuid.UUID(audit_id), collector, robots_fetcher)
    finally:
        if own_session:
            session.close()


def _run(
    db: Session, job_uuid: uuid.UUID, collector, robots_fetcher,
) -> dict:
    jobs = AuditJobRepository(db)
    job = jobs.get_by_id(job_uuid)
    if job is None:
        logger.error("Audit job %s not found; nothing to process", job_uuid)
        return {"job_id": str(job_uuid), "status": "not_found"}
    if job.status in (
        AuditJobStatus.COMPLETED.value,
        AuditJobStatus.PARTIALLY_SUCCEEDED.value,
        AuditJobStatus.FAILED.value,
        AuditJobStatus.CANCELLED.value,
    ):
        # Terminal jobs are immutable — never re-run one.
        return {"job_id": str(job.id), "status": job.status}
    website = WebsiteRepository(db).get_by_id(job.website_id)
    if website is None:
        jobs.update(job, status=AuditJobStatus.FAILED.value,
                    error_message="Website no longer exists", progress=100,
                    finished_at=_utcnow())
        db.commit()
        return {"job_id": str(job.id), "status": "failed", "error": "website missing"}
    collect = collector or COLLECTOR or collect_page
    fetch_robots = robots_fetcher or ROBOTS_FETCHER or fetch_robots_disallow
    config = dict(job.config or {})
    start_url = config.get("start_url") or website.url
    max_pages = int(config.get("max_pages", 20))
    max_depth = int(config.get("max_depth", 2))
    allowed_types = set(config.get("allowed_page_types") or [])
    timeout_seconds = int(config.get("per_page_timeout_seconds", 30))
    domain = website.domain
    try:
        jobs.update(
            job, status=AuditJobStatus.RUNNING.value, progress=0,
            started_at=_utcnow(), error_message=None,
        )
        db.commit()
        origin = f"{urlparse(start_url).scheme}://{domain}"
        disallowed, robots_respected = fetch_robots(origin)
        jobs.update(job, robots_respected=bool(robots_respected))
        db.commit()

        pages = AuditPageRepository(db)
        findings = AuditFindingRepository(db)
        evidence_repo = EvidenceRepository(db)
        storage = get_storage_adapter()
        queue: deque[tuple[str, int]] = deque([(start_url, 0)])
        visited: set[str] = set()
        link_sources: dict[str, set[str]] = {}
        failed_pages: dict[str, str] = {}  # normalised url -> reason
        screenshot_evidence: dict[str, uuid.UUID] = {}  # page id -> screenshot evidence id
        processed = 0
        start_failed_reason: str | None = None
        is_first = True

        while queue and processed < max_pages:
            db.refresh(job)
            if job.status == AuditJobStatus.CANCELLED.value:
                break
            url, depth = queue.popleft()
            normalised = normalize_url(url)
            if normalised in visited:
                continue
            visited.add(normalised)
            if depth > max_depth:
                continue
            processed += 1
            page = pages.create(audit_id=job.id, website_id=job.website_id, url=normalised)
            db.commit()
            if _is_disallowed(urlparse(normalised).path or "/", disallowed):
                reason = "Blocked by robots.txt"
                pages.update(page, status="failed", error=reason, collected_at=_utcnow())
                job.pages_failed += 1
                failed_pages[normalised] = reason
                if is_first:
                    start_failed_reason = reason
                is_first = False
                db.commit()
                continue
            try:
                collected = collect(
                    normalised, timeout_seconds=timeout_seconds, domain=domain
                )
            except Exception as exc:  # noqa: BLE001 - per-page failure, not job failure
                reason = str(exc) or exc.__class__.__name__
                pages.update(page, status="failed", error=reason[:1000],
                             collected_at=_utcnow())
                job.pages_failed += 1
                failed_pages[normalised] = reason
                if is_first:
                    start_failed_reason = reason
                is_first = False
                jobs.update(job, progress=min(99, int(100 * processed / max_pages)))
                db.commit()
                continue
            is_first = False
            if collected.error:
                pages.update(page, status="failed", error=collected.error[:1000],
                             collected_at=_utcnow())
                job.pages_failed += 1
                failed_pages[normalised] = collected.error
                jobs.update(job, progress=min(99, int(100 * processed / max_pages)))
                db.commit()
                continue
            status_code = collected.status_code
            http_failed = status_code is not None and status_code >= 400
            pages.update(
                page,
                status="failed" if http_failed else "collected",
                title=collected.title,
                status_code=status_code,
                load_ms=collected.load_ms,
                has_meta_description=bool(collected.has_meta_description),
                forms_count=int(collected.forms_count or 0),
                buttons_count=int(collected.buttons_count or 0),
                error=f"HTTP {status_code}" if http_failed else None,
                collected_at=_utcnow(),
            )
            if http_failed:
                job.pages_failed += 1
                failed_pages[normalised] = f"HTTP {status_code}"
            else:
                job.pages_collected += 1
            # Evidence: screenshot + HTML snapshot, stored by path only.
            screenshot_id: uuid.UUID | None = None
            if collected.screenshot:
                path = f"audits/{job.id}/{page.id}/screenshot.png"
                storage.save(path, collected.screenshot)
                record = evidence_repo.create(
                    audit_id=job.id, page_id=page.id,
                    kind="screenshot", stored_path=path,
                )
                screenshot_id = record.id
                screenshot_evidence[str(page.id)] = record.id
            if collected.html:
                path = f"audits/{job.id}/{page.id}/snapshot.html"
                storage.save(path, collected.html)
                evidence_repo.create(
                    audit_id=job.id, page_id=page.id,
                    kind="html_snapshot", stored_path=path,
                )
            # Objective checks for this page (no scores, no severity).
            if not http_failed:
                if not (collected.title or "").strip():
                    finding = findings.create(
                        audit_id=job.id, page_id=page.id,
                        check_code="missing_title",
                        message="Page has no <title> (or the title is empty)",
                        evidence_id=screenshot_id,
                    )
                    if screenshot_id is not None:
                        evidence_repo.update(
                            evidence_repo.get_by_id(screenshot_id), finding_id=finding.id
                        )
                if not collected.has_meta_description:
                    finding = findings.create(
                        audit_id=job.id, page_id=page.id,
                        check_code="missing_meta_description",
                        message="Page has no meta description",
                        evidence_id=screenshot_id,
                    )
                    if screenshot_id is not None:
                        evidence_repo.update(
                            evidence_repo.get_by_id(screenshot_id), finding_id=finding.id
                        )
            if http_failed:
                findings.create(
                    audit_id=job.id, page_id=page.id,
                    check_code="http_error",
                    message=f"Page returned HTTP {status_code}",
                    evidence_id=screenshot_id,
                )
            # Enqueue same-origin links for the BFS.
            for link in collected.links or []:
                try:
                    link_normalised = normalize_url(link)
                except Exception as exc:  # noqa: BLE001 - skip unparsable links
                    logger.debug("Skipping unparsable link %r: %s", link, exc)
                    continue
                if extract_domain(link_normalised) != domain:
                    continue
                if allowed_types and _page_type_of(link_normalised) not in allowed_types:
                    continue
                link_sources.setdefault(link_normalised, set()).add(normalised)
                if link_normalised not in visited and depth + 1 <= max_depth:
                    queue.append((link_normalised, depth + 1))
            jobs.update(job, progress=min(99, int(100 * processed / max_pages)))
            db.commit()

        db.refresh(job)
        if job.status == AuditJobStatus.CANCELLED.value:
            jobs.update(job, finished_at=_utcnow())
            db.commit()
            logger.info("Audit job %s cancelled after %d pages", job.id, processed)
            return {"job_id": str(job.id), "status": "cancelled"}

        # broken_link: an internal link (from a collected page) whose
        # target failed during the crawl. The finding lives on the
        # page that contains the link.
        for target, sources in link_sources.items():
            if target not in failed_pages:
                continue
            for source_url in sources:
                # Look the source page up by URL (one query per source).
                source_page = db.scalar(
                    select(AuditPage).where(
                        AuditPage.audit_id == job.id, AuditPage.url == source_url
                    )
                )
                if source_page is None:
                    continue
                evidence_id = screenshot_evidence.get(str(source_page.id))
                findings.create(
                    audit_id=job.id, page_id=source_page.id,
                    check_code="broken_link",
                    message=(
                        f"Link to {target} failed during the crawl "
                        f"({failed_pages[target]})"
                    ),
                    evidence_id=evidence_id,
                )
        db.commit()

        if processed == 0:
            jobs.update(
                job, status=AuditJobStatus.FAILED.value, progress=100,
                finished_at=_utcnow(),
                error_message="No pages could be collected",
            )
            db.commit()
            return {"job_id": str(job.id), "status": "failed",
                    "error": "no pages collected"}
        if start_failed_reason is not None:
            jobs.update(
                job, status=AuditJobStatus.FAILED.value, progress=100,
                finished_at=_utcnow(),
                error_message=f"Start page failed: {start_failed_reason}"[:1000],
            )
            log_activity(
                db, organization_id=job.organization_id, user_id=job.created_by,
                action="audit.failed", entity_type="audit_job", entity_id=job.id,
            )
            db.commit()
            logger.info("Audit job %s failed: start page failed", job.id)
            return {"job_id": str(job.id), "status": "failed",
                    "error": start_failed_reason}
        if job.pages_failed > 0:
            final_status = AuditJobStatus.PARTIALLY_SUCCEEDED.value
        else:
            final_status = AuditJobStatus.COMPLETED.value
        jobs.update(
            job, status=final_status, progress=100, finished_at=_utcnow(),
        )
        log_activity(
            db, organization_id=job.organization_id, user_id=job.created_by,
            action="audit.completed" if final_status == AuditJobStatus.COMPLETED.value
            else "audit.partially_succeeded",
            entity_type="audit_job", entity_id=job.id,
        )
        db.commit()
        logger.info(
            "Audit job %s %s: %d collected, %d failed",
            job.id, final_status, job.pages_collected, job.pages_failed,
        )
        return {"job_id": str(job.id), "status": final_status,
                "pages_collected": job.pages_collected,
                "pages_failed": job.pages_failed}
    except Exception as exc:  # worker must mark the job failed, never raise
        db.rollback()
        job = jobs.get_by_id(job_uuid)
        if job is not None and job.status not in (
            AuditJobStatus.COMPLETED.value,
            AuditJobStatus.PARTIALLY_SUCCEEDED.value,
            AuditJobStatus.FAILED.value,
            AuditJobStatus.CANCELLED.value,
        ):
            jobs.update(
                job, status=AuditJobStatus.FAILED.value, progress=100,
                finished_at=_utcnow(), error_message=str(exc)[:1000],
            )
            db.commit()
        logger.exception("Audit job %s failed", job_uuid)
        return {"job_id": str(job_uuid), "status": "failed", "error": str(exc)}


def main() -> None:
    """``python -m app.workers.audit_worker``: run an RQ worker."""
    import logging as _logging

    from redis import Redis
    from rq import Queue, Worker

    from app.core.config import get_settings

    _logging.basicConfig(level=_logging.INFO)
    connection = Redis.from_url(get_settings().redis_url)
    worker = Worker([Queue(QUEUE_NAME, connection=connection)], connection=connection)
    logger.info("Starting RQ worker on queue '%s'", QUEUE_NAME)
    worker.work()


if __name__ == "__main__":
    main()
