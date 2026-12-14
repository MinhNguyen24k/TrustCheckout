"""Reports API — Phase 11, Workflow 10.

- POST /organizations/{org_id}/reports — generate a report from
  real stored / computed data and store the snapshot (201).
  Requires ``report.generate`` (Owner / Admin / Analyst).
- GET  /organizations/{org_id}/reports — list reports, newest
  first, filtered by ``report_type`` / ``website_id``.
- GET  /organizations/{org_id}/reports/{report_id} — one stored
  report, with its snapshot content.
- DELETE /organizations/{org_id}/reports/{report_id} — permanently
  delete one stored report (batch 26.87). Requires
  ``report.delete`` (Owner / Admin only); the deletion is
  activity-logged.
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
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.deps import require_permission
from app.models.identity import User
from app.models.reports import Report, ReportType
from app.schemas.pagination import page_params, paginate
from app.schemas.reports import (
    GenerateReportRequest,
    ReportListResponse,
    ReportResponse,
)
from app.services import pdf_export, report_service, settings_service

router = APIRouter(prefix="/organizations/{org_id}/reports", tags=["reports"])


async def _responses(
    db: AsyncSession, reports: list[Report], *, include_content: bool = True
) -> list[ReportResponse]:
    """Report responses with the generator's name/email resolved, so
    the UI never has to show a raw user UUID (batch 26.17)."""
    user_ids = {r.generated_by_id for r in reports if r.generated_by_id}
    users: dict[uuid.UUID, User] = {}
    if user_ids:
        rows = (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()
        users = {user.id: user for user in rows}
    out = []
    for report in reports:
        user = users.get(report.generated_by_id) if report.generated_by_id else None
        out.append(
            ReportResponse(
                **report_service.report_response(
                    report,
                    include_content=include_content,
                    generated_by_name=user.name if user else None,
                    generated_by_email=user.email if user else None,
                )
            )
        )
    return out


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
        audience=body.audience,
    )
    await db.commit()
    return (await _responses(db, [report]))[0]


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
        await _responses(db, reports, include_content=False),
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
    return (await _responses(db, [report]))[0]


@router.delete("/{report_id}", status_code=204)
async def delete_report(
    org_id: uuid.UUID,
    report_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("report.delete"))],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    org, member = org_and_member
    await report_service.delete_report(db, org.id, report_id, member.user_id)
    return Response(status_code=204)


@router.get("/{report_id}/export")
async def export_report(
    org_id: uuid.UUID,
    report_id: uuid.UUID,
    org_and_member: Annotated[tuple, Depends(require_permission("report.read"))],
    db: Annotated[AsyncSession, Depends(get_db)],
    format: Annotated[str, Query()] = "json",
    audience: Annotated[str | None, Query()] = None,
):
    org, _ = org_and_member
    report = await report_service.get_report(db, org.id, report_id)
    if format == "json":
        return report_service.report_response(report)
    if format == "csv":
        org_settings = await settings_service.get_settings_row(db, org.id)
        language = (
            org_settings.default_language
            if org_settings is not None
            and org_settings.default_language in settings_service.LANGUAGES
            else settings_service.DEFAULTS["default_language"]
        )
        filename, text = report_service.build_csv(report, audience=audience, language=language)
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
        timezone = (
            org_settings.timezone
            if org_settings is not None and org_settings.timezone
            else settings_service.DEFAULTS["timezone"]
        )
        filename, pdf_bytes = pdf_export.build_pdf(
            report, language=language, timezone=timezone, audience=audience
        )
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    raise HTTPException(status_code=422, detail="format must be json, csv or pdf")
