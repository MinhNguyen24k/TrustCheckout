"""Mailjet email tests — Send API v3.1 path, no real network.

``httpx.post`` is monkeypatched with a fake that records every
request, so the register flow is exercised without any network.
Mailjet is used when its key pair is set and no Brevo key is set
(transport priority: Brevo, then Mailjet, then SMTP — see
``email_service``).

Why Mailjet: Brevo needs phone verification to create an API
key, and that step failed for Alan on 2026-12-07 (no SMS/voice
code ever arrived). Mailjet signup needs email verification
only. Its Send API v3.1 also runs over HTTPS (port 443), so
Render's free tier does not block it.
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


class FakeMailjetResponse:
    status_code = 200

    def __init__(self, status="success"):
        self._status = status

    def raise_for_status(self):
        return None

    def json(self):
        if self._status == "success":
            return {
                "Messages": [
                    {
                        "Status": "success",
                        "To": [{"Email": "owner@example.com", "MessageID": 1}],
                    }
                ]
            }
        return {
            "Messages": [
                {
                    "Status": "error",
                    "Errors": [
                        {
                            "ErrorCode": "send-0003",
                            "ErrorMessage": "sender address is not validated",
                        }
                    ],
                }
            ]
        }


class FakeMailjet:
    """A stand-in for ``httpx.post`` that records Mailjet API calls."""

    calls: list[dict] = []
    fail_http: bool = False
    fail_status: bool = False

    @staticmethod
    def post(url, **kwargs):
        if FakeMailjet.fail_http:
            raise httpx.HTTPError("simulated Mailjet outage")
        FakeMailjet.calls.append({"url": url, **kwargs})
        return FakeMailjetResponse(status="error" if FakeMailjet.fail_status else "success")


@pytest.fixture(autouse=True)
def _reset_fake_mailjet():
    FakeMailjet.calls.clear()
    FakeMailjet.fail_http = False
    FakeMailjet.fail_status = False
    yield
    FakeMailjet.calls.clear()


def _patch_mailjet(monkeypatch):
    monkeypatch.setattr(httpx, "post", FakeMailjet.post)


def enable_mailjet(monkeypatch, sender="noreply@trustcheckout.test"):
    """Point the app at Mailjet for this test.

    ``Settings`` is built fresh per request, so ``setenv`` takes
    effect on the next HTTP call. The sender falls back to
    ``SMTP_FROM`` when ``MAILJET_SENDER_EMAIL`` is not set.
    """
    monkeypatch.setenv("EMAIL_ENABLED", "true")
    monkeypatch.setenv("MAILJET_API_KEY", "mj-test-key")
    monkeypatch.setenv("MAILJET_SECRET_KEY", "mj-test-secret")
    monkeypatch.setenv("SMTP_FROM", sender)
    monkeypatch.setenv("FRONTEND_BASE_URL", "http://localhost:5173")


def _verify_token_from_call(call: dict) -> str:
    text = call["json"]["Messages"][0]["TextPart"]
    return re.search(r"token=([A-Za-z0-9_-]+)", text).group(1)


# ---------------------------------------------------------------------------
# Configuration matrix.
# ---------------------------------------------------------------------------


def test_email_configured_mailjet_matrix():
    # Mailjet key pair + sender is configured.
    assert (
        Settings(
            email_enabled=True,
            mailjet_api_key="mj-key",
            mailjet_secret_key="mj-secret",
            smtp_from="noreply@trustcheckout.test",
        ).email_configured()
        is True
    )
    # Key without secret is not configured.
    assert (
        Settings(
            email_enabled=True,
            mailjet_api_key="mj-key",
            smtp_from="noreply@trustcheckout.test",
        ).email_configured()
        is False
    )
    # Secret without key is not configured.
    assert (
        Settings(
            email_enabled=True,
            mailjet_secret_key="mj-secret",
            smtp_from="noreply@trustcheckout.test",
        ).email_configured()
        is False
    )
    # Disabled means not configured, even with a key pair and a sender.
    assert (
        Settings(
            email_enabled=False,
            mailjet_api_key="mj-key",
            mailjet_secret_key="mj-secret",
            smtp_from="noreply@trustcheckout.test",
        ).email_configured()
        is False
    )


# ---------------------------------------------------------------------------
# Register over HTTP via Mailjet.
# ---------------------------------------------------------------------------


def test_register_sends_via_mailjet_not_smtp(client, monkeypatch):
    enable_mailjet(monkeypatch)
    _patch_mailjet(monkeypatch)
    _patch_smtp(monkeypatch)
    email = unique_email("mailjet")
    body = register(client, email)
    assert body["dev_verification_url"] is None
    # Exactly one Mailjet call, no SMTP message.
    assert len(FakeMailjet.calls) == 1
    assert [m for instance in FakeSMTP.instances for m in instance.messages] == []
    call = FakeMailjet.calls[0]
    assert call["url"] == "https://api.mailjet.com/v3.1/send"
    assert call["auth"] == ("mj-test-key", "mj-test-secret")
    message = call["json"]["Messages"][0]
    assert message["From"] == {"Email": "noreply@trustcheckout.test", "Name": "TrustCheckout"}
    assert message["To"] == [{"Email": email}]
    assert "verify" in message["Subject"].lower() or "Xác minh" in message["Subject"]
    assert "/verify-email?token=" in message["TextPart"]


def test_mailjet_sender_email_overrides_smtp_from(client, monkeypatch):
    enable_mailjet(monkeypatch)
    monkeypatch.setenv("MAILJET_SENDER_EMAIL", "mj-sender@trustcheckout.test")
    _patch_mailjet(monkeypatch)
    _patch_smtp(monkeypatch)
    register(client, unique_email("mjsender"))
    assert len(FakeMailjet.calls) == 1
    assert (
        FakeMailjet.calls[0]["json"]["Messages"][0]["From"]["Email"]
        == "mj-sender@trustcheckout.test"
    )


def test_register_mailjet_failure_does_not_break_register(client, monkeypatch):
    enable_mailjet(monkeypatch)
    _patch_mailjet(monkeypatch)
    _patch_smtp(monkeypatch)
    FakeMailjet.fail_http = True
    body = register(client, unique_email("mjdown"))
    assert body["dev_verification_url"] is None
    # Registration succeeded even though the mail failed.
    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": body["user"]["email"], "password": "CorrectHorse123"},
    )
    # Unverified accounts cannot log in — but that is the 403 for
    # verification, not a 500 from the failed mail.
    assert login_response.status_code == 403
    assert FakeMailjet.calls == []


def test_register_mailjet_error_status_does_not_break_register(client, monkeypatch):
    # Mailjet answers HTTP 200 with a per-message Status "error"
    # (e.g. sender not validated) — that must count as a failed
    # send, not a success, and must not break registration.
    enable_mailjet(monkeypatch)
    _patch_mailjet(monkeypatch)
    _patch_smtp(monkeypatch)
    FakeMailjet.fail_status = True
    body = register(client, unique_email("mjerror"))
    assert body["dev_verification_url"] is None
    assert len(FakeMailjet.calls) == 1
    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": body["user"]["email"], "password": "CorrectHorse123"},
    )
    assert login_response.status_code == 403


def test_verify_email_via_mailjet_token(client, monkeypatch):
    enable_mailjet(monkeypatch)
    _patch_mailjet(monkeypatch)
    email = unique_email("mjverify")
    register(client, email)
    token = _verify_token_from_call(FakeMailjet.calls[0])
    verify = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert verify.status_code == 200


# ---------------------------------------------------------------------------
# Transport priority: Brevo wins over Mailjet when both are set.
# ---------------------------------------------------------------------------


def test_brevo_key_wins_over_mailjet(client, monkeypatch):
    enable_mailjet(monkeypatch)
    monkeypatch.setenv("BREVO_API_KEY", "xkeysib-test-key")
    recorded: list[dict] = []

    def _dispatcher(url, **kwargs):
        recorded.append({"url": url, **kwargs})
        return FakeMailjetResponse(status="success")

    monkeypatch.setattr(httpx, "post", _dispatcher)
    _patch_smtp(monkeypatch)
    register(client, unique_email("priority"))
    assert len(recorded) == 1
    assert recorded[0]["url"] == "https://api.brevo.com/v3/smtp/email"
    assert recorded[0]["headers"]["api-key"] == "xkeysib-test-key"


# ---------------------------------------------------------------------------
# Service level: Mailjet send + email_log rows.
# ---------------------------------------------------------------------------


def _mailjet_settings(tmp_path):
    return Settings(
        storage_path=str(tmp_path / "storage"),
        email_enabled=True,
        mailjet_api_key="mj-test-key",
        mailjet_secret_key="mj-test-secret",
        smtp_from="noreply@trustcheckout.test",
        frontend_base_url="http://localhost:5173",
    )


async def test_send_email_via_mailjet_records_sent_log(audit_db, tmp_path, monkeypatch):  # noqa: F811
    session, org, _, _ = audit_db
    _patch_mailjet(monkeypatch)
    settings = _mailjet_settings(tmp_path)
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
    assert len(FakeMailjet.calls) == 1
    logs = (await session.execute(select(EmailLog))).scalars().all()
    assert len(logs) == 1
    assert logs[0].template == "verify"
    assert logs[0].status == EmailLogStatus.SENT
    assert logs[0].recipient == "owner@example.com"


async def test_send_email_records_failed_log_on_mailjet_error(audit_db, tmp_path, monkeypatch):  # noqa: F811
    session, org, _, _ = audit_db
    _patch_mailjet(monkeypatch)
    FakeMailjet.fail_status = True
    settings = _mailjet_settings(tmp_path)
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
    assert logs[0].error and "sender address is not validated" in logs[0].error
