"""Detection service — run the rule engine over a completed audit
and manage human review of findings (Phase 6, Workflow 4).

Business rules (the API layer only checks permissions):
- detection runs only on a **completed or partially_completed**
  audit. Any other status is a 409 — there is nothing to analyse
  on a queued/running/failed job, and a cancelled job is never
  re-analysed;
- the run reads the HTML snapshots the Phase 5 runner stored
  (``AuditEvidence`` rows of kind ``html_snapshot``), one page at a
  time; a page with no snapshot is skipped, never invented;
- a re-run **supersedes** the previous run's *unreviewed* findings
  (they are deleted) and **keeps** every reviewed finding, so a
  human decision is never silently rewritten. A rule that already
  has a reviewed finding on the same page is not re-created;
- review moves a finding only out of ``unreviewed``. Reviewing an
  already-reviewed finding is a 409;
- every query is organization-scoped.
"""

from __future__ import annotations

import base64
import binascii
import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, select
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
from app.models.findings import (
    DetectionRun,
    DetectionRunStatus,
    Finding,
    FindingStatus,
    PatternCategory,
    Severity,
)
from app.services import activity_log_service, detection_engine
from app.services.detection_engine import RULES_VERSION

RUNNABLE_STATUSES = {AuditJobStatus.COMPLETED, AuditJobStatus.PARTIALLY_COMPLETED}
CATEGORIES = [category.value for category in PatternCategory]
SEVERITIES = [severity.value for severity in Severity]
STATUSES = [status.value for status in FindingStatus]
REVIEW_TARGETS = {
    FindingStatus.CONFIRMED,
    FindingStatus.DISMISSED,
    FindingStatus.FALSE_POSITIVE,
}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def detection_run_response(run: DetectionRun, screenshot_url: str | None = None) -> dict:
    return {
        "id": str(run.id),
        "organization_id": str(run.organization_id),
        # NULL for a browser scan (batch #13): no audit job exists.
        "audit_job_id": str(run.audit_job_id) if run.audit_job_id else None,
        "website_id": str(run.website_id),
        "source": run.source,
        "html_path": run.html_path,
        "screenshot_url": screenshot_url,
        "rules_version": run.rules_version,
        "status": run.status.value,
        "pages_scanned": run.pages_scanned,
        "findings_created": run.findings_created,
        "started_at": _iso(run.started_at),
        "finished_at": _iso(run.finished_at),
        "error": run.error,
        "triggered_by_id": str(run.triggered_by_id) if run.triggered_by_id else None,
    }


def finding_response(
    finding: Finding,
    evidence_filename: str | None = None,
    source: str | None = None,
    lang: str = "en",
    screenshot_url: str | None = None,
) -> dict:
    """One finding as a plain dict. ``source`` is the origin of the
    run that created it ("audit" or "browser"); callers that already
    know it pass it in, otherwise it defaults to "audit" — every
    finding created before batch #13 is an audit finding.

    ``lang`` localises the rule title + explanation on read (batch
    #17): ``"vi"`` renders the Vietnamese texts from the engine,
    anything else returns the stored English unchanged. The matched
    text is evidence from the scanned page and is never translated.

    ``screenshot_url`` is the API path of the run's screenshot
    (batch #20) — the same URL for every finding of one run, or
    None when the scan carried no screenshot.
    """
    title = finding.title
    explanation = finding.explanation
    if lang == "vi":
        texts = detection_engine.localise_rule_texts(finding.rule_id, "vi")
        if texts is not None:
            title = texts["title"]
            explanation = texts["explanation"]
    # Batch #25: IMT maxims of the rule that fired (the SC-02 alias
    # still resolves, so findings stored under 6.1 keep their
    # maxims); unknown rules report None rather than invented data.
    rule = detection_engine.get_rule(finding.rule_id)
    maxims = list(rule.maxims) if rule is not None and rule.maxims else None
    return {
        "id": str(finding.id),
        "organization_id": str(finding.organization_id),
        "detection_run_id": str(finding.detection_run_id),
        # NULL for a browser-scan finding (batch #13).
        "audit_job_id": str(finding.audit_job_id) if finding.audit_job_id else None,
        "audit_page_id": str(finding.audit_page_id) if finding.audit_page_id else None,
        "source": source or "audit",
        "evidence_id": str(finding.evidence_id) if finding.evidence_id else None,
        "evidence_filename": evidence_filename,
        "screenshot_url": screenshot_url,
        "page_url": finding.page_url,
        "category": finding.category.value,
        "severity": finding.severity.value,
        "rule_id": finding.rule_id,
        "maxims": maxims,
        "rule_name": finding.rule_name,
        "title": title,
        "explanation": explanation,
        "matched_text": finding.matched_text,
        "selector": finding.selector,
        "confidence": finding.confidence,
        "status": finding.status.value,
        "reviewed_by_id": str(finding.reviewed_by_id) if finding.reviewed_by_id else None,
        "reviewed_at": _iso(finding.reviewed_at),
        "review_note": finding.review_note,
        "created_at": _iso(finding.created_at),
    }


