"""MCP stub tests (Phase 1).

The stub does nothing business-related, so these tests only assert
its identity and exit behaviour. Real tool tests are added in Phase 12,
including cross-tenant and unauthorised-call tests.
"""

from server.main import SERVER_NAME, SERVER_VERSION, main


def test_server_identity() -> None:
    assert SERVER_NAME == "trustcheckout-mcp-server"
    assert SERVER_VERSION == "0.1.0-skeleton"


def test_main_without_args_exits_zero(capsys) -> None:
    assert main([]) == 0
    assert "skeleton stub" in capsys.readouterr().out


def test_main_version_flag(capsys) -> None:
    assert main(["--version"]) == 0
    assert SERVER_VERSION in capsys.readouterr().out
