"""MCP tool handlers — Phase 12.

Every handler is a plain async function taking an :class:`McpContext`
and keyword arguments, returning JSON-serialisable dicts. They call
the Backend service layer directly — never raw SQL, never the API
routers — so the MCP surface enforces exactly the same business
rules and authorization as the REST API.

Read-only by default: 13 of the 14 tools only read data the caller
is a member of. The single write tool, ``create_audit_job``, needs
both the ``audit.create`` role permission **and** an explicit
``confirm=true`` argument (the MCP client's human approval), and it
goes through the same ``create_audit`` + ``dispatch_audit_job`` path
as ``POST /audits`` — including the SSRF-hardened crawl. Since
2026-12-05 (Alan's decision) ownership verification is NOT required
to audit: any registered, non-archived website may be crawled, own
site or competitor's; verification is an optional ownership proof
only.
"""

from __future__ import annotations

import functools
import uuid
from datetime import datetime
from pathlib import Path

from app.models.audit import AuditJobStatus
from app.models.findings import FindingStatus, PatternCategory, Severity
from app.models.recommendations import RecommendationSource, RecommendationStatus
from app.models.reports import ReportType
from app.models.website import WebsiteStatus
from app.services import (
    audit_dispatch,
    audit_service,
    detection_service,
    journey_service,
    organization_service,
    overview_service,
    process_mining_service,
    recommendation_service,
    report_service,
    risk_service,
    website_service,
)
from app.services.organization_service import organization_response
from fastapi import HTTPException

from .context import McpContext, McpError, ToolTimer, http_error_to_mcp

EVIDENCE_EXCERPT_CHARS = 2000


# ---------------------------------------------------------------------------
# Argument parsing — invalid input is a validation error, never a crash.
# ---------------------------------------------------------------------------


def _uuid(value: str, field: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError) as exc:
        raise McpError("validation", f"{field} must be a UUID, got {value!r}", status=422) from exc


def _page(page: int, page_size: int) -> tuple[int, int]:
    if not isinstance(page, int) or page < 1:
        raise McpError("validation", "page must be an integer >= 1", status=422)
    if not isinstance(page_size, int) or page_size < 1 or page_size > 100:
        raise McpError("validation", "page_size must be an integer between 1 and 100", status=422)
    return page, page_size


def _enum(value: str | None, enum_cls, field: str):
    if value is None:
        return None
    try:
        return enum_cls(value)
    except ValueError as exc:
        choices = ", ".join(sorted(member.value for member in enum_cls))
        raise McpError("validation", f"{field} must be one of: {choices}", status=422) from exc


def _datetime(value: str | None, field: str) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError as exc:
        raise McpError(
            "validation", f"{field} must be an ISO 8601 datetime, got {value!r}", status=422
        ) from exc
    return parsed


def _timeout(value: int | None, field: str) -> int | None:
    if value is None:
        return None
    if not isinstance(value, int) or value < 1 or value > 1440:
        raise McpError("validation", f"{field} must be an integer between 1 and 1440", status=422)
    return value


def _tool(name: str):
    """Wrap a handler: map Backend HTTP errors to McpError and log
    one structured line per execution (success or failure)."""

    def decorator(fn):
        @functools.wraps(fn)
        async def wrapper(ctx: McpContext, **kwargs):
            timer = ToolTimer(
                tool=name,
                user_id=ctx.user.id,
                organization_id=str(kwargs.get("organization_id"))
                if kwargs.get("organization_id")
                else None,
                arguments={k: v for k, v in kwargs.items() if "token" not in k},
            )
            with timer:
                try:
                    return await fn(ctx, **kwargs)
                except McpError:
                    raise
                except HTTPException as exc:
                    raise http_error_to_mcp(exc) from exc

        return wrapper

    return decorator


# ---------------------------------------------------------------------------
# Organizations + overview
# ---------------------------------------------------------------------------


