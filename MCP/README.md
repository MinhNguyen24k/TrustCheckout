# TrustCheckout MCP Server — Phase 12

An MCP server over the real TrustCheckout backend, using the official
MCP Python SDK (`mcp==2.3.0`, `MCPServer` — the v2 API; `FastMCP`
was renamed in mcp 2.x). It exposes **14 tools, 5 resources and 4
prompts**. It is an optional add-on: the REST API and the web app
work fully when this server is not running.

See `docs/phase12/DECISIONS.md` for the SDK choice, transport and
auth decisions, and the root `README.md` ("What Phase 12 adds") for
the full tool / resource / prompt list.

## Auth

The caller authenticates with a TrustCheckout **access JWT** — the
same token the REST API issues on login. There is no anonymous mode
and no separate MCP credential store, so logging out revokes MCP
access too. Every tool then checks organization membership (a
non-member gets `not_found`, exactly like the REST API), and the one
write tool additionally needs the `audit.create` role permission
**and** an explicit `confirm=true` argument.

## Run

```bash
# from the repository root, with the Backend venv active
cd Backend && pip install -e ".[dev]" && cd ..
pip install -e MCP

# 1. log in to the API and copy the tc_access cookie value
# 2. stdio transport (for Claude Desktop, Cursor, etc.)
MCP_ACCESS_TOKEN=<access JWT> \
DATABASE_URL="sqlite+aiosqlite:////tmp/trustcheckout.db" \
  python -m server.main --transport stdio
# (run from MCP/ so `server` is importable)

# streamable HTTP — one token per request instead of a startup token:
DATABASE_URL="postgresql+psycopg_async://trustcheckout:trustcheckout@localhost:5432/trustcheckout" \
  python -m server.main --transport streamable-http --port 8001
# curl it with:  -H "Authorization: Bearer <access JWT>"
```

Claude Desktop config (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "trustcheckout": {
      "command": "python",
      "args": ["-m", "server.main", "--transport", "stdio"],
      "cwd": "/path/to/TrustCheckout/MCP",
      "env": {
        "MCP_ACCESS_TOKEN": "<access JWT>",
        "DATABASE_URL": "postgresql+psycopg_async://trustcheckout:trustcheckout@localhost:5432/trustcheckout"
      }
    }
  }
}
```

## Tools (13 read + 1 gated write)

`list_organizations`, `get_organization_overview`, `list_websites`,
`get_website_details`, `list_audit_jobs`, `get_audit_status`,
`list_dark_pattern_findings`, `get_finding_evidence`,
`get_customer_journey_summary`, `get_process_mining_summary`,
`get_risk_assessment`, `list_recommendations`, `list_reports`,
`create_audit_job` (requires `confirm=true`).

## Resources

`trustcheckout://organizations/{org_id}/overview`,
`.../websites/{website_id}`,
`.../websites/{website_id}/risk/latest`,
`.../audits/{audit_id}/report`,
`.../reports/{report_id}`.

## Prompts

`explain_website_audit`, `summarize_checkout_abandonment`,
`explain_dark_pattern_finding`, `prioritize_recommendations`.

## Tests

```bash
cd MCP
pip install -e ".[dev]"   # also needs the Backend test deps
python -m pytest -q
ruff check server tests
```

Tests use the same throwaway-SQLite-per-test setup as the Backend
suite (see `tests/conftest.py`) and reuse the Phase 9/10 fixture
(10 findings over 4 pages, 30 events / 10 sessions). The protocol
tests exercise the real MCP wire protocol: an in-process stdio
client session and a live streamable-HTTP server with a Bearer
token.
