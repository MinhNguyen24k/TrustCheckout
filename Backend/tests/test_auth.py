"""Auth tests — register / verify / login / refresh / logout / Google.

Covers Workflow 1 acceptance criteria: sessions can be invalidated,
unauthorized users cannot access protected routes, sensitive auth data
is never exposed to JavaScript (tokens travel only in HttpOnly cookies).
"""

from __future__ import annotations

import app.services.auth_service as auth_service
from tests.conftest import (
    login,
    login_as,
    register,
    register_verified,
    unique_email,
)


def test_register_returns_user_unverified_and_dev_verification_url(client):
    email = unique_email()
    body = register(client, email)
    assert body["user"]["email"] == email
    assert body["user"]["email_verified"] is False
    assert body["user"]["provider"] == "email"
    assert body["dev_verification_url"].startswith("/api/v1/auth/verify-email?token=")
    assert "password" not in body["user"]


def test_register_duplicate_email_conflicts(client):
    email = unique_email()
    register(client, email)
    response = client.post(
        "/api/v1/auth/register",
        json={"name": "Other", "email": email.upper(), "password": "CorrectHorse123"},
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "http_error"


def test_register_rejects_short_password_and_bad_email(client):
    response = client.post(
        "/api/v1/auth/register",
        json={"name": "X", "email": "not-an-email", "password": "short"},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_login_before_verification_is_forbidden(client):
    email = unique_email()
    register(client, email)
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "CorrectHorse123"}
    )
    assert response.status_code == 403
    assert "not verified" in response.json()["error"]["message"]


def test_verify_with_bad_token_fails(client):
    response = client.post("/api/v1/auth/verify-email", json={"token": "nope-nope-nope"})
    assert response.status_code == 400


def test_verify_then_login_sets_http_only_cookies(client):
    email = unique_email()
    register_verified(client, email)
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "CorrectHorse123"}
    )
    assert response.status_code == 200
    assert response.json()["user"]["email_verified"] is True
    set_cookie = response.headers.get_list("set-cookie")
    joined = " ".join(set_cookie)
    assert "tc_access" in joined and "HttpOnly" in joined
    assert "tc_refresh" in joined
    # Tokens are not in the JSON body.
    assert "tc_access" not in response.text


def test_login_wrong_password_is_unauthorized(client):
    email = unique_email()
    register_verified(client, email)
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "WrongPassword1"}
    )
    assert response.status_code == 401


def test_me_requires_auth_and_returns_user(client):
    assert client.get("/api/v1/auth/me").status_code == 401
    email = unique_email()
    login_as(client, email)
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 200
    assert response.json()["email"] == email


def test_refresh_rotates_and_old_refresh_token_is_rejected(client, tmp_path):
    email = unique_email()
    login_as(client, email)
    old_refresh = client.cookies.get("tc_refresh")
    assert old_refresh
    response = client.post("/api/v1/auth/refresh")
    assert response.status_code == 200
    new_refresh = client.cookies.get("tc_refresh")
    assert new_refresh and new_refresh != old_refresh
    # Batch 26.86 grace window: presenting the just-rotated token
    # again within 120 seconds succeeds, covering a lost rotation
    # response or a second tab rotating first. NOTE: do not pass
    # the old token via the per-request ``cookies={...}`` argument
    # — httpx 0.29 no longer lets a per-request cookie override the
    # client's cookie jar. Clear the jar and set the old token on
    # the client instance instead.
    client.cookies.clear()
    client.cookies.set("tc_refresh", old_refresh)
    response = client.post("/api/v1/auth/refresh")
    assert response.status_code == 200
    # After the grace window the same token is rejected for good.
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import create_engine, select
    from sqlalchemy.orm import Session as SyncSession

    from app.core.security import hash_token
    from app.models.identity import Session as SessionModel

    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    with SyncSession(engine) as db:
        row = db.execute(
            select(SessionModel).where(
                SessionModel.refresh_token_hash == hash_token(old_refresh)
            )
        ).scalar_one()
        assert row.revoked_reason == "rotated"
        row.revoked_at = datetime.now(UTC) - timedelta(seconds=121)
        db.commit()
    engine.dispose()
    client.cookies.clear()
    client.cookies.set("tc_refresh", old_refresh)
    response = client.post("/api/v1/auth/refresh")
    assert response.status_code == 401


def test_logout_revokes_session(client):
    email = unique_email()
    login_as(client, email)
    refresh_token = client.cookies.get("tc_refresh")
    assert client.post("/api/v1/auth/logout").status_code == 200
    # Reusing the revoked token must fail. Set it on the client
    # instance (see test_refresh_rotates_and_old_refresh_token_is_rejected):
    # httpx 0.29 deprecates per-request ``cookies={...}``.
    client.cookies.clear()
    client.cookies.set("tc_refresh", refresh_token)
    response = client.post("/api/v1/auth/refresh")
    assert response.status_code == 401


