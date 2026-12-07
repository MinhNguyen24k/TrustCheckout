"""Wire the TrustCheckout tool / resource / prompt handlers into the
official MCP Python SDK server (``mcp.server.mcpserver.MCPServer``,
mcp 2.x).

The thin wrappers here do only two things: build the authenticated
:class:`McpContext` for the call (stdio startup token or the HTTP
request token) and forward the arguments to the handlers in
``tools.py`` / ``resources.py`` / ``prompts.py``. All business logic
and authorization lives in the handlers.

Error mapping: the handlers raise :class:`McpError` (stable code +
message). The SDK turns any *other* exception into a generic
``Error executing tool …`` crash result that hides the message, so
the helpers below convert ``McpError`` into the SDK's deliberate
error types (``ToolError`` / ``ResourceError``) — the client then
receives an ``is_error`` result reading e.g.
``[not_found] Organization not found``. The detailed log line is
still written by the handler's ``ToolTimer``.
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError, ToolError

from . import prompts as prompt_handlers
from . import resources as resource_handlers
from . import tools as tool_handlers
from .context import McpContext, McpEnvironment, McpError, build_context

SERVER_INSTRUCTIONS = (
    "TrustCheckout — E-Commerce Trust & Checkout Intelligence Platform. "
    "All tools read real data from the TrustCheckout backend for the "
    "organizations the authenticated user belongs to. Tools are "
    "read-only except create_audit_job, which starts a crawl of the "
    "caller's own website and requires explicit confirm=true. "
    "A dark-pattern finding is an automated signal, not proof of "
    "manipulation or a legal violation; TRS/BPS scores are proposed "
    "academic models, not legal standards."
)


async def _tool_call(env: McpEnvironment, handler, **kwargs):
    try:
        ctx: McpContext = await build_context(env)
        return await handler(ctx, **kwargs)
    except McpError as exc:
        raise ToolError(f"[{exc.code}] {exc.message}") from exc


async def _resource_call(env: McpEnvironment, handler, **kwargs):
    try:
        ctx: McpContext = await build_context(env)
        return await handler(ctx, **kwargs)
    except McpError as exc:
        raise ResourceError(f"[{exc.code}] {exc.message}") from exc


async def _prompt_call(env: McpEnvironment, handler, **kwargs):
    # No PromptError exists in the SDK; a ToolError here surfaces as
    # a plain error to the client, which is what matters.
    try:
        ctx: McpContext = await build_context(env)
        return await handler(ctx, **kwargs)
    except McpError as exc:
        raise ToolError(f"[{exc.code}] {exc.message}") from exc


def build_server(env: McpEnvironment) -> MCPServer:
    server = MCPServer(
        name="trustcheckout",
        title="TrustCheckout MCP Server",
        description=(
            "AI tools, resources and prompts over the TrustCheckout "
            "backend. Read-only by default; one explicitly approved "
            "write tool (create_audit_job)."
        ),
        instructions=SERVER_INSTRUCTIONS,
        version="0.12.0",
    )

    # -- tools ---------------------------------------------------------
    @server.tool()
    async def list_organizations(page: int = 1, page_size: int = 20) -> dict:
        """List the organizations the authenticated user belongs to."""
        return await _tool_call(
            env, tool_handlers.list_organizations, page=page, page_size=page_size
        )

    @server.tool()
    async def get_organization_overview(organization_id: str) -> dict:
        """Business overview for one organization (websites, members, module counts)."""
        return await _tool_call(
            env,
            tool_handlers.get_organization_overview,
            organization_id=organization_id,
        )

    @server.tool()
    async def list_websites(
        organization_id: str,
        status: str | None = None,
        query: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        """List websites in an organization, optionally filtered by verification status."""
        return await _tool_call(
            env,
            tool_handlers.list_websites,
            organization_id=organization_id,
            status=status,
            query=query,
            page=page,
            page_size=page_size,
        )

    @server.tool()
    async def get_website_details(organization_id: str, website_id: str) -> dict:
        """One website with verification, counts and the latest risk assessment."""
        return await _tool_call(
            env,
            tool_handlers.get_website_details,
            organization_id=organization_id,
            website_id=website_id,
        )

    @server.tool()
    async def list_audit_jobs(
        organization_id: str,
        website_id: str,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        """List audit jobs for a website."""
        return await _tool_call(
            env,
            tool_handlers.list_audit_jobs,
            organization_id=organization_id,
            website_id=website_id,
            status=status,
            page=page,
            page_size=page_size,
        )

    @server.tool()
    async def get_audit_status(
        organization_id: str, audit_id: str, website_id: str | None = None
    ) -> dict:
        """Status and progress of one audit job."""
        return await _tool_call(
            env,
            tool_handlers.get_audit_status,
            organization_id=organization_id,
            audit_id=audit_id,
            website_id=website_id,
        )

    @server.tool()
    async def list_dark_pattern_findings(
        organization_id: str,
        website_id: str | None = None,
        audit_job_id: str | None = None,
        category: str | None = None,
        severity: str | None = None,
        status: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        """List dark-pattern findings, optionally filtered by website,
        audit, category, severity or review status."""
        return await _tool_call(
            env,
            tool_handlers.list_dark_pattern_findings,
            organization_id=organization_id,
            website_id=website_id,
            audit_job_id=audit_job_id,
            category=category,
            severity=severity,
            status=status,
            page=page,
            page_size=page_size,
        )

    @server.tool()
    async def get_finding_evidence(organization_id: str, finding_id: str) -> dict:
        """One finding with its stored HTML evidence (first 2000 characters)."""
        return await _tool_call(
            env,
            tool_handlers.get_finding_evidence,
            organization_id=organization_id,
            finding_id=finding_id,
        )

    @server.tool()
    async def get_customer_journey_summary(
        organization_id: str,
        website_id: str,
        dataset_id: str | None = None,
        start: str | None = None,
        end: str | None = None,
        session_timeout_minutes: int | None = None,
    ) -> dict:
        """Checkout funnel, drop-off and session durations for a website."""
        return await _tool_call(
            env,
            tool_handlers.get_customer_journey_summary,
            organization_id=organization_id,
            website_id=website_id,
            dataset_id=dataset_id,
            start=start,
            end=end,
            session_timeout_minutes=session_timeout_minutes,
        )

    @server.tool()
    async def get_process_mining_summary(
        organization_id: str,
        website_id: str,
        dataset_id: str | None = None,
        start: str | None = None,
        end: str | None = None,
        session_timeout_minutes: int | None = None,
    ) -> dict:
        """Process mining for a website: directly-follows graph,
        variants, bottlenecks, conformance."""
        return await _tool_call(
            env,
            tool_handlers.get_process_mining_summary,
            organization_id=organization_id,
            website_id=website_id,
            dataset_id=dataset_id,
            start=start,
            end=end,
            session_timeout_minutes=session_timeout_minutes,
        )

    @server.tool()
    async def get_risk_assessment(organization_id: str, website_id: str) -> dict:
        """Latest Transparency Risk Score (TRS) assessment for a website."""
        return await _tool_call(
            env,
            tool_handlers.get_risk_assessment,
            organization_id=organization_id,
            website_id=website_id,
        )

    @server.tool()
    async def list_recommendations(
        organization_id: str,
        website_id: str,
        status: str | None = None,
        priority: str | None = None,
        source_type: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        """Recommendations for a website, highest BPS first."""
        return await _tool_call(
            env,
            tool_handlers.list_recommendations,
            organization_id=organization_id,
            website_id=website_id,
            status=status,
            priority=priority,
            source_type=source_type,
            page=page,
            page_size=page_size,
        )

    @server.tool()
    async def list_reports(
        organization_id: str,
        website_id: str | None = None,
        report_type: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict:
        """Stored reports for an organization (snapshots, content not included)."""
        return await _tool_call(
            env,
            tool_handlers.list_reports,
            organization_id=organization_id,
            website_id=website_id,
            report_type=report_type,
            page=page,
            page_size=page_size,
        )

    @server.tool()
    async def create_audit_job(
        organization_id: str,
        website_id: str,
        confirm: bool = False,
        start_url: str | None = None,
        max_pages: int | None = None,
        max_depth: int | None = None,
        capture_screenshots: bool = False,
    ) -> dict:
        """Start an audit crawl of a registered website. Requires
        confirm=true (explicit human approval) and the audit.create
        permission. Any registered, non-archived website may be
        audited — own site or competitor's; ownership verification
        is optional, never a prerequisite."""
        return await _tool_call(
            env,
            tool_handlers.create_audit_job,
            organization_id=organization_id,
            website_id=website_id,
            confirm=confirm,
            start_url=start_url,
            max_pages=max_pages,
            max_depth=max_depth,
            capture_screenshots=capture_screenshots,
        )

    # -- resources -----------------------------------------------------
    @server.resource(
        "trustcheckout://organizations/{organization_id}/overview",
        mime_type="application/json",
    )
    async def overview_resource(organization_id: str) -> str:
        return await _resource_call(
            env, resource_handlers.read_overview, organization_id=organization_id
        )

    @server.resource(
        "trustcheckout://organizations/{organization_id}/websites/{website_id}",
        mime_type="application/json",
    )
    async def website_resource(organization_id: str, website_id: str) -> str:
        return await _resource_call(
            env,
            resource_handlers.read_website,
            organization_id=organization_id,
            website_id=website_id,
        )

    @server.resource(
        "trustcheckout://organizations/{organization_id}/websites/{website_id}/risk/latest",
        mime_type="application/json",
    )
    async def latest_risk_resource(organization_id: str, website_id: str) -> str:
        return await _resource_call(
            env,
            resource_handlers.read_latest_risk,
            organization_id=organization_id,
            website_id=website_id,
        )

    @server.resource(
        "trustcheckout://organizations/{organization_id}/audits/{audit_id}/report",
        mime_type="application/json",
    )
    async def audit_report_resource(organization_id: str, audit_id: str) -> str:
        return await _resource_call(
            env,
            resource_handlers.read_audit_report,
            organization_id=organization_id,
            audit_id=audit_id,
        )

    @server.resource(
        "trustcheckout://organizations/{organization_id}/reports/{report_id}",
        mime_type="application/json",
    )
    async def report_resource(organization_id: str, report_id: str) -> str:
        return await _resource_call(
            env,
            resource_handlers.read_report,
            organization_id=organization_id,
            report_id=report_id,
        )

    # -- prompts -------------------------------------------------------
    @server.prompt()
    async def explain_website_audit(
        organization_id: str, website_id: str, audit_id: str | None = None
    ) -> str:
        """Explain a website audit: what was scanned and what was found."""
        return await _prompt_call(
            env,
            prompt_handlers.explain_website_audit,
            organization_id=organization_id,
            website_id=website_id,
            audit_id=audit_id,
        )

    @server.prompt()
    async def summarize_checkout_abandonment(organization_id: str, website_id: str) -> str:
        """Summarize checkout abandonment from the real funnel and process mining."""
        return await _prompt_call(
            env,
            prompt_handlers.summarize_checkout_abandonment,
            organization_id=organization_id,
            website_id=website_id,
        )

    @server.prompt()
    async def explain_dark_pattern_finding(organization_id: str, finding_id: str) -> str:
        """Explain one dark-pattern finding with its stored evidence."""
        return await _prompt_call(
            env,
            prompt_handlers.explain_dark_pattern_finding,
            organization_id=organization_id,
            finding_id=finding_id,
        )

    @server.prompt()
    async def prioritize_recommendations(organization_id: str, website_id: str) -> str:
        """Prioritise the open recommendations for a website by BPS."""
        return await _prompt_call(
            env,
            prompt_handlers.prioritize_recommendations,
            organization_id=organization_id,
            website_id=website_id,
        )

    return server