async def get_detection_run(
    db: AsyncSession, organization_id: uuid.UUID, run_id: uuid.UUID
) -> DetectionRun:
    run = await db.get(DetectionRun, run_id)
    if run is None or run.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="Detection run not found")
    return run


async def list_detection_runs(
    db: AsyncSession, organization_id: uuid.UUID, audit_job_id: uuid.UUID, page: int, page_size: int
) -> tuple[list[DetectionRun], int]:
    stmt = (
        select(DetectionRun)
        .where(
            DetectionRun.organization_id == organization_id,
            DetectionRun.audit_job_id == audit_job_id,
        )
        .order_by(DetectionRun.created_at.desc())
    )
    count = await db.execute(select(func.count()).select_from(stmt.subquery()))
    total = int(count.scalar_one())
    rows = await db.execute(stmt.offset((page - 1) * page_size).limit(page_size))
    return list(rows.scalars().all()), total


async def list_browser_runs(
    db: AsyncSession, organization_id: uuid.UUID, website_id: uuid.UUID, page: int, page_size: int
) -> tuple[list[DetectionRun], int]:
    """Browser scans (source=browser) for one website, newest first
    (batch #23 — the Audits page history list). ``created_at`` is a
    server default with second precision in SQLite, so two scans
    in the same second tie — ``started_at`` (set in Python with
    microsecond precision) breaks the tie, newest first."""
    stmt = (
        select(DetectionRun)
        .where(
            DetectionRun.organization_id == organization_id,
            DetectionRun.website_id == website_id,
            DetectionRun.source == "browser",
        )
        .order_by(DetectionRun.created_at.desc(), DetectionRun.started_at.desc())
    )
    count = await db.execute(select(func.count()).select_from(stmt.subquery()))
    total = int(count.scalar_one())
    rows = await db.execute(stmt.offset((page - 1) * page_size).limit(page_size))
    return list(rows.scalars().all()), total


