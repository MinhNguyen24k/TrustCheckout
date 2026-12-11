"""Config tests — production guardrails from the Phase 0 security rules."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.config import Settings


def _env_example_cors_origins(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("CORS_ORIGINS="):
            return line.split("=", 1)[1].strip()
    raise AssertionError(f"CORS_ORIGINS not found in {path}")


def test_cors_origins_parses_from_json_env_value(monkeypatch):
    # Regression: the shipped .env.example used to list origins
    # comma-separated, which pydantic-settings rejects with
    # "error parsing value for field cors_origins" at startup.
    monkeypatch.setenv("CORS_ORIGINS", '["http://localhost:5173","http://localhost:3000"]')
    settings = Settings(env="dev")
    assert settings.cors_origins == ["http://localhost:5173", "http://localhost:3000"]


def test_shipped_env_examples_have_parseable_cors_origins():
    # Both templates are copied to .env by hand; a bad value here
    # breaks every first run, so guard the files themselves.
    backend_dir = Path(__file__).resolve().parents[1]
    for example in (backend_dir / ".env.example", backend_dir.parent / ".env.example"):
        value = _env_example_cors_origins(example)
        parsed = json.loads(value)
        assert isinstance(parsed, list) and parsed, example
        assert all(origin.startswith("http://localhost:") for origin in parsed)


def test_dev_defaults_are_safe_to_start():
    settings = Settings(env="dev")
    assert settings.app_name == "TrustCheckout API"
    # conftest sets DATABASE_URL to an in-memory SQLite URL for tests;
    # in a plain checkout the default is the PostgreSQL URL.
    assert settings.database_url.startswith(("postgresql+psycopg_async://", "sqlite+aiosqlite://"))
    # Batch 26.73: Redis is optional (audit-worker queue only), so a
    # plain checkout may leave it blank; a local .env may still set it.
    assert settings.redis_url == "" or settings.redis_url.startswith("redis://")
    assert Settings(env="dev", redis_url="  ").redis_url == ""


def test_production_requires_a_real_secret_key():
    with pytest.raises(ValueError, match="SECRET_KEY"):
        Settings(env="prod", secret_key="dev-only-change-me-before-production")


def test_production_forbids_wildcard_cors():
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        Settings(env="prod", secret_key="a-real-secret-key-for-tests-only", cors_origins=["*"])


def test_production_accepts_explicit_origins():
    settings = Settings(
        env="prod",
        secret_key="a-real-secret-key-for-tests-only",
        cors_origins=["https://app.trustcheckout.example"],
        # The test environment sets DEV_EXPOSE_VERIFICATION_TOKEN=true
        # globally (conftest); prod rejects the dev hook, so it must
        # be off explicitly here.
        dev_expose_verification_token=False,
    )
    assert settings.env == "prod"


def test_render_style_postgres_url_gets_async_driver():
    # Regression (deploy prep 2026-12-03): Render hands out the Postgres
    # connection string as bare ``postgres://`` with no driver, but the
    # async engine and Alembic need ``postgresql+psycopg_async://``.
    # The setting normalises it so the Render URL works verbatim.
    settings = Settings(database_url="postgres://user:pass@host:5432/db")
    assert settings.database_url == "postgresql+psycopg_async://user:pass@host:5432/db"


def test_bare_postgresql_url_gets_async_driver():
    settings = Settings(database_url="postgresql://user:pass@host:5432/db")
    assert settings.database_url == "postgresql+psycopg_async://user:pass@host:5432/db"


def test_qualified_database_urls_pass_through_unchanged():
    # SQLite (tests/local dev) and already-qualified Postgres URLs
    # must not be rewritten.
    assert (
        Settings(database_url="sqlite+aiosqlite:///./trustcheckout.db").database_url
        == "sqlite+aiosqlite:///./trustcheckout.db"
    )
    assert (
        Settings(database_url="postgresql+psycopg_async://user:pass@host:5432/db").database_url
        == "postgresql+psycopg_async://user:pass@host:5432/db"
    )
