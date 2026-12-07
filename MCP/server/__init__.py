"""TrustCheckout MCP server (Phase 12)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .mcp_app import build_server

__all__ = ["build_server"]


def __getattr__(name: str) -> Any:
    # Lazy re-export (PEP 562): importing the ``server`` package must
    # not import ``app.*`` yet. ``server.main`` inserts ``Backend/``
    # into ``sys.path`` before anything imports ``app``, and the plain
    # ``python -m server.main`` entrypoint relies on that order. An
    # eager import here resolved ``app`` from whatever copy happened
    # to be installed in site-packages (a stale one, without the
    # browser-scan helpers) instead of the checkout's Backend.
    if name == "build_server":
        from .mcp_app import build_server

        return build_server
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