async def run_sources_for(db: AsyncSession, run_ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    """One query for the origin of several runs ("audit" / "browser"),
    so a findings list can show each row's source without an N+1."""
    if not run_ids:
        return {}
    rows = await db.execute(
        select(DetectionRun.id, DetectionRun.source).where(DetectionRun.id.in_(run_ids))
    )
    return {run_id: source for run_id, source in rows.all()}


async def run_detection(
    db: AsyncSession,
    job: AuditJob,
    *,
    settings: Settings,
    triggered_by_id: uuid.UUID | None = None,
) -> DetectionRun:
    """Run the rule engine over ``job``'s collected pages.

    Never raises for a bad page or a missing snapshot — those are
    recorded on the run. Raises only for a job in a non-runnable
    status (a caller error, 409). The caller (API or audit runner)
    decides whether to surface the returned run.
    """
    if job.status not in RUNNABLE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=(
                f"Detection can only run on a completed or partially completed audit "
                f"(current status: {job.status.value})"
            ),
        )
    run = DetectionRun(
        organization_id=job.organization_id,
        audit_job_id=job.id,
        website_id=job.website_id,
        rules_version=RULES_VERSION,
        status=DetectionRunStatus.RUNNING,
        started_at=datetime.now(UTC),
        triggered_by_id=triggered_by_id,
    )
    db.add(run)
    await db.flush()

    # Reviewed findings from earlier runs are human decisions: keep
    # them, and do not create a duplicate for the same page+rule.
    reviewed_rows = await db.execute(
        select(Finding.audit_page_id, Finding.rule_id).where(
            Finding.organization_id == job.organization_id,
            Finding.audit_job_id == job.id,
            Finding.status != FindingStatus.UNREVIEWED,
        )
    )
    reviewed_keys = {(row[0], row[1]) for row in reviewed_rows.all()}

    # Supersede unreviewed findings from earlier runs: they belong
    # to a stale rule pass and would otherwise double-count.
    stale_rows = await db.execute(
        select(Finding).where(
            Finding.organization_id == job.organization_id,
            Finding.audit_job_id == job.id,
            Finding.status == FindingStatus.UNREVIEWED,
        )
    )
    for stale in stale_rows.scalars().all():
        await db.delete(stale)
    await db.flush()

    pages_rows = await db.execute(
        select(AuditPage)
        .where(AuditPage.audit_job_id == job.id, AuditPage.status == AuditPageStatus.COLLECTED)
        .order_by(AuditPage.order_index.asc())
    )
    pages = list(pages_rows.scalars().all())
    evidence_rows = await db.execute(
        select(AuditEvidence).where(
            AuditEvidence.audit_job_id == job.id,
            AuditEvidence.kind == EvidenceKind.HTML_SNAPSHOT,
        )
    )
    evidence_by_page = {
        evidence.audit_page_id: evidence
        for evidence in evidence_rows.scalars().all()
        if evidence.audit_page_id is not None
    }

    pages_scanned = 0
    findings_created = 0
    try:
        for page in pages:
            evidence = evidence_by_page.get(page.id)
            if evidence is None:
                continue
            path = Path(settings.storage_path) / evidence.stored_filename
            try:
                html = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            pages_scanned += 1
            for match in detection_engine.analyze_page(html, page.url, page.title):
                if (page.id, match.rule.rule_id) in reviewed_keys:
                    continue
                db.add(
                    Finding(
                        organization_id=job.organization_id,
                        detection_run_id=run.id,
                        audit_job_id=job.id,
                        audit_page_id=page.id,
                        evidence_id=evidence.id,
                        page_url=page.url,
                        category=PatternCategory(match.rule.category),
                        severity=Severity(match.rule.severity),
                        rule_id=match.rule.rule_id,
                        rule_name=match.rule.name,
                        title=match.rule.title,
                        explanation=match.rule.explanation,
                        matched_text=match.matched_text,
                        selector=match.selector,
                        confidence=match.confidence,
                        status=FindingStatus.UNREVIEWED,
                    )
                )
                findings_created += 1
        run.status = DetectionRunStatus.COMPLETED
    except Exception as exc:  # noqa: BLE001 — a broken page must not kill the run record
        run.status = DetectionRunStatus.FAILED
        run.error = str(exc)[:500]
    run.pages_scanned = pages_scanned
    run.findings_created = findings_created
    run.finished_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(run)
    return run


# Largest HTML body a browser scan accepts (5 MB). Enforced by
# the API layer with a 413; a rendered page's outerHTML is normally
# far below this.
MAX_BROWSER_SCAN_HTML_BYTES = 5 * 1024 * 1024

