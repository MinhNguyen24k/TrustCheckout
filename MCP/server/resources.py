"""MCP resources — Phase 12.

Resources are the same real data the tools return, addressable by
URI so an AI client can read them without calling a tool. Every
resource re-checks organization membership for the authenticated
caller; a non-member gets ``not_found``.

URI scheme: ``trustcheckout://organizations/{org_id}/...``
"""

from __future__ import annotations

import json
import uuid

from app.services import audit_service, report_service, risk_service, website_service
from fastapi import HTTPException

from .context import McpContext, McpError, http_error_to_mcp
from .tools import _uuid, get_organization_overview, get_website_details


async def _membership_and_org(ctx: McpContext, db, org_id: uuid.UUID):
    await ctx.require_membership(db, org_id)


async def read_overview(ctx: McpContext, *, organization_id: str) -> str:
    """trustcheckout://organizations/{org_id}/overview"""
    org_id = _uuid(organization_id, "organization_id")
    async with ctx.session_factory() as db:
        await _membership_and_org(ctx, db, org_id)
        body = await get_organization_overview(ctx, organization_id=organization_id)
        return json.dumps(body, indent=2, ensure_ascii=False)


async def read_website(ctx: McpContext, *, organization_id: str, website_id: str) -> str:
    """trustcheckout://organizations/{org_id}/websites/{website_id}"""
    org_id = _uuid(organization_id, "organization_id")
    site_id = _uuid(website_id, "website_id")
    async with ctx.session_factory() as db:
        await _membership_and_org(ctx, db, org_id)
        await website_service.get_website(db, org_id, site_id)
        body = await get_website_details(
            ctx, organization_id=organization_id, website_id=website_id
        )
        return json.dumps(body, indent=2, ensure_ascii=False)


async def read_latest_risk(ctx: McpContext, *, organization_id: str, website_id: str) -> str:
    """trustcheckout://organizations/{org_id}/websites/{website_id}/risk/latest"""
    org_id = _uuid(organization_id, "organization_id")
    site_id = _uuid(website_id, "website_id")
    async with ctx.session_factory() as db:
        await _membership_and_org(ctx, db, org_id)
        await website_service.get_website(db, org_id, site_id)
        rows, _ = await risk_service.list_assessments(db, org_id, site_id, 1, 1)
        if not rows:
            raise McpError(
                "not_found",
                "No risk assessment has been computed for this website yet",
                status=404,
            )
        return json.dumps(risk_service.assessment_response(rows[0]), indent=2, ensure_ascii=False)


async def read_audit_report(ctx: McpContext, *, organization_id: str, audit_id: str) -> str:
    """trustcheckout://organizations/{org_id}/audits/{audit_id}/report"""
    org_id = _uuid(organization_id, "organization_id")
    job_id = _uuid(audit_id, "audit_id")
    async with ctx.session_factory() as db:
        await _membership_and_org(ctx, db, org_id)
        try:
            report = await audit_service.get_audit_report(db, org_id, job_id)
        except HTTPException as exc:
            raise http_error_to_mcp(exc) from exc
        return report.model_dump_json(indent=2)


async def read_report(ctx: McpContext, *, organization_id: str, report_id: str) -> str:
    """trustcheckout://organizations/{org_id}/reports/{report_id}"""
    org_id = _uuid(organization_id, "organization_id")
    rep_id = _uuid(report_id, "report_id")
    async with ctx.session_factory() as db:
        await _membership_and_org(ctx, db, org_id)
        try:
            report = await report_service.get_report(db, org_id, rep_id)
        except HTTPException as exc:
            raise http_error_to_mcp(exc) from exc
        return json.dumps(
            report_service.report_response(report, include_content=True),
            indent=2,
            ensure_ascii=False,
        )


# URI template → reader, used by mcp_app.py to register resources.
RESOURCE_READERS = {
    "trustcheckout://organizations/{organization_id}/overview": read_overview,
    "trustcheckout://organizations/{organization_id}/websites/{website_id}": read_website,
    "trustcheckout://organizations/{organization_id}/websites/{website_id}/risk/latest": (
        read_latest_risk
    ),
    "trustcheckout://organizations/{organization_id}/audits/{audit_id}/report": (read_audit_report),
    "trustcheckout://organizations/{organization_id}/reports/{report_id}": read_report,
}
