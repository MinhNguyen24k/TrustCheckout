"""MCP wire-protocol tests — Phase 12.

These exercise the real MCP protocol, not just the handlers:
- a stdio client session against the actual server subprocess
  (``python -m server.main --transport stdio``), and
- a streamable-HTTP client against a live uvicorn server with a
  Bearer token (and the no-token rejection).

The server subprocess / HTTP server point at the same throwaway
SQLite file the ``seed`` fixture built, so the values asserted here
are the same real fixture values as in ``test_mcp.py``.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import threading
from pathlib import Path

import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from mcp.client.streamable_http import streamable_http_client

REPO_ROOT = Path(__file__).resolve().parents[2]
MCP_DIR = REPO_ROOT / "MCP"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _server_env(seed) -> dict:
    env = dict(os.environ)
    env["DATABASE_URL"] = f"sqlite+aiosqlite:///{seed['db_file']}"
    env["SECRET_KEY"] = "test-only-not-a-real-secret-key-32b"
    env["DEV_EXPOSE_VERIFICATION_TOKEN"] = "true"
    env["STORAGE_PATH"] = os.environ["STORAGE_PATH"]
    return env


def _text_content(result) -> str:
    assert result.content, result
    return "".join(part.text for part in result.content if hasattr(part, "text"))


async def test_stdio_end_to_end(seed):
    env = _server_env(seed)
    env["MCP_ACCESS_TOKEN"] = seed["token"]
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "server.main", "--transport", "stdio"],
        env=env,
        cwd=str(MCP_DIR),
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            names = {tool.name for tool in tools.tools}
            assert "get_organization_overview" in names
            assert "list_dark_pattern_findings" in names
            assert "get_risk_assessment" in names
            assert "create_audit_job" in names
            assert len(names) == 14

            result = await session.call_tool(
                "get_organization_overview",
                {"organization_id": seed["org"]["id"]},
            )
            assert result.is_error is False, result
            overview = json.loads(_text_content(result))
            assert overview["websites"]["total"] == 1
            assert overview["modules"]["dark_patterns"]["count"] == 10

            result = await session.call_tool(
                "list_dark_pattern_findings",
                {"organization_id": seed["org"]["id"], "category": "scarcity"},
            )
            assert result.is_error is False, result
            findings = json.loads(_text_content(result))
            assert findings["total"] == 2  # SC-01, SC-03 (SC-02 is now UR-01)

            result = await session.call_tool(
                "get_risk_assessment",
                {
                    "organization_id": seed["org"]["id"],
                    "website_id": seed["website"]["id"],
                },
            )
            assert result.is_error is False, result
            risk = json.loads(_text_content(result))
            assert risk["latest"]["band"] == "high"

            # A tool call for an org the user does not belong to is an
            # MCP tool error, not a crash of the session.
            result = await session.call_tool(
                "get_organization_overview",
                {"organization_id": "00000000-0000-0000-0000-000000000000"},
            )
            assert result.is_error is True
            assert "not found" in _text_content(result).lower()

            resource = await session.read_resource(
                f"trustcheckout://organizations/{seed['org']['id']}/overview"
            )
            assert "shop.example.com" in resource.contents[0].text

            prompt = await session.get_prompt(
                "summarize_checkout_abandonment",
                {
                    "organization_id": seed["org"]["id"],
                    "website_id": seed["website"]["id"],
                },
            )
            text = prompt.messages[0].content.text
            assert "Added to Cart" in text
            assert "0.2" in text


async def test_stdio_bad_token_refuses_to_start(seed):
    # A bad startup token fails fast at server start (before any
    # tool call), so the client cannot even complete initialize().
    env = _server_env(seed)
    env["MCP_ACCESS_TOKEN"] = "not-a-real-token"
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "server.main", "--transport", "stdio"],
        env=env,
        cwd=str(MCP_DIR),
    )
    with pytest.raises(Exception):
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()


async def test_streamable_http_with_and_without_bearer_token(seed):
    from app.core.config import get_settings

    import server.main as server_main
    from server.context import McpEnvironment

    port = _free_port()
    env = McpEnvironment(
        settings=get_settings(),
        session_factory=seed["factory"],
        startup_token=None,  # HTTP must use the per-request token
    )
    app = server_main._http_app(env)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        import time

        for _ in range(100):
            if server.started:
                break
            time.sleep(0.1)
        assert server.started, "uvicorn did not start"

        url = f"http://127.0.0.1:{port}/mcp"
        headers = {"Authorization": f"Bearer {seed['token']}"}
        import httpx

        # trust_env=False: this VM's environment carries proxy variables
        # whose no_proxy list (bracketed IPv6, "[::1]") this httpx
        # version cannot parse as URL patterns; the test server is
        # local anyway. The client is owned by this test, so it is
        # opened (and closed) here — passing a never-closed client
        # into streamable_http_client leaks its transports and
        # pytest reports ResourceWarning: unclosed transport.
        async with httpx.AsyncClient(headers=headers, trust_env=False) as http_client:
            async with streamable_http_client(
                url,
                http_client=http_client,
            ) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    result = await session.call_tool(
                        "get_customer_journey_summary",
                        {
                            "organization_id": seed["org"]["id"],
                            "website_id": seed["website"]["id"],
                        },
                    )
                    assert result.is_error is False, result
                    journey = json.loads(_text_content(result))
                    assert [s["sessions_reached"] for s in journey["funnel"]] == [
                        10,
                        7,
                        5,
                        3,
                        2,
                    ]

        # No Bearer token: the call is rejected, the session still works.
        async with streamable_http_client(url) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool("list_organizations", {})
                assert result.is_error is True
    finally:
        server.should_exit = True
        thread.join(timeout=10)