# Largest screenshot a browser scan accepts, decoded PNG bytes
# (2 MB). A viewport PNG is normally a few hundred KB; the cap
# keeps one scan from filling the evidence store. Enforced by the
# API layer with a 413, like the HTML cap.
MAX_BROWSER_SCAN_SCREENSHOT_BYTES = 2 * 1024 * 1024
SCREENSHOT_DATA_URL_PREFIX = "data:image/png;base64,"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def screenshot_rel_path(run_id: uuid.UUID) -> str:
    """Storage path of a browser scan's screenshot, by convention
    from the run id (batch #20).

    No new column is needed: the HTML already lives at
    ``browser-scans/<run-id>.html`` (batch #13), and the screenshot
    lives next to it at ``browser-scans/<run-id>.png``. A run has
    no screenshot when the file is absent (paste-HTML scans, or a
    capture that failed in the extension).
    """
    return f"browser-scans/{run_id}.png"


def decode_browser_scan_screenshot(value: str | None) -> bytes | None:
    """Validate an optional screenshot data URL (batch #20).

    Returns the decoded PNG bytes, or None when no screenshot was
    sent — a scan without one succeeds exactly as before. Raises
    413 when the decoded PNG exceeds the cap, 422 when the value
    is not a PNG data URL, not valid base64, or not a PNG.
    """
    if value is None:
        return None
    if not value.startswith(SCREENSHOT_DATA_URL_PREFIX):
        raise HTTPException(
            status_code=422,
            detail="Screenshot must be a PNG data URL (data:image/png;base64,...)",
        )
    b64 = value[len(SCREENSHOT_DATA_URL_PREFIX) :]
    # Reject oversize without decoding the whole body: base64
    # expands by 4/3, so the decoded size is ~3/4 of the length
    # (padding can only shrink it further).
    if (len(b64) * 3 + 3) // 4 > MAX_BROWSER_SCAN_SCREENSHOT_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Screenshot exceeds the 2 MB limit for a browser scan",
        )
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail="Screenshot is not valid base64") from None
    if len(raw) > MAX_BROWSER_SCAN_SCREENSHOT_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Screenshot exceeds the 2 MB limit for a browser scan",
        )
    if not raw.startswith(PNG_MAGIC):
        raise HTTPException(status_code=422, detail="Screenshot is not a PNG image")
    return raw


def browser_scan_screenshot_url(
    settings: Settings,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    run_id: uuid.UUID,
) -> str | None:
    """API path of one run's screenshot, or None when the file is
    absent. The path is relative; the caller prefixes it with its
    API origin (same pattern as the audit evidence URLs)."""
    path = Path(settings.storage_path) / screenshot_rel_path(run_id)
    if not path.is_file():
        return None
    return (
        f"/api/v1/organizations/{organization_id}/websites/{website_id}"
        f"/browser-scans/{run_id}/screenshot"
    )


async def run_screenshot_urls(
    db: AsyncSession,
    run_ids: set[uuid.UUID],
    organization_id: uuid.UUID,
    settings: Settings,
) -> dict[uuid.UUID, str | None]:
    """One query + one disk check per run: the screenshot URL (or
    None) for several runs, so a findings list can show each row's
    thumbnail without an N+1 — same shape as ``run_sources_for``."""
    if not run_ids:
        return {}
    rows = await db.execute(
        select(DetectionRun.id, DetectionRun.website_id, DetectionRun.source).where(
            DetectionRun.id.in_(run_ids),
            DetectionRun.organization_id == organization_id,
        )
    )
    urls: dict[uuid.UUID, str | None] = {}
    for run_id, website_id, source in rows.all():
        if source != "browser":
            urls[run_id] = None
            continue
        urls[run_id] = browser_scan_screenshot_url(settings, organization_id, website_id, run_id)
    for run_id in run_ids:
        urls.setdefault(run_id, None)
    return urls


