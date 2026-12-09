"""Pydantic schemas for Reports (Phase 11, Workflow 10).

A report response carries the stored snapshot (``content``) when a
single report is fetched; list responses omit it (``content`` is
``null`` there) so listing many reports stays small. The export
endpoints return the raw JSON / CSV instead of this schema.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.reports import ReportType


class GenerateReportRequest(BaseModel):
    report_type: ReportType
    # Batch 26.32: management (short) or staff (detailed) report.
    audience: Literal["management", "staff"] = "staff"
    website_id: uuid.UUID | None = None
    dataset_id: uuid.UUID | None = None
    audit_job_id: uuid.UUID | None = None
    # One browser scan (batch #23): a dark_pattern_findings report
    # scoped to this run's findings only. Any other report type
    # with this field is a 422; the website is derived from the run
    # when website_id is not given.
    detection_run_id: uuid.UUID | None = None
    start: datetime | None = None
    end: datetime | None = None
    session_timeout_minutes: int = Field(default=30, ge=1, le=1440)


class ReportResponse(BaseModel):
    id: str
    organization_id: str
    website_id: str | None
    report_type: str
    audience: str = "staff"
    label: str
    status: str
    title: str
    summary: dict
    scope: dict
    generated_by_id: str | None
    generated_by_name: str | None = None
    generated_by_email: str | None = None
    generated_at: str | None
    created_at: str | None
    content: dict | None = None


class ReportListResponse(BaseModel):
    items: list[ReportResponse]
    total: int
    page: int
    page_size: int
    pages: int
