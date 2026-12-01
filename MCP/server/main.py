"""TrustCheckout MCP Server (Phase 1 skeleton — stub only).

This module deliberately does nothing business-related. It exists so
the MCP/ folder structure is in place and so the server can be
started and answered with its own identity. Real tools, resources
and prompts are added in Phase 12, once the Backend API and the
permission model are stable.

Rules the real server must follow (Phase 0, Section I):
- It is OPTIONAL. The SaaS must work fully when this server is off.
- It never bypasses the Backend service layer or its auth/RBAC/
  tenant-scoping checks.
- Read-only by default; write tools need explicit user approval.
- It never marks a payment as paid, grants an entitlement, or
  changes a subscription — only verified provider events (or an
  approved administrative reconciliation) can do that.
- It never exposes arbitrary database queries, shell execution,
  passwords, tokens or provider secrets.
"""

from __future__ import annotations

import argparse
import sys

SERVER_NAME = "trustcheckout-mcp-server"
SERVER_VERSION = "0.1.0-skeleton"


def main(argv: list[str] | None = None) -> int:
    """Entry point. Prints identity and exits; no server is started."""
    parser = argparse.ArgumentParser(
        prog="trustcheckout-mcp",
        description="TrustCheckout MCP Server — Phase 1 skeleton (stub).",
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Print the server name and version, then exit.",
    )
    args = parser.parse_args(argv)

    if args.version:
        print(f"{SERVER_NAME} {SERVER_VERSION}")
        return 0

    print(
        f"{SERVER_NAME} {SERVER_VERSION} — skeleton stub.\n"
        "No tools, resources or prompts are implemented yet.\n"
        "MCP integration is Phase 12. The TrustCheckout SaaS works\n"
        "without this server; it is optional by design.\n"
        "Run with --version to print the server identity."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
