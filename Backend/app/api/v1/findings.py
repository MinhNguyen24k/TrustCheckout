"""Dark-pattern findings API — Phase 6, Workflow 4.

Routes (all organization-scoped, role-checked):
- POST .../audits/{audit_id}/detect — run detection over a
  completed audit (manual trigger; the audit runner also triggers
  it automatically when an audit finishes).
- GET  .../audits/{audit_id}/detection-runs — list runs for an audit.
- GET  .../audits/{audit_id}/findings — findings for one audit.
- GET  /organizations/{org_id}/findings — org-wide findings.
- GET  /organizations/{org_id}/findings/{finding_id} — one finding.
- POST /organizations/{org_id}/findings/{finding_id}/review —
  human review (Analyst and above; Viewer is read-only).
"""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.deps import require_permission
from app.models.findings import FindingStatus, PatternCategory, Severity
from app.schemas.findings import (
    BrowserScanCreate,
    BrowserScanResponse,
    DetectionRunResponse,
    DetectionTriggerResponse,
    FindingResponse,
    FindingReview,
)
from app.schemas.pagination import page_params, paginate
from app.services import audit_service, billing_service, detection_service, website_service

router = APIRouter(prefix="/organizations/{org_id}", tags=["findings"])


@router.post(
    "/websites/{website_id}/audits/{audit_id}/detect",
    response_model=DetectionTriggerResponse,
    status_code=201,
)
async def trigger_detection(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    audit_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("detection.run"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    org, member = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    job = await audit_service.get_audit(db, org.id, audit_id, website.id)
    run = await detection_service.run_detection(
        db, job, settings=settings, triggered_by_id=member.user_id
    )
    findings, _ = await detection_service.list_findings(db, org.id, 1, 100, audit_job_id=job.id)
    # Show the findings this run created first (newest run first is
    # already the list order; the response is capped at 100, the
    # full list is available from GET .../findings).
    return DetectionTriggerResponse(
        run=DetectionRunResponse(**detection_service.detection_run_response(run)),
        findings=[
            FindingResponse(
                **detection_service.finding_response(
                    f, await detection_service.evidence_filename_for(db, f), "audit"
                )
            )
            for f in findings
        ],
    )


@router.post(
    "/websites/{website_id}/browser-scans",
    response_model=DetectionTriggerResponse,
    status_code=201,
)
async def create_browser_scan(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    payload: BrowserScanCreate,
    org_and_member: Annotated[tuple, Depends(require_permission("detection.run"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Scan the page the user is viewing (batch #13).

    The caller supplies the page's URL + rendered HTML (pasted in
    the app or captured by the Chrome extension from the user's own
    browser). Server-side Playwright never runs, so sites that
    block automated browsers (Etsy, Shopee) are scannable this way
    — the request comes from the user's real browser session.

    No AuditJob is created and the monthly audit quota is not
    consumed. The monthly BROWSER-SCAN quota does apply (batch #23,
    task 3): one scan = one page, counted per organization in the
    current UTC calendar month against the plan's
    ``max_browser_scans_per_month`` — over the limit the request is
    rejected with 403 before anything is stored or scanned.
    The submitted HTML is stored on disk for
    reproducibility and is never served back as executable HTML.
    An optional PNG screenshot of the visible tab (batch #20,
    sent by the extension) is stored next to it and served back
    as ``image/png`` from the screenshot endpoint.
    """
    org, member = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    # Monthly browser-scan quota (batch #23, task 3): one scan = one
    # page. Checked before the HTML is stored or scanned, so a
    # rejected request creates no DetectionRun and consumes nothing.
    await billing_service.check_browser_scan_limit(db, org.id)
    if len(payload.html.encode("utf-8")) > detection_service.MAX_BROWSER_SCAN_HTML_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Submitted HTML exceeds the 5 MB limit for a browser scan",
        )
    screenshot_png = detection_service.decode_browser_scan_screenshot(payload.screenshot)
    run, findings = await detection_service.run_browser_scan(
        db,
        org.id,
        website.id,
        url=str(payload.url),
        html=payload.html,
        title=payload.title,
        triggered_by_id=member.user_id,
        settings=settings,
        screenshot_png=screenshot_png,
    )
    shot_url = detection_service.browser_scan_screenshot_url(settings, org.id, website.id, run.id)
    return DetectionTriggerResponse(
        run=DetectionRunResponse(
            **detection_service.detection_run_response(run, screenshot_url=shot_url)
        ),
        findings=[
            FindingResponse(
                **detection_service.finding_response(
                    f,
                    await detection_service.evidence_filename_for(db, f),
                    "browser",
                    screenshot_url=shot_url,
                )
            )
            for f in findings
        ],
    )


@router.get(
    "/websites/{website_id}/browser-scans",
)
async def list_browser_scans(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("finding.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
):
    """List browser scans for one website, newest first (batch #23,
    coordinator fix — the Audits page history list calls this; the
    detail endpoint below is the per-scan report). Each item is a
    DetectionRun plus the scanned page URL (from its first
    finding; a scan with no findings has no URL to report)."""
    org, _ = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    page, page_size = pagination
    runs, total = await detection_service.list_browser_runs(db, org.id, website.id, page, page_size)
    items = []
    for run in runs:
        first, _ = await detection_service.list_findings(db, org.id, 1, 1, detection_run_id=run.id)
        shot_url = detection_service.browser_scan_screenshot_url(
            settings, org.id, website.id, run.id
        )
        items.append(
            {
                **detection_service.detection_run_response(run, screenshot_url=shot_url),
                "url": first[0].page_url if first else None,
            }
        )
    return paginate(items, total, page, page_size)


@router.get(
    "/websites/{website_id}/browser-scans/{run_id}",
    response_model=BrowserScanResponse,
)
async def get_browser_scan(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    run_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("finding.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    lang: Annotated[Literal["vi", "en"], Query()] = "en",
):
    """Read one browser scan back (batch #23): the run, the page
    URL it scanned, and that run's findings grouped by category /
    severity / status — the read side of the browser-scan report,
    since the extension is now the primary scan path and server
    audit creation is gone from the UI.

    The run's own fields carry the rest: ``pages_scanned`` is
    always 1 (one scan = one page), ``findings_created`` is the
    count, ``html_path`` is the stored submitted HTML (for
    reproducibility), ``screenshot_url`` the visible-tab PNG when
    the scan carried one, and ``started_at`` / ``finished_at``
    the time. An audit run's id, or a run from another website or
    org, is a 404 — never a leak.
    """
    org, _ = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    run = await detection_service.get_detection_run(db, org.id, run_id)
    if run.website_id != website.id or run.source != "browser":
        raise HTTPException(status_code=404, detail="Browser scan not found")
    findings, _ = await detection_service.list_findings(
        db, org.id, 1, 1000, detection_run_id=run.id
    )
    shot_url = detection_service.browser_scan_screenshot_url(settings, org.id, website.id, run.id)
    by_category: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for finding in findings:
        by_category[finding.category.value] = by_category.get(finding.category.value, 0) + 1
        by_severity[finding.severity.value] = by_severity.get(finding.severity.value, 0) + 1
        by_status[finding.status.value] = by_status.get(finding.status.value, 0) + 1
    return BrowserScanResponse(
        run=DetectionRunResponse(
            **detection_service.detection_run_response(run, screenshot_url=shot_url)
        ),
        # Every finding of one run carries the same page URL.
        url=findings[0].page_url if findings else None,
        findings=[
            FindingResponse(
                **detection_service.finding_response(
                    f,
                    await detection_service.evidence_filename_for(db, f),
                    "browser",
                    lang=lang,
                    screenshot_url=shot_url,
                )
            )
            for f in findings
        ],
        total_findings=len(findings),
        by_category=by_category,
        by_severity=by_severity,
        by_status=by_status,
        # Top-level mirrors (batch #23 coordinator fix): the Audits
        # page reads these at the top level, not under run/by_*.
        screenshot_url=shot_url,
        html_path=run.html_path,
        pages_scanned=run.pages_scanned,
        findings_created=run.findings_created,
        findings_by_category=by_category,
        findings_by_severity=by_severity,
        findings_by_status=by_status,
    )


@router.get("/websites/{website_id}/browser-scans/{run_id}/screenshot")
async def get_browser_scan_screenshot(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    run_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("finding.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    """Serve one browser scan's screenshot (batch #20).

    The PNG is the visible tab the extension captured when the
    scan ran; it shows the page as it looked at scan time. Same
    serving pattern as the audit evidence endpoint (batch #8):
    org-scoped, the path is built from the run id (a UUID, so no
    user input reaches the filesystem) and is still checked to
    stay under the storage root, and the file is served inline
    as ``image/png`` — never as executable HTML. A scan without
    a screenshot (paste-HTML scans, or a failed capture) is a
    404, not an error: the findings stand on their own.
    """
    org, _ = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    run = await detection_service.get_detection_run(db, org.id, run_id)
    if run.website_id != website.id or run.source != "browser":
        raise HTTPException(status_code=404, detail="Browser scan screenshot not found")
    storage_root = Path(settings.storage_path).resolve()
    path = (storage_root / detection_service.screenshot_rel_path(run.id)).resolve()
    if not path.is_relative_to(storage_root) or not path.is_file():
        raise HTTPException(status_code=404, detail="Browser scan screenshot not found")
    return FileResponse(path, media_type="image/png")


@router.get(
    "/websites/{website_id}/audits/{audit_id}/detection-runs",
)
async def list_detection_runs(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    audit_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("finding.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
):
    org, _ = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    job = await audit_service.get_audit(db, org.id, audit_id, website.id)
    page, page_size = pagination
    runs, total = await detection_service.list_detection_runs(db, org.id, job.id, page, page_size)
    return paginate(
        [detection_service.detection_run_response(r) for r in runs], total, page, page_size
    )


@router.get(
    "/websites/{website_id}/audits/{audit_id}/findings",
)
async def list_audit_findings(
    org_id: uuid.UUID,
    website_id: uuid.UUID,
    audit_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("finding.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    category: Annotated[PatternCategory | None, Query()] = None,
    severity: Annotated[Severity | None, Query()] = None,
    status: Annotated[FindingStatus | None, Query()] = None,
    lang: Annotated[Literal["vi", "en"], Query()] = "en",
):
    org, _ = org_and_member
    website = await website_service.get_website(db, org.id, website_id)
    job = await audit_service.get_audit(db, org.id, audit_id, website.id)
    page, page_size = pagination
    findings, total = await detection_service.list_findings(
        db,
        org.id,
        page,
        page_size,
        audit_job_id=job.id,
        category=category,
        severity=severity,
        status=status,
    )
    sources = await detection_service.run_sources_for(db, {f.detection_run_id for f in findings})
    shots = await detection_service.run_screenshot_urls(
        db, {f.detection_run_id for f in findings}, org.id, settings
    )
    items = [
        FindingResponse(
            **detection_service.finding_response(
                f,
                await detection_service.evidence_filename_for(db, f),
                sources.get(f.detection_run_id, "audit"),
                lang=lang,
                screenshot_url=shots.get(f.detection_run_id),
            )
        )
        for f in findings
    ]
    return paginate(items, total, page, page_size)


@router.get("/findings")
async def list_org_findings(
    org_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("finding.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    audit_id: Annotated[uuid.UUID | None, Query()] = None,
    website_id: Annotated[uuid.UUID | None, Query()] = None,
    category: Annotated[PatternCategory | None, Query()] = None,
    severity: Annotated[Severity | None, Query()] = None,
    status: Annotated[FindingStatus | None, Query()] = None,
    lang: Annotated[Literal["vi", "en"], Query()] = "en",
):
    org, _ = org_and_member
    page, page_size = pagination
    findings, total = await detection_service.list_findings(
        db,
        org.id,
        page,
        page_size,
        audit_job_id=audit_id,
        website_id=website_id,
        category=category,
        severity=severity,
        status=status,
    )
    sources = await detection_service.run_sources_for(db, {f.detection_run_id for f in findings})
    shots = await detection_service.run_screenshot_urls(
        db, {f.detection_run_id for f in findings}, org.id, settings
    )
    items = [
        FindingResponse(
            **detection_service.finding_response(
                f,
                await detection_service.evidence_filename_for(db, f),
                sources.get(f.detection_run_id, "audit"),
                lang=lang,
                screenshot_url=shots.get(f.detection_run_id),
            )
        )
        for f in findings
    ]
    return paginate(items, total, page, page_size)


@router.get("/findings/{finding_id}", response_model=FindingResponse)
async def get_org_finding(
    org_id: uuid.UUID,
    finding_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("finding.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    lang: Annotated[Literal["vi", "en"], Query()] = "en",
):
    org, _ = org_and_member
    finding = await detection_service.get_finding(db, org.id, finding_id)
    sources = await detection_service.run_sources_for(db, {finding.detection_run_id})
    shots = await detection_service.run_screenshot_urls(
        db, {finding.detection_run_id}, org.id, settings
    )
    return FindingResponse(
        **detection_service.finding_response(
            finding,
            await detection_service.evidence_filename_for(db, finding),
            sources.get(finding.detection_run_id, "audit"),
            lang=lang,
            screenshot_url=shots.get(finding.detection_run_id),
        )
    )


@router.post("/findings/{finding_id}/review", response_model=FindingResponse)
async def review_org_finding(
    org_id: uuid.UUID,
    finding_id: uuid.UUID,
    payload: FindingReview,
    org_and_member: Annotated[tuple, Depends(require_permission("finding.review"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
):
    org, member = org_and_member
    finding = await detection_service.get_finding(db, org.id, finding_id)
    finding = await detection_service.review_finding(
        db, finding, member.user_id, payload.status, payload.note
    )
    sources = await detection_service.run_sources_for(db, {finding.detection_run_id})
    shots = await detection_service.run_screenshot_urls(
        db, {finding.detection_run_id}, org.id, settings
    )
    return FindingResponse(
        **detection_service.finding_response(
            finding,
            await detection_service.evidence_filename_for(db, finding),
            sources.get(finding.detection_run_id, "audit"),
            screenshot_url=shots.get(finding.detection_run_id),
        )
    )