def test_logout_all_revokes_every_session(client):
    email = unique_email()
    login_as(client, email)
    first_refresh = client.cookies.get("tc_refresh")
    login(client, email)  # second session, same account
    response = client.post("/api/v1/auth/logout-all")
    assert response.status_code == 200
    assert response.json()["sessions_revoked"] == 2
    # Same as above: set the revoked token on the client instance,
    # never via per-request ``cookies={...}``.
    client.cookies.clear()
    client.cookies.set("tc_refresh", first_refresh)
    response = client.post("/api/v1/auth/refresh")
    assert response.status_code == 401


def test_google_login_not_configured_returns_503(client, monkeypatch):
    response = client.post("/api/v1/auth/google", json={"id_token": "fake-token"})
    assert response.status_code == 503
    assert "GOOGLE_CLIENT_ID" in response.json()["error"]["message"]


def test_google_login_success_and_linking(client, monkeypatch):
    claims = {
        "sub": "google-sub-123",
        "email": "guser@example.com",
        "name": "Google User",
        "email_verified": True,
    }
    monkeypatch.setattr(auth_service, "verify_google_id_token", lambda token, settings: claims)
    # The endpoint reads settings via get_settings(); override the
    # dependency in the test app so Google looks configured.
    from app.core.config import get_settings

    settings = get_settings()
    settings.google_client_id = "test-client-id.apps.googleusercontent.com"
    client.app.dependency_overrides[get_settings] = lambda: settings

    response = client.post("/api/v1/auth/google", json={"id_token": "valid-google-token"})
    assert response.status_code == 200, response.text
    user = response.json()["user"]
    assert user["email"] == "guser@example.com"
    assert user["email_verified"] is True
    assert user["provider"] == "google"
    first_id = user["id"]

    # Second Google login with the same sub returns the same account.
    response = client.post("/api/v1/auth/google", json={"id_token": "valid-google-token"})
    assert response.status_code == 200
    assert response.json()["user"]["id"] == first_id


def test_google_login_invalid_token_is_unauthorized(client, monkeypatch):
    def _raise(token, settings):
        raise ValueError("Invalid Google ID token")

    monkeypatch.setattr(auth_service, "verify_google_id_token", _raise)
    from app.core.config import get_settings

    settings = get_settings()
    settings.google_client_id = "test-client-id.apps.googleusercontent.com"
    client.app.dependency_overrides[get_settings] = lambda: settings
    response = client.post("/api/v1/auth/google", json={"id_token": "bad-token-invalid"})
    assert response.status_code == 401


def _google_configured(client):
    """Override get_settings so Google looks configured for the test."""
    from app.core.config import get_settings

    settings = get_settings()
    settings.google_client_id = "test-client-id.apps.googleusercontent.com"
    client.app.dependency_overrides[get_settings] = lambda: settings


def test_google_transport_importable():
    # Batch 26.7 regression: google-auth's ``requests`` transport
    # imports the ``requests`` package, which google-auth does not
    # declare as a hard dependency and nothing else in the backend
    # pulled in (the backend uses httpx). Without it every Google
    # login died with ImportError -> bare 500. No network needed.
    from google.auth.transport import requests as google_requests

    assert google_requests is not None


def test_google_login_transport_error_is_503(client, monkeypatch):
    # A cert-fetch / network failure talking to Google is transient:
    # 503 with a retryable message, never a bare 500.
    from google.auth import exceptions as google_auth_exceptions

    def _raise(token, settings):
        raise google_auth_exceptions.TransportError("Could not fetch certificates")

    monkeypatch.setattr(auth_service, "verify_google_id_token", _raise)
    _google_configured(client)
    response = client.post("/api/v1/auth/google", json={"id_token": "any-google-token"})
    assert response.status_code == 503
    assert "temporarily unavailable" in response.json()["error"]["message"]


def test_google_login_wrong_issuer_is_401(client, monkeypatch):
    # verify_oauth2_token raises GoogleAuthError (not ValueError) for
    # a wrong issuer; it must surface as 401, not a bare 500.
    from google.auth import exceptions as google_auth_exceptions

    def _raise(token, settings):
        raise google_auth_exceptions.GoogleAuthError("Wrong issuer.")

    monkeypatch.setattr(auth_service, "verify_google_id_token", _raise)
    _google_configured(client)
    response = client.post("/api/v1/auth/google", json={"id_token": "any-google-token"})
    assert response.status_code == 401
