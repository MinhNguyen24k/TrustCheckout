"""Pytest fixtures (Phase 2).

Overrides ``get_db`` with an in-memory SQLite session and creates
all tables fresh for every test. The production PostgreSQL engine is
never touched. Requires ``pytest``, ``fastapi`` and ``httpx``
(TestClient) — see docs/phase2-local-dev.md if they are missing.
"""

import os

# Test-only settings. MUST be set before importing the app, because
# settings are cached with lru_cache at import time.
os.environ["JWT_SECRET"] = "test-secret-for-phase2-tests-only"
os.environ["SMTP_CONFIGURED"] = "false"
os.environ["FRONTEND_URL"] = "http://localhost:5173"
os.environ["DATABASE_URL"] = "sqlite://"

import pytest
from fastapi.testclient import TestClient

from app.api.v1.deps import get_db
from app.core.database import Base
from app.main import app
from tests.db import TestingSessionLocal, engine


def _override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def client():
    Base.metadata.create_all(bind=engine)
    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
