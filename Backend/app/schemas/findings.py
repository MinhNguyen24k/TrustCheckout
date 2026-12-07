"""Pydantic schemas for dark-pattern detection (Phase 6, Workflow 4)."""

from __future__ import annotations

from pydantic import BaseModel, Field, HttpUrl

from app.models.findings import FindingStatus


class DetectionRunResponse(BaseModel):
    id: str
    organization_id: str
    # NULL for a browser scan (batch #13): no audit job exists.
    audit_job_id: str | None
    website_id: str
    # "audit" or "browser" (batch #13).
    source: str = "audit"
    # Relative path of the stored submitted HTML, browser scans only.
    html_path: str | None = None
    # API path of the run's screenshot (batch #20), or None when
    # the scan carried no screenshot. The path is relative so the
    # caller prefixes it with its API origin.
    screenshot_url: str | None = None
    rules_version: str
    status: str
    pages_scanned: int
    findings_created: int
    started_at: str | None
    finished_at: str | None
    error: str | None
    triggered_by_id: str | None


class DetectionTriggerResponse(BaseModel):
    """What a manual detection trigger returns: the run, and the
    findings it created (so the caller does not need a second call
    to see what was found)."""

    run: DetectionRunResponse
    findings: list[FindingResponse]


class FindingResponse(BaseModel):
    id: str
    organization_id: str
    detection_run_id: str
    # NULL for a browser-scan finding (batch #13).
    audit_job_id: str | None
    audit_page_id: str | None
    # "audit" or "browser" (batch #13) — the run that created it.
    source: str = "audit"
    evidence_id: str | None
    evidence_filename: str | None
    # API path of the run's screenshot (batch #20), or None when
    # the scan carried no screenshot (paste-HTML scans, or a failed
    # capture in the extension). Same screenshot for every finding
    # of one run: it shows the page as it looked when scanned.
    screenshot_url: str | None = None
    page_url: str
    category: str
    severity: str
    rule_id: str
    # IMT maxims violated by this finding's rule (batch #25), from
    # detection_engine.get_rule(rule_id).maxims; None/empty when the
    # rule is unknown (finding stored under a rule since removed).
    maxims: list[str] | None = None
    rule_name: str
    title: str
    explanation: str
    matched_text: str
    selector: str
    confidence: int
    status: str
    reviewed_by_id: str | None
    reviewed_at: str | None
    review_note: str | None
    created_at: str | None


class FindingReview(BaseModel):
    """Human review of one finding. ``status`` is the reviewer's
    verdict; ``note`` is optional but recommended — it is the audit
    trail for why a signal was confirmed or rejected."""

    status: FindingStatus
    note: str | None = Field(default=None, max_length=2000)


class BrowserScanResponse(BaseModel):
    """One browser scan, read back (batch #23): the run, the page
    it scanned, and that run's findings grouped by category /
    severity / status. ``pages_scanned`` is always 1 (one scan =
    one page); ``findings_created`` and ``html_path`` live on
    ``run``. ``url`` is None only when the scan found nothing —
    the run itself stores no URL, so with zero findings there is
    no page URL to report.

    The top-level ``screenshot_url`` / ``html_path`` /
    ``pages_scanned`` / ``findings_created`` / ``findings_by_*``
    fields mirror the same values from ``run`` / the grouped
    maps, because the Audits page reads them at the top level
    (coordinator fix, batch #23)."""

    run: DetectionRunResponse
    url: str | None
    findings: list[FindingResponse]
    total_findings: int
    by_category: dict[str, int]
    by_severity: dict[str, int]
    by_status: dict[str, int]
    # Top-level mirrors of run.* / by_* (see docstring).
    screenshot_url: str | None = None
    html_path: str | None = None
    pages_scanned: int = 1
    findings_created: int = 0
    findings_by_category: dict[str, int] = {}
    findings_by_severity: dict[str, int] = {}
    findings_by_status: dict[str, int] = {}


class BrowserScanCreate(BaseModel):
    """HTML of the page the user is viewing, supplied by the app
    form or the Chrome extension (batch #13). The URL must be
    http/https; the HTML is the live rendered DOM, up to 5 MB
    (larger bodies are rejected with 413 by the endpoint, not by
    this schema, so the error code stays distinct from 422)."""

    url: HttpUrl
    html: str = Field(min_length=1)
    title: str | None = Field(default=None, max_length=500)
    # Optional PNG screenshot of the visible tab, sent by the
    # Chrome extension (batch #20) as a data URL
    # ("data:image/png;base64,..."). Viewport only, never a
    # full-page capture. The endpoint validates it (413 when the
    # decoded PNG exceeds the cap, 422 when it is not a PNG data
    # URL); a scan without one succeeds exactly as before.
    screenshot: str | None = Field(default=None)
