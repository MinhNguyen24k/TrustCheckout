# TrustCheckout MCP Server (Phase 1 skeleton — stub only)

`MCP/server/main.py` prints its identity and exits. No tools,
resources or prompts are implemented, and no MCP SDK dependency is
declared yet — the SDK version/API is verified in Phase 12, when
the server is actually built.

## Why this exists in Phase 1

So the `MCP/` folder structure is in place and the rules for the
real server are written down before any tool is built:

- **Optional.** The TrustCheckout SaaS must work fully when this
  server is off. MCP failure must never break the Backend.
- **Same permissions as the REST API.** Tools call the Backend
  service layer with the same auth, RBAC and tenant scoping.
- **Read-only by default.** Write tools need explicit user approval.
- **Never** marks a payment as paid, grants an entitlement, or
  changes a subscription.
- **Never** exposes arbitrary database queries, shell execution,
  passwords, tokens or provider secrets.

## Run the stub

```bash
cd MCP
python server/main.py
python server/main.py --version
```

## Tests

```bash
pytest
```

## Note

This `MCP/` folder (capital M) is the new TrustCheckout MCP server.
The `mcp_app/` folder already in the repo is OpenReplay's MCP app
(TypeScript) — reference only, do not modify it. The two coexist in
Phase 1; the archive step that resolves this is pending Alan's
review (see `docs/decisions/phase1-coexistence.md`).
