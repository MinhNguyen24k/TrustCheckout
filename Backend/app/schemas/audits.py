"""Pydantic schemas for website audits (Phase 5, Workflow 3)."""

from __future__ import annotations

from pydantic import BaseModel, Field, HttpUrl


class AuditCreate(BaseModel):
    """Audit configuration supplied by the caller.

    The crawl starts at ``start_url`` (default: the website URL) and
    follows same-domain links only, up to ``max_pages`` pages and
    ``max_depth`` link hops from the start URL.
    """

    start_url: HttpUrl | None = None
    max_pages: int = Field(default=20, ge=1, le=100)
    max_depth: int = Field(default=2, ge=0, le=3)
    capture_screenshots: bool = False


class AuditJobResponse(BaseModel):
    id: str
    organization_id: str
    website_id: str
    created_by_id: str | None
    start_url: str
    config: dict
    status: str
    progress: int
    started_at: str | None
    finished_at: str | None
    failure_reason: str | None
    pages_collected: int
    pages_failed: int
    execution_mode: str | None


class AuditPageResponse(BaseModel):
    id: str
    url: str
    title: str | None
    status_code: int | None
    load_time_ms: int | None
    depth: int
    order_index: int
    status: str
    error: str | None
    collected_at: str | None


class AuditEvidenceResponse(BaseModel):
    id: str
    audit_page_id: str | None
    kind: str
    stored_filename: str
    content_type: str
    size_bytes: int


class AuditReportResponse(BaseModel):
    """The audit report: the job, its summary counts, and its pages.

    Detection findings ARE part of this report since Phase 6:
    ``summary["findings"]`` holds the real per-category / per-status
    / per-severity counts from the findings table (zeroes when no
    rule matched), and ``summary["detection_runs"]`` counts the
    detection runs for this audit.
    """

    job: AuditJobResponse
    summary: dict
    pages: list[AuditPageResponse]
    evidences: list[AuditEvidenceResponse]