async def run_browser_scan(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    *,
    url: str,
    html: str,
    title: str | None,
    triggered_by_id: uuid.UUID | None = None,
    settings: Settings,
    screenshot_png: bytes | None = None,
) -> tuple[DetectionRun, list[Finding]]:
    """Run the rule engine over HTML the user supplied (batch #13).

    Unlike ``run_detection`` there is no audit job and no collected
    page: the run and its findings carry NULL ``audit_job_id`` /
    ``audit_page_id``, ``source="browser"``, and the submitted HTML
    is stored on disk under ``browser-scans/<run-id>.html`` so the
    scan is reproducible. No AuditJob row is created, so the scan
    is not an audit (audits have no monthly limit).

    ``screenshot_png`` (batch #20) is the visible-tab PNG the
    extension captured, stored next to the HTML at
    ``browser-scans/<run-id>.png``. A storage failure must not
    fail the scan itself — the findings are the result, the
    stored copy is only evidence.
    """
    matches = detection_engine.analyze_page(html, url, title)
    now = datetime.now(UTC)
    run = DetectionRun(
        organization_id=organization_id,
        audit_job_id=None,
        website_id=website_id,
        source="browser",
        rules_version=RULES_VERSION,
        status=DetectionRunStatus.RUNNING,
        started_at=now,
        triggered_by_id=triggered_by_id,
    )
    db.add(run)
    await db.flush()

    # Store the submitted HTML for reproducibility. A storage
    # failure must not fail the scan itself — the findings are the
    # result, the stored copy is only evidence.
    try:
        rel_path = f"browser-scans/{run.id}.html"
        path = Path(settings.storage_path) / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
        run.html_path = rel_path
    except OSError:
        run.html_path = None

    # Store the screenshot the same way, when the scan carried
    # one. Same best-effort rule: a failed write leaves the scan
    # without a thumbnail, never without findings.
    if screenshot_png is not None:
        try:
            shot_path = Path(settings.storage_path) / screenshot_rel_path(run.id)
            shot_path.parent.mkdir(parents=True, exist_ok=True)
            shot_path.write_bytes(screenshot_png)
        except OSError:
            pass

    findings: list[Finding] = []
    for match in matches:
        finding = Finding(
            organization_id=organization_id,
            detection_run_id=run.id,
            audit_job_id=None,
            audit_page_id=None,
            evidence_id=None,
            page_url=url,
            category=PatternCategory(match.rule.category),
            severity=Severity(match.rule.severity),
            rule_id=match.rule.rule_id,
            rule_name=match.rule.name,
            title=match.rule.title,
            explanation=match.rule.explanation,
            matched_text=match.matched_text,
            selector=match.selector,
            confidence=match.confidence,
            status=FindingStatus.UNREVIEWED,
        )
        db.add(finding)
        findings.append(finding)

    run.status = DetectionRunStatus.COMPLETED
    run.pages_scanned = 1
    run.findings_created = len(findings)
    run.finished_at = datetime.now(UTC)
    activity_log_service.record(
        db,
        organization_id,
        triggered_by_id,
        activity_log_service.ACTION_BROWSER_SCAN_CREATED,
        "detection_run",
        run.id,
        {"url": url, "findings_created": len(findings)},
    )
    await db.commit()
    await db.refresh(run)
    return run, findings


