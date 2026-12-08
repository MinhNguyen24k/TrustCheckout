"""Forgot-password tests — batch #26.3.

Flow: ``POST /auth/forgot-password`` always answers 200 with the
same message (never revealing whether an address is registered);
when an email-password account exists, one reset email goes out
via the configured mailer (SMTP faked here, like the other email
tests). The token is single-use, expires after 1 hour, and
resetting revokes every session. The token is read back from the
captured email, exactly as a user would receive it.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

import app.services.auth_service as auth_service
from app.models.identity import PasswordReset
from tests.conftest import enable_email, login, register, register_verified, unique_email
from tests.test_email import FakeSMTP, _all_messages, _patch_smtp


@pytest.fixture(autouse=True)
def _reset_fake_smtp_state():
    # test_email's autouse reset only applies inside that module.
    FakeSMTP.instances.clear()
    FakeSMTP.fail_send = False
    yield
    FakeSMTP.instances.clear()


def _reset_token_from_message() -> str:
    messages = _all_messages()
    assert len(messages) == 1
    body = messages[0].get_content()
    assert "/reset-password?token=" in body
    return re.search(r"token=([A-Za-z0-9_-]+)", body).group(1)


def _forgot(client, monkeypatch, email: str):
    enable_email(monkeypatch)
    _patch_smtp(monkeypatch)
    response = client.post("/api/v1/auth/forgot-password", json={"email": email})
    assert response.status_code == 200, response.text
    assert "password-reset email has been sent" in response.json()["detail"]
    return response


def test_forgot_password_sends_reset_email(client, monkeypatch):
    email = unique_email("reset")
    register_verified(client, email)
    _forgot(client, monkeypatch, email)
    token = _reset_token_from_message()
    assert len(token) >= 10


def test_forgot_password_unknown_email_answers_200_without_mail(client, monkeypatch):
    _forgot(client, monkeypatch, unique_email("ghost"))
    assert _all_messages() == []


def test_forgot_password_google_only_account_sends_nothing(client, monkeypatch):
    claims = {
        "sub": "google-sub-reset",
        "email": unique_email("google"),
        "name": "Google User",
        "email_verified": True,
    }
    monkeypatch.setattr(auth_service, "verify_google_id_token", lambda token, settings: claims)
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client-id.apps.googleusercontent.com")
    response = client.post("/api/v1/auth/google", json={"id_token": "valid-google-token"})
    assert response.status_code == 200, response.text
    _forgot(client, monkeypatch, claims["email"])
    assert _all_messages() == []


def test_reset_password_with_valid_token_changes_password(client, monkeypatch):
    email = unique_email("resetok")
    register_verified(client, email)
    _forgot(client, monkeypatch, email)
    token = _reset_token_from_message()
    response = client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "password": "NewCorrectHorse456"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["user"]["email"] == email
    # New password works, old one does not.
    assert login(client, email, "NewCorrectHorse456")["user"]["email"] == email
    bad = client.post("/api/v1/auth/login", json={"email": email, "password": "CorrectHorse123"})
    assert bad.status_code == 401


def test_reset_password_token_is_single_use(client, monkeypatch):
    email = unique_email("resetonce")
    register_verified(client, email)
    _forgot(client, monkeypatch, email)
    token = _reset_token_from_message()
    first = client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "password": "NewCorrectHorse456"},
    )
    assert first.status_code == 200
    second = client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "password": "AnotherHorse789"},
    )
    assert second.status_code == 400
    assert "already-used" in second.json()["error"]["message"]


def test_reset_password_bad_token_is_400(client, monkeypatch):
    response = client.post(
        "/api/v1/auth/reset-password",
        json={"token": "nope-nope-nope", "password": "NewCorrectHorse456"},
    )
    assert response.status_code == 400


def test_reset_password_expired_token_is_400(client, monkeypatch, tmp_path):
    email = unique_email("resetexp")
    register_verified(client, email)
    _forgot(client, monkeypatch, email)
    token = _reset_token_from_message()
    # Age the stored row past its 1-hour TTL, the way time would.
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    with Session(engine) as session:
        row = session.execute(
            select(PasswordReset).where(PasswordReset.used_at.is_(None))
        ).scalar_one()
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        session.commit()
    engine.dispose()
    response = client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "password": "NewCorrectHorse456"},
    )
    assert response.status_code == 400
    assert "expired" in response.json()["error"]["message"]


def test_reset_password_rejects_short_password(client, monkeypatch):
    email = unique_email("resetshort")
    register_verified(client, email)
    _forgot(client, monkeypatch, email)
    token = _reset_token_from_message()
    response = client.post(
        "/api/v1/auth/reset-password", json={"token": token, "password": "short"}
    )
    assert response.status_code == 422


def test_reset_password_verifies_unverified_account(client, monkeypatch):
    # Batch #26.4: using the reset link proves inbox ownership,
    # the same proof as a verification link — so an unverified
    # account becomes verified by resetting, and can sign in
    # right away without a separate verification email.
    email = unique_email("resetverify")
    register(client, email)
    locked_out = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "CorrectHorse123"}
    )
    assert locked_out.status_code == 403
    _forgot(client, monkeypatch, email)
    token = _reset_token_from_message()
    response = client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "password": "NewCorrectHorse456"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["user"]["email_verified"] is True
    # Signed in immediately (batch #26.4): /me works with the
    # cookies the reset response just set, no second login needed.
    assert client.get("/api/v1/auth/me").status_code == 200
    assert login(client, email, "NewCorrectHorse456")["user"]["email"] == email


def test_reset_password_revokes_existing_sessions(client, monkeypatch):
    email = unique_email("resetrevoke")
    register_verified(client, email)
    login_response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": "CorrectHorse123"}
    )
    assert login_response.status_code == 200
    old_refresh = re.search(
        r"tc_refresh=([^;]+)",
        " ".join(login_response.headers.get_list("set-cookie")),
    ).group(1)
    assert client.get("/api/v1/auth/me").status_code == 200
    _forgot(client, monkeypatch, email)
    token = _reset_token_from_message()
    response = client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "password": "NewCorrectHorse456"},
    )
    assert response.status_code == 200
    # The pre-reset refresh token is revoked: presenting it
    # explicitly must answer 401. (The cookie jar now holds the
    # NEW session the reset itself created, batch #26.4 — clear
    # it first, or the jar's new token would be sent instead
    # of the old one.)
    client.cookies.clear()
    revoked = client.post("/api/v1/auth/refresh", cookies={"tc_refresh": old_refresh})
    assert revoked.status_code == 401
    # And the new password logs in again.
    assert login(client, email, "NewCorrectHorse456")["user"]["email"] == email
