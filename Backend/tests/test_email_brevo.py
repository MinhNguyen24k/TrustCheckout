"""Brevo email tests — HTTP API path, no real network.

``httpx.post`` is monkeypatched with a fake that records every
request, so the full register -> verify -> resend flow is
exercised without any network. Brevo is preferred over SMTP
whenever ``BREVO_API_KEY`` is set; SMTP stays the local-dev
fallback (covered in ``test_email.py``).

Why Brevo: Render's free tier blocks outbound SMTP ports
25/465/587, so Gmail SMTP fails there with
``[Errno 101] Network is unreachable``. Brevo's transactional
API runs over HTTPS (port 443) and is not blocked.
"""

from __future__ import annotations

import re

import httpx
import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.models import EmailLog, EmailLogStatus
from app.services import email_service
from tests.conftest import register, unique_email
from tests.test_email import FakeSMTP, _patch_smtp, audit_db  # noqa: F401  (fixture reuse)


class FakeBrevoResponse:
    status_code = 201

    def raise_for_status(self):
        return None


class FakeBrevo:
    """A stand-in for ``httpx.post`` that records Brevo API calls."""

    calls: list[dict] = []
    fail: bool = False

    @staticmethod
    def post(url, **kwargs):
        if FakeBrevo.fail:
            raise httpx.HTTPError("simulated Brevo outage")
        FakeBrevo.calls.append({"url": url, **kwargs})
        return FakeBrevoResponse()


@pytest.fixture(autouse=True)
def _reset_fake_brevo():
    FakeBrevo.calls.clear()
    FakeBrevo.fail = False
    yield
    FakeBrevo.calls.clear()


def _patch_brevo(monkeypatch):
    monkeypatch.setattr(httpx, "post", FakeBrevo.post)


def enable_brevo(monkeypatch, sender="noreply@trustcheckout.test"):
    """Point the app at Brevo for this test.

    ``Settings`` is built fresh per request, so ``setenv`` takes
    effect on the next HTTP call. The sender falls back to
    ``SMTP_FROM`` when ``BREVO_SENDER_EMAIL`` is not set.
    """
    monkeypatch.setenv("EMAIL_ENABLED", "true")
    monkeypatch.setenv("BREVO_API_KEY", "xkeysib-test-key")
    monkeypatch.setenv("SMTP_FROM", sender)
    monkeypatch.setenv("FRONTEND_BASE_URL", "http://localhost:5173")


def _verify_token_from_call(call: dict) -> str:
    text = call["json"]["textContent"]
    return re.search(r"token=([A-Za-z0-9_-]+)", text).group(1)


# ---------------------------------------------------------------------------
# Configuration matrix.
# ---------------------------------------------------------------------------


def test_email_configured_matrix():
    # Brevo alone (no SMTP host) is configured.
    assert (
        Settings(
            email_enabled=True,
            brevo_api_key="xkeysib-test",
            smtp_from="noreply@trustcheckout.test",
        ).email_configured()
        is True
    )
    # SMTP alone is still configured (local-dev fallback).
    assert (
        Settings(
            email_enabled=True,
            smtp_host="127.0.0.1",
            smtp_from="noreply@trustcheckout.test",
        ).email_configured()
        is True
    )
    # A Brevo key without a sender is not configured.
    assert Settings(email_enabled=True, brevo_api_key="xkeysib-test").email_configured() is False
    # An SMTP host without a sender is not configured.
    assert Settings(email_enabled=True, smtp_host="127.0.0.1").email_configured() is False
    # Disabled means not configured, even with a key and a sender.
    assert (
        Settings(
            email_enabled=False,
            brevo_api_key="xkeysib-test",
            smtp_from="noreply@trustcheckout.test",
        ).email_configured()
        is False
    )
    # Nothing set at all is not configured.
    assert Settings(email_enabled=False).email_configured() is False


# ---------------------------------------------------------------------------
# Register / verify over HTTP via Brevo.
# ---------------------------------------------------------------------------


def test_register_sends_via_brevo_not_smtp(client, monkeypatch):
    enable_brevo(monkeypatch)
    _patch_brevo(monkeypatch)
    _patch_smtp(monkeypatch)
    email = unique_email("brevo")
    body = register(client, email)
    assert body["dev_verification_url"] is None
    # Exactly one Brevo call, no SMTP message.
    assert len(FakeBrevo.calls) == 1
    assert [m for instance in FakeSMTP.instances for m in instance.messages] == []
    call = FakeBrevo.calls[0]
    assert call["url"] == "https://api.brevo.com/v3/smtp/email"
    assert call["headers"]["api-key"] == "xkeysib-test-key"
    assert call["headers"]["accept"] == "application/json"
    assert call["json"]["sender"] == {
        "name": "TrustCheckout",
        "email": "noreply@trustcheckout.test",
    }
    assert call["json"]["to"] == [{"email": email}]
    assert "verify" in call["json"]["subject"].lower() or "Xác minh" in call["json"]["subject"]
    assert "/verify-email?token=" in call["json"]["textContent"]


