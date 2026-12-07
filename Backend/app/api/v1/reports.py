"""Reports API — Phase 11, Workflow 10.

- POST /organizations/{org_id}/reports — generate a report from
  real stored / computed data and store the snapshot (201).
  Requires ``report.generate`` (Owner / Admin / Analyst).
- GET  /organizations/{org_id}/reports — list reports, newest
  first, filtered by ``report_type`` / ``website_id``.
- GET  /organizations/{org_id}/reports/{report_id} — one stored
  report, with its snapshot content.
- GET  /organizations/{org_id}/reports/{report_id}/export — the
  stored snapshot as JSON (``format=json``, the default), CSV
  (``format=csv``) or PDF (``format=pdf``, real reportlab output
  from the same snapshot — see ``app.services.pdf_export``).
  HTML export is not built: it would need a second renderer for
  the same content, so PDF is the only file export besides CSV.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.reports import ReportType
from app.schemas.pagination import page_params, paginate
from app.schemas.reports import (
    GenerateReportRequest,
    ReportListResponse,
    ReportResponse,
)
from app.services import pdf_export, report_service, settings_service

router = APIRouter(prefix="/organizations/{org_id}/reports", tags=["reports"])


@router.post("", response_model=ReportResponse, status_code=201)
async def generate_report(
    body: GenerateReportRequest,
    org_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("report.generate"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, member = org_and_member
    report = await report_service.generate_report(
        db,
        org.id,
        org.name,
        org.slug,
        generated_by_id=member.user_id,
        report_type=body.report_type,
        website_id=body.website_id,
        dataset_id=body.dataset_id,
        audit_job_id=body.audit_job_id,
        detection_run_id=body.detection_run_id,
        start=body.start,
        end=body.end,
        session_timeout_minutes=body.session_timeout_minutes,
    )
    await db.commit()
    return ReportResponse(**report_service.report_response(report))


@router.get("", response_model=ReportListResponse)
async def list_reports(
    org_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("report.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    pagination: Annotated[tuple[int, int], Depends(page_params)] = (1, 20),
    report_type: Annotated[ReportType | None, Query()] = None,
    website_id: Annotated[uuid.UUID | None, Query()] = None,
):
    org, _ = org_and_member
    page, page_size = pagination
    reports, total = await report_service.list_reports(
        db, org.id, page, page_size, report_type, website_id
    )
    return paginate(
        [
            ReportResponse(**report_service.report_response(r, include_content=False))
            for r in reports
        ],
        total,
        page,
        page_size,
    )


@router.get("/{report_id}", response_model=ReportResponse)
async def get_report(
    org_id: uuid.UUID,
    report_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("report.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, _ = org_and_member
    report = await report_service.get_report(db, org.id, report_id)
    return ReportResponse(**report_service.report_response(report))


@router.get("/{report_id}/export")
async def export_report(
    org_id: uuid.UUID,
    report_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("report.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    format: Annotated[str, Query()] = "json",
):
    org, _ = org_and_member
    report = await report_service.get_report(db, org.id, report_id)
    if format == "json":
        return report_service.report_response(report)
    if format == "csv":
        filename, text = report_service.build_csv(report)
        return PlainTextResponse(
            text,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    if format == "pdf":
        # Batch #18: the executive summary renders in the org's
        # default language; with no settings row yet, the platform
        # default (vi) applies. pdf_export itself falls back to EN
        # when the DejaVu font is unavailable.
        org_settings = await settings_service.get_settings_row(db, org.id)
        language = (
            org_settings.default_language
            if org_settings is not None
            and org_settings.default_language in settings_service.LANGUAGES
            else settings_service.DEFAULTS["default_language"]
        )
        filename, pdf_bytes = pdf_export.build_pdf(report, language=language)
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    raise HTTPException(status_code=422, detail="format must be json, csv or pdf")