@_tool("list_organizations")
async def list_organizations(ctx: McpContext, *, page: int = 1, page_size: int = 20) -> dict:
    page, page_size = _page(page, page_size)
    async with ctx.session_factory() as db:
        rows, total = await organization_service.list_my_organizations(
            db, ctx.user, page, page_size
        )
        return {
            "organizations": [organization_response(org, role) for org, role in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }


@_tool("get_organization_overview")
async def get_organization_overview(ctx: McpContext, *, organization_id: str) -> dict:
    org_id = _uuid(organization_id, "organization_id")
    async with ctx.session_factory() as db:
        await ctx.require_membership(db, org_id)
        org = await db.get(organization_service.Organization, org_id)
        if org is None:  # pragma: no cover — membership implies the org exists
            raise McpError("not_found", "Organization not found", status=404)
        return await overview_service.get_overview(db, org)


# ---------------------------------------------------------------------------
# Websites
# ---------------------------------------------------------------------------


@_tool("list_websites")
async def list_websites(
    ctx: McpContext,
    *,
    organization_id: str,
    status: str | None = None,
    query: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    org_id = _uuid(organization_id, "organization_id")
    page, page_size = _page(page, page_size)
    status_enum = _enum(status, WebsiteStatus, "status")
    async with ctx.session_factory() as db:
        await ctx.require_membership(db, org_id)
        rows, total = await website_service.list_websites(
            db, org_id, page, page_size, status=status_enum, query=query
        )
        return {
            "websites": [website_service.website_response(w) for w in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }


@_tool("get_website_details")
async def get_website_details(ctx: McpContext, *, organization_id: str, website_id: str) -> dict:
    org_id = _uuid(organization_id, "organization_id")
    site_id = _uuid(website_id, "website_id")
    async with ctx.session_factory() as db:
        await ctx.require_membership(db, org_id)
        website = await website_service.get_website(db, org_id, site_id)
        verification = await website_service.get_latest_verification(db, website)
        _, audits_total = await audit_service.list_audits(db, org_id, site_id, 1, 1)
        _, findings_total = await detection_service.list_findings(
            db, org_id, 1, 1, website_id=site_id
        )
        latest, risk_total = await risk_service.list_assessments(db, org_id, site_id, 1, 1)
        return {
            "website": website_service.website_response(website),
            "verification": (
                {
                    "method": verification.method.value,
                    "attempts": verification.attempts,
                    "last_error": verification.last_error,
                    "verified_at": website.verified_at.isoformat() if website.verified_at else None,
                }
                if verification is not None
                else None
            ),
            "counts": {
                "audit_jobs": audits_total,
                "findings": findings_total,
                "risk_assessments": risk_total,
            },
            "latest_risk": (risk_service.assessment_response(latest[0]) if latest else None),
        }


# ---------------------------------------------------------------------------
# Audits (read + the one gated write)
# ---------------------------------------------------------------------------


@_tool("list_audit_jobs")
async def list_audit_jobs(
    ctx: McpContext,
    *,
    organization_id: str,
    website_id: str,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    org_id = _uuid(organization_id, "organization_id")
    site_id = _uuid(website_id, "website_id")
    page, page_size = _page(page, page_size)
    status_enum = _enum(status, AuditJobStatus, "status")
    async with ctx.session_factory() as db:
        await ctx.require_membership(db, org_id)
        await website_service.get_website(db, org_id, site_id)
        rows, total = await audit_service.list_audits(
            db, org_id, site_id, page, page_size, status=status_enum
        )
        return {
            "audit_jobs": [audit_service.audit_job_response(j) for j in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }


@_tool("get_audit_status")
async def get_audit_status(
    ctx: McpContext, *, organization_id: str, audit_id: str, website_id: str | None = None
) -> dict:
    org_id = _uuid(organization_id, "organization_id")
    job_id = _uuid(audit_id, "audit_id")
    site_id = _uuid(website_id, "website_id") if website_id else None
    async with ctx.session_factory() as db:
        await ctx.require_membership(db, org_id)
        job = await audit_service.get_audit(db, org_id, job_id, website_id=site_id)
        return audit_service.audit_job_response(job)


@_tool("create_audit_job")
async def create_audit_job(
    ctx: McpContext,
    *,
    organization_id: str,
    website_id: str,
    confirm: bool = False,
    start_url: str | None = None,
    max_pages: int | None = None,
    max_depth: int | None = None,
    capture_screenshots: bool = False,
) -> dict:
    """The only write tool. A consequential operation (it starts a
    crawl of a registered website — the caller's own site or a
    competitor's; ownership verification is not required since
    2026-12-05), so it requires BOTH the ``audit.create`` role
    permission AND an explicit ``confirm=true`` from the MCP client
    — the client's human approval. Without confirmation it fails
    with ``approval_required`` and creates nothing."""
    org_id = _uuid(organization_id, "organization_id")
    site_id = _uuid(website_id, "website_id")
    if confirm is not True:
        raise McpError(
            "approval_required",
            "Creating an audit job starts a crawl of the website. "
            "Pass confirm=true to approve this action explicitly.",
            status=403,
        )
    async with ctx.session_factory() as db:
        await ctx.require_permission(db, org_id, "audit.create")
        website = await website_service.get_website(db, org_id, site_id)
        job = await audit_service.create_audit(
            db,
            org_id,
            website,
            ctx.user.id,
            start_url,
            max_pages if max_pages is not None else ctx.settings.audit_max_pages,
            max_depth if max_depth is not None else ctx.settings.audit_max_depth,
            capture_screenshots,
        )
        mode = await audit_dispatch.dispatch_audit_job(db, job, settings=ctx.settings)
        await db.refresh(job)
        return {
            "job": audit_service.audit_job_response(job),
            "execution_mode": mode,
            "note": (
                "Job queued and dispatched the same way as POST /audits. "
                "With Redis up it runs on the RQ worker; without Redis it "
                "runs inline in this process (local-dev fallback)."
            ),
        }


# ---------------------------------------------------------------------------
# Findings + evidence
# ---------------------------------------------------------------------------


@_tool("list_dark_pattern_findings")
async def list_dark_pattern_findings(
    ctx: McpContext,
    *,
    organization_id: str,
    website_id: str | None = None,
    audit_job_id: str | None = None,
    category: str | None = None,
    severity: str | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    org_id = _uuid(organization_id, "organization_id")
    page, page_size = _page(page, page_size)
    site_id = _uuid(website_id, "website_id") if website_id else None
    job_id = _uuid(audit_job_id, "audit_job_id") if audit_job_id else None
    async with ctx.session_factory() as db:
        await ctx.require_membership(db, org_id)
        rows, total = await detection_service.list_findings(
            db,
            org_id,
            page,
            page_size,
            audit_job_id=job_id,
            website_id=site_id,
            category=_enum(category, PatternCategory, "category"),
            severity=_enum(severity, Severity, "severity"),
            status=_enum(status, FindingStatus, "status"),
        )
        items = []
        sources = await detection_service.run_sources_for(
            db, {finding.detection_run_id for finding in rows}
        )
        for finding in rows:
            filename = await detection_service.evidence_filename_for(db, finding)
            items.append(
                detection_service.finding_response(
                    finding, filename, sources.get(finding.detection_run_id, "audit")
                )
            )
        return {"findings": items, "total": total, "page": page, "page_size": page_size}


@_tool("get_finding_evidence")
async def get_finding_evidence(ctx: McpContext, *, organization_id: str, finding_id: str) -> dict:
    org_id = _uuid(organization_id, "organization_id")
    finding_uuid = _uuid(finding_id, "finding_id")
    async with ctx.session_factory() as db:
        await ctx.require_membership(db, org_id)
        finding = await detection_service.get_finding(db, org_id, finding_uuid)
        filename = await detection_service.evidence_filename_for(db, finding)
        evidence = None
        if finding.evidence_id is not None:
            row = await db.get(detection_service.AuditEvidence, finding.evidence_id)
            if row is not None:
                path = Path(ctx.settings.storage_path) / row.stored_filename
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    text = None
                evidence = {
                    "stored_filename": row.stored_filename,
                    "kind": row.kind.value,
                    "content_type": row.content_type,
                    "size_bytes": row.size_bytes,
                    "excerpt": (text[:EVIDENCE_EXCERPT_CHARS] if text is not None else None),
                    "excerpt_truncated": bool(
                        text is not None and len(text) > EVIDENCE_EXCERPT_CHARS
                    ),
                    "file_found": text is not None,
                }
        return {
            "finding": detection_service.finding_response(
                finding,
                filename,
                (await detection_service.run_sources_for(db, {finding.detection_run_id})).get(
                    finding.detection_run_id, "audit"
                ),
            ),
            "evidence": evidence,
            "note": (
                "The excerpt is the first 2000 characters of the stored HTML "
                "snapshot. Read the full file from STORAGE_PATH to reproduce "
                "the detection exactly."
                if evidence is not None and evidence["file_found"]
                else "No stored evidence file is available for this finding."
            ),
        }


# ---------------------------------------------------------------------------
# Journey + process mining
# ---------------------------------------------------------------------------


@_tool("get_customer_journey_summary")
async def get_customer_journey_summary(
    ctx: McpContext,
    *,
    organization_id: str,
    website_id: str,
    dataset_id: str | None = None,
    start: str | None = None,
    end: str | None = None,
    session_timeout_minutes: int | None = None,
) -> dict:
    org_id = _uuid(organization_id, "organization_id")
    site_id = _uuid(website_id, "website_id")
    dataset_uuid = _uuid(dataset_id, "dataset_id") if dataset_id else None
    async with ctx.session_factory() as db:
        await ctx.require_membership(db, org_id)
        return await journey_service.compute_journey(
            db,
            org_id,
            site_id,
            dataset_uuid,
            _datetime(start, "start"),
            _datetime(end, "end"),
            _timeout(session_timeout_minutes, "session_timeout_minutes")
            or ctx.settings.journey_session_timeout_minutes,
        )


@_tool("get_process_mining_summary")
async def get_process_mining_summary(
    ctx: McpContext,
    *,
    organization_id: str,
    website_id: str,
    dataset_id: str | None = None,
    start: str | None = None,
    end: str | None = None,
    session_timeout_minutes: int | None = None,
) -> dict:
    org_id = _uuid(organization_id, "organization_id")
    site_id = _uuid(website_id, "website_id")
    dataset_uuid = _uuid(dataset_id, "dataset_id") if dataset_id else None
    async with ctx.session_factory() as db:
        await ctx.require_membership(db, org_id)
        return await process_mining_service.compute_process_mining(
            db,
            org_id,
            site_id,
            dataset_uuid,
            _datetime(start, "start"),
            _datetime(end, "end"),
            _timeout(session_timeout_minutes, "session_timeout_minutes"),
        )


# ---------------------------------------------------------------------------
# Risk + recommendations + reports
# ---------------------------------------------------------------------------


@_tool("get_risk_assessment")
async def get_risk_assessment(ctx: McpContext, *, organization_id: str, website_id: str) -> dict:
    org_id = _uuid(organization_id, "organization_id")
    site_id = _uuid(website_id, "website_id")
    async with ctx.session_factory() as db:
        await ctx.require_membership(db, org_id)
        await website_service.get_website(db, org_id, site_id)
        rows, total = await risk_service.list_assessments(db, org_id, site_id, 1, 1)
        if not rows:
            raise McpError(
                "not_found",
                "No risk assessment has been computed for this website yet",
                status=404,
            )
        return {
            "latest": risk_service.assessment_response(rows[0]),
            "total_assessments": total,
        }


@_tool("list_recommendations")
async def list_recommendations(
    ctx: McpContext,
    *,
    organization_id: str,
    website_id: str,
    status: str | None = None,
    priority: str | None = None,
    source_type: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    org_id = _uuid(organization_id, "organization_id")
    site_id = _uuid(website_id, "website_id")
    page, page_size = _page(page, page_size)
    async with ctx.session_factory() as db:
        await ctx.require_membership(db, org_id)
        await website_service.get_website(db, org_id, site_id)
        rows, total = await recommendation_service.list_recommendations(
            db,
            org_id,
            site_id,
            page,
            page_size,
            status=_enum(status, RecommendationStatus, "status"),
            priority=priority,
            source_type=_enum(source_type, RecommendationSource, "source_type"),
        )
        return {
            "recommendations": [recommendation_service.recommendation_response(r) for r in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }


@_tool("list_reports")
async def list_reports(
    ctx: McpContext,
    *,
    organization_id: str,
    website_id: str | None = None,
    report_type: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    org_id = _uuid(organization_id, "organization_id")
    page, page_size = _page(page, page_size)
    site_id = _uuid(website_id, "website_id") if website_id else None
    async with ctx.session_factory() as db:
        await ctx.require_membership(db, org_id)
        rows, total = await report_service.list_reports(
            db,
            org_id,
            page,
            page_size,
            report_type=_enum(report_type, ReportType, "report_type"),
            website_id=site_id,
        )
        return {
            "reports": [report_service.report_response(r, include_content=False) for r in rows],
            "total": total,
            "page": page,
            "page_size": page_size,
        }