def test_brevo_sender_email_overrides_smtp_from(client, monkeypatch):
    enable_brevo(monkeypatch)
    monkeypatch.setenv("BREVO_SENDER_EMAIL", "brevo-sender@trustcheckout.test")
    _patch_brevo(monkeypatch)
    _patch_smtp(monkeypatch)
    register(client, unique_email("brevosender"))
    assert len(FakeBrevo.calls) == 1
    assert FakeBrevo.calls[0]["json"]["sender"]["email"] == "brevo-sender@trustcheckout.test"


def test_register_brevo_failure_does_not_break_register(client, monkeypatch):
    enable_brevo(monkeypatch)
    _patch_brevo(monkeypatch)
    _patch_smtp(monkeypatch)
    FakeBrevo.fail = True
    body = register(client, unique_email("brevodown"))
    assert body["dev_verification_url"] is None
    # Registration succeeded even though the mail failed.
    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": body["user"]["email"], "password": "CorrectHorse123"},
    )
    # Unverified accounts cannot log in — but that is the 403 for
    # verification, not a 500 from the failed mail.
    assert login_response.status_code == 403
    assert FakeBrevo.calls == []


# ---------------------------------------------------------------------------
# Resend verification over HTTP.
# ---------------------------------------------------------------------------


def test_resend_verification_sends_new_token(client, monkeypatch):
    enable_brevo(monkeypatch)
    _patch_brevo(monkeypatch)
    email = unique_email("resend")
    register(client, email)
    assert len(FakeBrevo.calls) == 1
    first_token = _verify_token_from_call(FakeBrevo.calls[0])
    response = client.post("/api/v1/auth/resend-verification", json={"email": email})
    assert response.status_code == 200
    assert len(FakeBrevo.calls) == 2
    second_token = _verify_token_from_call(FakeBrevo.calls[1])
    assert second_token != first_token
    # The new token verifies the account.
    verify = client.post("/api/v1/auth/verify-email", json={"token": second_token})
    assert verify.status_code == 200


def test_resend_verification_verified_user_sends_nothing(client, monkeypatch):
    enable_brevo(monkeypatch)
    _patch_brevo(monkeypatch)
    email = unique_email("resenddone")
    register(client, email)
    token = _verify_token_from_call(FakeBrevo.calls[0])
    assert client.post("/api/v1/auth/verify-email", json={"token": token}).status_code == 200
    # Register mail + verification-confirmed mail.
    assert len(FakeBrevo.calls) == 2
    response = client.post("/api/v1/auth/resend-verification", json={"email": email})
    assert response.status_code == 200
    assert len(FakeBrevo.calls) == 2


def test_resend_verification_unknown_email_sends_nothing(client, monkeypatch):
    enable_brevo(monkeypatch)
    _patch_brevo(monkeypatch)
    response = client.post("/api/v1/auth/resend-verification", json={"email": "nobody@example.com"})
    assert response.status_code == 200
    assert "detail" in response.json()
    assert FakeBrevo.calls == []


def test_resend_verification_bad_email_is_rejected(client, monkeypatch):
    enable_brevo(monkeypatch)
    _patch_brevo(monkeypatch)
    response = client.post("/api/v1/auth/resend-verification", json={"email": "not-an-email"})
    assert response.status_code == 422
    assert FakeBrevo.calls == []


# ---------------------------------------------------------------------------
# Service level: Brevo send + email_log rows.
# ---------------------------------------------------------------------------


def _brevo_settings(tmp_path):
    return Settings(
        storage_path=str(tmp_path / "storage"),
        email_enabled=True,
        brevo_api_key="xkeysib-test-key",
        smtp_from="noreply@trustcheckout.test",
        frontend_base_url="http://localhost:5173",
    )


async def test_send_email_via_brevo_records_sent_log(audit_db, tmp_path, monkeypatch):  # noqa: F811
    session, org, _, _ = audit_db
    _patch_brevo(monkeypatch)
    settings = _brevo_settings(tmp_path)
    sent = await email_service.send_email(
        session,
        settings,
        to="owner@example.com",
        template="verify",
        language="en",
        context={"name": "Owner", "verify_url": "http://localhost:5173/verify-email?token=x"},
        organization_id=org.id,
    )
    assert sent is True
    assert len(FakeBrevo.calls) == 1
    logs = (await session.execute(select(EmailLog))).scalars().all()
    assert len(logs) == 1
    assert logs[0].template == "verify"
    assert logs[0].status == EmailLogStatus.SENT
    assert logs[0].recipient == "owner@example.com"


async def test_send_email_records_failed_log_on_brevo_error(audit_db, tmp_path, monkeypatch):  # noqa: F811
    session, org, _, _ = audit_db
    _patch_brevo(monkeypatch)
    FakeBrevo.fail = True
    settings = _brevo_settings(tmp_path)
    sent = await email_service.send_email(
        session,
        settings,
        to="owner@example.com",
        template="verify",
        language="en",
        context={"name": "Owner", "verify_url": "http://localhost:5173/verify-email?token=x"},
        organization_id=org.id,
    )
    assert sent is False
    logs = (await session.execute(select(EmailLog))).scalars().all()
    assert len(logs) == 1
    assert logs[0].status == EmailLogStatus.FAILED
    assert logs[0].error and "simulated Brevo outage" in logs[0].error