async def list_findings(
    db: AsyncSession,
    organization_id: uuid.UUID,
    page: int,
    page_size: int,
    *,
    audit_job_id: uuid.UUID | None = None,
    detection_run_id: uuid.UUID | None = None,
    website_id: uuid.UUID | None = None,
    category: PatternCategory | None = None,
    severity: Severity | None = None,
    status: FindingStatus | None = None,
) -> tuple[list[Finding], int]:
    stmt = select(Finding).where(Finding.organization_id == organization_id)
    if audit_job_id is not None:
        stmt = stmt.where(Finding.audit_job_id == audit_job_id)
    if detection_run_id is not None:
        # One run's findings — the browser-scan report endpoint
        # (batch #23) reads a single scan this way.
        stmt = stmt.where(Finding.detection_run_id == detection_run_id)
    if website_id is not None:
        # Findings do not store website_id; join through their
        # DetectionRun, which always carries it — for audit findings
        # and for browser-scan findings alike (batch #13). Joining
        # through AuditJob would silently drop browser findings,
        # whose audit_job_id is NULL.
        stmt = stmt.join(DetectionRun, DetectionRun.id == Finding.detection_run_id).where(
            DetectionRun.website_id == website_id
        )
    if category is not None:
        stmt = stmt.where(Finding.category == category)
    if severity is not None:
        stmt = stmt.where(Finding.severity == severity)
    if status is not None:
        stmt = stmt.where(Finding.status == status)
    count = await db.execute(select(func.count()).select_from(stmt.subquery()))
    total = int(count.scalar_one())
    rows = await db.execute(
        stmt.order_by(Finding.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return list(rows.scalars().all()), total


async def get_finding(
    db: AsyncSession, organization_id: uuid.UUID, finding_id: uuid.UUID
) -> Finding:
    finding = await db.get(Finding, finding_id)
    if finding is None or finding.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="Finding not found")
    return finding


async def review_finding(
    db: AsyncSession,
    finding: Finding,
    reviewer_id: uuid.UUID,
    target_status: FindingStatus,
    note: str | None,
) -> Finding:
    if target_status not in REVIEW_TARGETS:
        raise HTTPException(
            status_code=422,
            detail="Review status must be confirmed, dismissed or false_positive",
        )
    if finding.status != FindingStatus.UNREVIEWED:
        raise HTTPException(
            status_code=409,
            detail=f"Finding in status {finding.status.value} cannot be reviewed again",
        )
    finding.status = target_status
    finding.reviewed_by_id = reviewer_id
    finding.reviewed_at = datetime.now(UTC)
    finding.review_note = note
    await db.commit()
    await db.refresh(finding)
    # Phase 11: a human review decision is a key action in the log.
    activity_log_service.record(
        db,
        finding.organization_id,
        reviewer_id,
        activity_log_service.ACTION_FINDING_REVIEWED,
        "finding",
        finding.id,
        {"status": target_status.value, "rule_id": finding.rule_id},
    )
    await db.commit()
    return finding


async def count_findings_for_org(db: AsyncSession, organization_id: uuid.UUID) -> int:
    row = await db.execute(
        select(func.count()).select_from(Finding).where(Finding.organization_id == organization_id)
    )
    return int(row.scalar_one())


async def finding_counts_by_category(
    db: AsyncSession, organization_id: uuid.UUID, audit_job_id: uuid.UUID | None = None
) -> dict:
    """Real counts per category (and per status / severity) for an
    audit report or an org. Zeroes are real zeroes — no findings
    were recorded — never invented numbers."""
    stmt = select(Finding.category, func.count()).where(Finding.organization_id == organization_id)
    if audit_job_id is not None:
        stmt = stmt.where(Finding.audit_job_id == audit_job_id)
    category_rows = await db.execute(stmt.group_by(Finding.category))
    by_category = {category.value: 0 for category in PatternCategory}
    for category, count in category_rows.all():
        by_category[category.value] = int(count)

    status_stmt = select(Finding.status, func.count()).where(
        Finding.organization_id == organization_id
    )
    if audit_job_id is not None:
        status_stmt = status_stmt.where(Finding.audit_job_id == audit_job_id)
    status_rows = await db.execute(status_stmt.group_by(Finding.status))
    by_status = {status.value: 0 for status in FindingStatus}
    for status, count in status_rows.all():
        by_status[status.value] = int(count)

    severity_stmt = select(Finding.severity, func.count()).where(
        Finding.organization_id == organization_id
    )
    if audit_job_id is not None:
        severity_stmt = severity_stmt.where(Finding.audit_job_id == audit_job_id)
    severity_rows = await db.execute(severity_stmt.group_by(Finding.severity))
    by_severity = {severity.value: 0 for severity in Severity}
    for severity, count in severity_rows.all():
        by_severity[severity.value] = int(count)

    return {
        "total": sum(by_category.values()),
        "by_category": by_category,
        "by_status": by_status,
        "by_severity": by_severity,
    }


async def evidence_filename_for(db: AsyncSession, finding: Finding) -> str | None:
    if finding.evidence_id is None:
        return None
    evidence = await db.get(AuditEvidence, finding.evidence_id)
    return evidence.stored_filename if evidence is not None else None
