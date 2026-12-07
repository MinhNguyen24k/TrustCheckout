# Phase 12 — MCP Server: decisions

## SDK choice: official MCP Python SDK, v2 API (`mcp==2.3.0`)

The master prompt says to use the official MCP implementation for
Python after verifying the current SDK and API. Verified: the
current SDK is **mcp 2.3.0**. Its v2 API renamed `FastMCP` to
`MCPServer` (`from mcp.server.mcpserver import MCPServer`); the old
`mcp.server.fastmcp` module only raises an error pointing at the
migration guide. Pinning `mcp<2` to keep v1 code was considered and
rejected: v1 is the legacy API, and the v2 API (`MCPServer`,
`.tool()` / `.resource()` / `.prompt()`, `.run_stdio_async()`,
`.run_streamable_http_async()`, `.streamable_http_app()`) was verified
working in this VM, including the in-process `call_tool` /
`read_resource` / `get_prompt` API used by the tests.

No fallback JSON-RPC implementation was needed: the SDK installed
cleanly and the protocol tests exercise it over the real wire
protocol (stdio subprocess + live streamable-HTTP server).

## Transport: stdio (default) + streamable HTTP

- **stdio** is the default: it is what Claude Desktop, Cursor and
  other desktop AI clients speak, and it needs no port.
- **streamable-http** is offered for hosted clients
  (`--transport streamable-http`, default `127.0.0.1:8001`).
  The old SSE transport is not offered: the SDK and the MCP spec
  have moved to streamable HTTP, and supporting two HTTP transports
  would double the auth surface for no user.
- The MCP server never starts the REST API and the API never depends
  on it (master prompt §5.4: MCP is optional). The server imports the
  Backend package and calls its service layer directly — it does not
  HTTP-call its own API.

## Auth: the caller's own access JWT, no separate credential store

- The MCP caller authenticates with a TrustCheckout **access JWT** —
  the same token login issues (`tc_access` cookie / Bearer token).
  It is resolved with the Backend's own `decode_access_token`, so
  logout / logout-all revokes MCP access too, and no separate MCP
  credential store exists to leak or rotate.
- stdio: the token comes from `MCP_ACCESS_TOKEN` at server start
  and is bound to that one user. The server **validates it at
  startup and exits with a clear message on a bad token** instead of
  failing on the first tool call. Tokens expire after 15 minutes by
  default; restart with a fresh token.
- streamable-http: the token comes from the per-request
  `Authorization: Bearer <token>` header, read by a Starlette
  middleware and carried in a context variable. A request without a
  header is unauthenticated. The startup token is deliberately *not*
  used as a fallback for HTTP, so a missing header can never
  silently authenticate as the startup user.
- There is **no anonymous mode**. Every tool / resource / prompt
  then checks organization membership with the Backend's
  `get_membership` (non-members get `not_found`, exactly like the
  REST API), and the write tool additionally checks the role
  permission. MCP never bypasses the service layer.

## Tools: read-only by default, one gated write

13 read tools cover the master prompt's list (`list_websites`,
`get_website_details`, `get_audit_status`,
`list_dark_pattern_findings`, `get_finding_evidence`,
`get_customer_journey_summary`, `get_funnel_metrics` is folded into
the journey summary rather than duplicated, `get_process_mining_summary`,
`get_risk_assessment`, `list_recommendations`, `list_reports`) plus
`list_organizations`, `get_organization_overview`,
`list_audit_jobs`. Every tool calls the real Phase 1–11 service
functions and returns their real data — including empty results
(no risk assessment yet → `not_found`, never a fabricated score).

The single write tool, `create_audit_job`, requires **both** the
`audit.create` role permission **and** an explicit `confirm=true`
argument (the MCP client's human approval). Without confirmation it
fails with `approval_required` and creates nothing. It goes through
the same `create_audit` + `dispatch_audit_job` path as `POST /audits`,
so the verified-website check (409) and the SSRF-hardened crawl
apply unchanged. `create_report_job` from the master prompt's
potential list is **deliberately not exposed**: a report is a
management artefact whose scope a human should choose in the app;
exposing it would duplicate the API without added value.

Tool calls are logged (one structured line per call: tool, user,
org, arguments with secret-looking keys redacted, duration,
outcome). The write tool is additionally recorded in the Phase 11
activity log by `audit_service` (`audit.created`).

## Error mapping: the SDK hides unexpected exception text

The SDK converts a deliberately raised `ToolError` /
`ResourceError` into a `CallToolResult(is_error=True)` whose text
keeps the message, but any other exception becomes a generic
`Error executing tool …` crash result. The handlers raise
`McpError` (stable code + message), and the `mcp_app.py` wrappers
convert it to the SDK's `ToolError` / `ResourceError` as
`[code] message` — e.g. `[not_found] No risk assessment has been
computed for this website yet`. Verified over the wire in the
protocol tests and the manual smoke run. There is no `PromptError`
in the SDK; prompt failures use `ToolError` the same way.

## Resources and prompts

Resources are the same real data under `trustcheckout://`
URIs (overview, website, latest risk, audit report, report
snapshot). Prompts embed the real data verbatim with source IDs
and the same guardrails as the master prompt: findings are signals,
not proof of manipulation or legal violations; TRS/BPS are proposed
academic models; the AI must not invent numbers and must not approve
recommendations or declare a site non-compliant.

## Tests

27 tests in `MCP/mcp_tests/` (24 handler/resource/prompt tests +
3 protocol tests). They reuse the Phase 9/10 fixture (10 findings
over 4 pages, 30 events / 10 sessions, TRS computed, 2 findings
confirmed, 7 recommendations, 1 report) and assert the exact values
it produces — including the BPS difference from the Phase 10
fixture: there, no risk assessment existed, so R was null and the
weight renormalised (PR-01 BPS 72.8571); here an assessment exists,
so R is the real TRS score and PR-01 BPS is 71.4625. The protocol
tests spawn the real server subprocess (stdio) and a live uvicorn
server (streamable HTTP) and drive them with the real MCP client.

The test directory is named `mcp_tests`, not `tests`: the Backend
already has a `tests` namespace package, and a second one on
`sys.path` would shadow `tests.conftest` when the Backend test
helpers are imported.

## Test-environment notes

- The VM's environment carries proxy variables whose `no_proxy`
  list contains bracketed IPv6 (`[::1]`), which this httpx version
  cannot parse as URL patterns. The HTTP protocol test therefore
  builds its `httpx.AsyncClient` with `trust_env=False`; the server
  itself does not use httpx for MCP traffic.
- `mcp_tests/conftest.py` sets the same env defaults as the Backend
  suite before importing the Backend test helpers, and keeps
  `sys.path` order Backend-first so `tests.*` resolves to
  `Backend/tests`.
