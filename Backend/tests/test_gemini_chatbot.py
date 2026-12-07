"""Gemini chatbot tests — mocked Gemini, never a real API call.

Contract under test (landed by the Gemini teams; this module only
tests it, it does not implement it):

- ``app.services.gemini_client.generate_reply(*, system_prompt,
  context, message, lang) -> str | None`` — ``None`` when no key is
  configured or the call fails (timeout / 429 / 4xx / 5xx /
  unparsable response).
- ``chat_service.answer_public_with_gemini(message, lang)`` and
  ``answer_assistant_with_gemini(db, org, member, message, lang,
  website_id)`` — the rule-based dict plus
  ``"source": "gemini" | "rule_based"``.
- ``ChatResponse.source`` — surfaced by the API.

Every Gemini call is intercepted with ``httpx.MockTransport``: the
tests assert on the exact request (URL, ``x-goog-api-key`` header,
prompt body) and on the canned response. The only API key used is
the fake ``"test-fake-gemini-key-not-real"`` — no real key, no real
network. The rule-based tests in ``test_chatbots.py`` are untouched;
this module only adds Gemini coverage.
"""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.api.v1 import chat as chat_api
from app.core.config import Settings
from app.services import chat_service, gemini_client
from tests.conftest import create_org, login_as, unique_email
from tests.test_recommendations import _confirm_findings, _generate
from tests.test_risk import _compute, _setup

FAKE_GEMINI_KEY = "test-fake-gemini-key-not-real"
GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_URL_PART = (
    "generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
)

# Markers of org A's seeded data (see _seeded_org): they must never
# appear in the public bot's context/answer, nor in org B's
# assistant context/answer.
ORG_A_NAME = "Acme Corp"
ORG_A_TRS = "66.2441"
ORG_B_NAME = "BetaOrg"

PUBLIC_URL = "/api/v1/chat/public"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def _reset_public_rate_limit():
    """The public endpoint allows 30 req / 60 s per IP and the
    counter is module-global, so clear it around every test here
    (same pattern as test_chatbots.py)."""
    chat_api._rate_limit_hits.clear()
    yield
    chat_api._rate_limit_hits.clear()


def _seeded_org(client, monkeypatch):
    """Org with 10 findings (PR-01 + SC-01 confirmed), 30 events,
    one TRS assessment and 7 recommendations — the Phase 13 demo
    fixture (TRS 66.2441 High under TRS-1.1). Copied from test_chatbots.py (the
    helpers live in test_risk / test_recommendations)."""
    org, website, job, dataset, owner_email = _setup(client, monkeypatch)
    _confirm_findings(client, org["id"], {"PR-01", "SC-01"})
    compute = _compute(client, org["id"], website["id"])
    assert compute.status_code == 201, compute.text
    assert compute.json()["score"] == pytest.approx(66.2441, abs=0.001)
    generated = _generate(client, org["id"], website["id"])
    assert generated.status_code == 201, generated.text
    assert len(generated.json()["created"]) == 7, generated.json()
    return org, website, owner_email


def _public_ask(client, message: str, **kwargs):
    return client.post(PUBLIC_URL, json={"message": message, **kwargs})


def _assistant(client, org_id: str, message: str, **kwargs):
    return client.post(
        f"/api/v1/organizations/{org_id}/chat/assistant",
        json={"message": message, **kwargs},
    )


def _fake_settings(api_key: str) -> Settings:
    """Settings with a deterministic Gemini key. Explicit kwargs
    win over environment / .env, so these tests never depend on —
    or leak — a real key."""
    return Settings(
        gemini_api_key=api_key,
        gemini_model=GEMINI_MODEL,
        gemini_timeout_seconds=5,
    )


def _enable_gemini(monkeypatch, api_key: str = FAKE_GEMINI_KEY) -> None:
    """Point gemini_client at the fake key (or "" for "no key")."""
    monkeypatch.setattr(gemini_client, "get_settings", lambda: _fake_settings(api_key))


class _GeminiRecorder:
    """Captures every request the code under test sends to Gemini."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    def prompt_text(self, index: int = 0) -> str:
        """The full prompt text of the ``index``-th Gemini call."""
        payload = json.loads(self.requests[index].content.decode("utf-8"))
        return payload["contents"][0]["parts"][0]["text"]


def _install_mock_gemini(monkeypatch, handler) -> _GeminiRecorder:
    """Route every ``httpx.AsyncClient`` call through
    ``httpx.MockTransport(handler)``. ``generate_reply`` builds its
    client as ``httpx.AsyncClient(timeout=...)``, so patching the
    ``httpx.AsyncClient`` attribute intercepts it."""
    recorder = _GeminiRecorder()
    transport = httpx.MockTransport(handler)
    real_client = httpx.AsyncClient

    def factory(*args, **kwargs):
        kwargs.setdefault("transport", transport)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    return recorder


def _recording_ok_handler(recorder: _GeminiRecorder, text: str):
    def handler(request: httpx.Request) -> httpx.Response:
        recorder.requests.append(request)
        return httpx.Response(
            200,
            json={"candidates": [{"content": {"parts": [{"text": text}]}}]},
        )

    return handler


def _recording_never_called_handler(recorder: _GeminiRecorder):
    """Fails loudly if Gemini is called — but records the attempt
    first, so ``recorder.requests == []`` genuinely proves silence.
    (The AssertionError is swallowed by generate_reply's fallback,
    so the recording is the real assertion.)"""

    def handler(request: httpx.Request) -> httpx.Response:
        recorder.requests.append(request)
        raise AssertionError("Gemini must not be called on this path")

    return handler


def _run(coro):
    """Run an async service call from a sync test (no async plugin
    needed)."""
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# gemini_client.generate_reply — direct contract tests
# ---------------------------------------------------------------------------


class TestGenerateReply:
    def test_success_returns_text_and_posts_to_gemini_endpoint(self, monkeypatch):
        recorder = _GeminiRecorder()
        _enable_gemini(monkeypatch)
        _install_mock_gemini(
            monkeypatch,
            _recording_ok_handler(recorder, "  Gói Growth giá 799.000 ₫.  "),
        )
        text = _run(
            gemini_client.generate_reply(
                system_prompt="Bạn chỉ trả lời từ ngữ cảnh.",
                context="Gói Growth: 799.000 ₫/tháng, 10 website.",
                message="Gói Growth giá bao nhiêu?",
                lang="vi",
            )
        )
        # The client strips surrounding whitespace.
        assert text == "Gói Growth giá 799.000 ₫."
        assert len(recorder.requests) == 1
        request = recorder.requests[0]
        assert request.method == "POST"
        assert GEMINI_URL_PART in str(request.url)
        # The fake key travels as a header, never in the URL.
        assert request.headers["x-goog-api-key"] == FAKE_GEMINI_KEY
        assert FAKE_GEMINI_KEY not in str(request.url)
        prompt = recorder.prompt_text()
        assert "Bạn chỉ trả lời từ ngữ cảnh." in prompt
        assert "Gói Growth: 799.000 ₫/tháng, 10 website." in prompt
        assert "Gói Growth giá bao nhiêu?" in prompt

    def test_no_api_key_returns_none_without_network_call(self, monkeypatch):
        recorder = _GeminiRecorder()
        _enable_gemini(monkeypatch, api_key="")
        _install_mock_gemini(monkeypatch, _recording_never_called_handler(recorder))
        text = _run(
            gemini_client.generate_reply(
                system_prompt="SYS",
                context="CTX",
                message="Giá?",
                lang="vi",
            )
        )
        assert text is None
        assert recorder.requests == []

    def test_http_429_returns_none(self, monkeypatch):
        _enable_gemini(monkeypatch)

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, json={"error": {"message": "quota exceeded"}})

        _install_mock_gemini(monkeypatch, handler)
        text = _run(
            gemini_client.generate_reply(
                system_prompt="SYS", context="CTX", message="Giá?", lang="vi"
            )
        )
        assert text is None

    def test_http_500_returns_none(self, monkeypatch):
        _enable_gemini(monkeypatch)

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, json={"error": {"message": "boom"}})

        _install_mock_gemini(monkeypatch, handler)
        text = _run(
            gemini_client.generate_reply(
                system_prompt="SYS", context="CTX", message="Giá?", lang="vi"
            )
        )
        assert text is None

    @pytest.mark.parametrize("error", [httpx.ConnectTimeout, httpx.ReadTimeout])
    def test_timeout_returns_none(self, monkeypatch, error):
        _enable_gemini(monkeypatch)

        def handler(request: httpx.Request) -> httpx.Response:
            raise error("mock timeout", request=request)

        _install_mock_gemini(monkeypatch, handler)
        text = _run(
            gemini_client.generate_reply(
                system_prompt="SYS", context="CTX", message="Giá?", lang="vi"
            )
        )
        assert text is None

    @pytest.mark.parametrize(
        "body",
        [
            b"{not-json",  # invalid JSON
            b"{}",  # valid JSON, no candidates
            b'{"candidates": []}',  # empty candidates
            b'{"candidates": [{"content": {"parts": [{"text": ""}]}}]}',  # empty text
            b'{"candidates": [{"content": {"parts": []}}]}',  # no parts
        ],
        ids=["invalid-json", "no-candidates", "empty-candidates", "empty-text", "no-parts"],
    )
    def test_unparsable_or_empty_response_returns_none(self, monkeypatch, body):
        _enable_gemini(monkeypatch)

        def handler(request: httpx.Request, payload: bytes = body) -> httpx.Response:
            return httpx.Response(200, content=payload)

        _install_mock_gemini(monkeypatch, handler)
        text = _run(
            gemini_client.generate_reply(
                system_prompt="SYS", context="CTX", message="Giá?", lang="vi"
            )
        )
        assert text is None


# ---------------------------------------------------------------------------
# Public bot through the API
# ---------------------------------------------------------------------------


class TestPublicGemini:
    def test_gemini_answer_uses_context_numbers(self, client, monkeypatch):
        recorder = _GeminiRecorder()
        _enable_gemini(monkeypatch)
        _install_mock_gemini(
            monkeypatch,
            _recording_ok_handler(
                recorder, "Gói Growth có giá 799.000 ₫/tháng, tối đa 10 website."
            ),
        )
        response = _public_ask(client, "Các gói giá bao nhiêu?")
        assert response.status_code == 200, response.text
        body = response.json()
        # The mocked Gemini reply echoes numbers from the context
        # (live pricing table) and is returned verbatim.
        assert body["answer"] == "Gói Growth có giá 799.000 ₫/tháng, tối đa 10 website."
        assert body["source"] == "gemini"
        assert body["topic"] == "pricing"
        assert body["matched"] is True
        # ...and the prompt Gemini received really contained that price.
        assert "799.000" in recorder.prompt_text()
        assert len(recorder.requests) == 1

    def test_fallback_without_api_key(self, client, monkeypatch):
        recorder = _GeminiRecorder()
        _enable_gemini(monkeypatch, api_key="")
        _install_mock_gemini(monkeypatch, _recording_never_called_handler(recorder))
        response = _public_ask(client, "Các gói giá bao nhiêu?")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["source"] == "rule_based"
        # Rule-based answer: the live plan table, not Gemini.
        assert "799.000 ₫" in body["answer"]
        assert "Growth" in body["answer"]
        assert recorder.requests == []

    def test_fallback_on_gemini_429(self, client, monkeypatch):
        _enable_gemini(monkeypatch)

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, json={"error": {"message": "quota exceeded"}})

        _install_mock_gemini(monkeypatch, handler)
        response = _public_ask(client, "Các gói giá bao nhiêu?")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["source"] == "rule_based"
        assert "799.000 ₫" in body["answer"]
        assert body["matched"] is True

    def test_fallback_on_gemini_timeout(self, client, monkeypatch):
        _enable_gemini(monkeypatch)

        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectTimeout("mock timeout", request=request)

        _install_mock_gemini(monkeypatch, handler)
        response = _public_ask(client, "Gói Growth giá bao nhiêu?")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["source"] == "rule_based"
        assert "799.000 ₫" in body["answer"]

    def test_fallback_on_invalid_gemini_json(self, client, monkeypatch):
        _enable_gemini(monkeypatch)

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, content=b"{not-json")

        _install_mock_gemini(monkeypatch, handler)
        response = _public_ask(client, "Các gói giá bao nhiêu?")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["source"] == "rule_based"
        assert "799.000 ₫" in body["answer"]

    def test_unmatched_question_never_calls_gemini(self, client, monkeypatch):
        recorder = _GeminiRecorder()
        _enable_gemini(monkeypatch)
        _install_mock_gemini(monkeypatch, _recording_never_called_handler(recorder))
        response = _public_ask(client, "Thời tiết hôm nay ở Hà Nội thế nào?")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["matched"] is False
        assert body["source"] == "rule_based"
        assert "chưa có thông tin" in body["answer"]
        assert recorder.requests == []

    def test_public_context_and_answer_contain_no_org_data(self, client, monkeypatch):
        """Org A has real data in the DB; the public bot must never
        see it — neither in the context built for Gemini nor in the
        answer."""
        org, _, _ = _seeded_org(client, monkeypatch)
        assert org["name"] == ORG_A_NAME
        # Direct check of the context builder.
        context = chat_service.build_public_context("Các gói giá bao nhiêu?", "vi")
        assert ORG_A_NAME not in context
        assert ORG_A_TRS not in context
        assert "10 phát hiện" not in context
        # End-to-end: the prompt actually sent to Gemini.
        recorder = _GeminiRecorder()
        _enable_gemini(monkeypatch)
        _install_mock_gemini(
            monkeypatch,
            _recording_ok_handler(
                recorder, "TrustCheckout có 4 gói, từ Free 0 ₫ đến Enterprise 2.990.000 ₫."
            ),
        )
        response = _public_ask(client, "Các gói giá bao nhiêu?")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["source"] == "gemini"
        prompt = recorder.prompt_text()
        assert ORG_A_NAME not in prompt
        assert ORG_A_TRS not in prompt
        assert "10 phát hiện" not in prompt
        assert ORG_A_NAME not in body["answer"]
        assert ORG_A_TRS not in body["answer"]

    def test_public_response_carries_source_in_both_modes(self, client, monkeypatch):
        # Gemini mode.
        _enable_gemini(monkeypatch)
        _install_mock_gemini(monkeypatch, _recording_ok_handler(_GeminiRecorder(), "Có 4 gói giá."))
        gemini_body = _public_ask(client, "Các gói giá bao nhiêu?").json()
        assert gemini_body["source"] == "gemini"
        # Rule-based mode (no key).
        _enable_gemini(monkeypatch, api_key="")
        rule_body = _public_ask(client, "Các gói giá bao nhiêu?").json()
        assert rule_body["source"] == "rule_based"


# ---------------------------------------------------------------------------
# Authenticated assistant through the API
# ---------------------------------------------------------------------------


class TestAssistantGemini:
    def test_gemini_answer_uses_org_context_numbers(self, client, monkeypatch):
        org, _, _ = _seeded_org(client, monkeypatch)
        recorder = _GeminiRecorder()
        _enable_gemini(monkeypatch)
        _install_mock_gemini(
            monkeypatch,
            _recording_ok_handler(
                recorder,
                "Điểm TRS của tổ chức bạn là 66.2441 (high), với 10 phát hiện dark pattern.",
            ),
        )
        response = _assistant(client, org["id"], "Điểm rủi ro TRS của tôi là bao nhiêu?")
        assert response.status_code == 200, response.text
        body = response.json()
        assert (
            body["answer"]
            == "Điểm TRS của tổ chức bạn là 66.2441 (high), với 10 phát hiện dark pattern."
        )
        assert body["source"] == "gemini"
        assert body["intent"] == "risk"
        assert body["matched"] is True
        # The prompt Gemini received carried the org's real TRS.
        assert ORG_A_TRS in recorder.prompt_text()
        assert ORG_A_NAME in recorder.prompt_text()

    def test_fallback_without_api_key(self, client, monkeypatch):
        org, _, _ = _seeded_org(client, monkeypatch)
        recorder = _GeminiRecorder()
        _enable_gemini(monkeypatch, api_key="")
        _install_mock_gemini(monkeypatch, _recording_never_called_handler(recorder))
        response = _assistant(client, org["id"], "Điểm rủi ro TRS của tôi là bao nhiêu?")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["source"] == "rule_based"
        assert ORG_A_TRS in body["answer"]
        assert body["intent"] == "risk"
        assert recorder.requests == []

    def test_fallback_on_gemini_429(self, client, monkeypatch):
        org, _, _ = _seeded_org(client, monkeypatch)
        _enable_gemini(monkeypatch)

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, json={"error": {"message": "quota exceeded"}})

        _install_mock_gemini(monkeypatch, handler)
        response = _assistant(client, org["id"], "Tôi có bao nhiêu phát hiện dark pattern?")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["source"] == "rule_based"
        assert "10 phát hiện" in body["answer"]
        assert body["intent"] == "findings"

    def test_fallback_on_gemini_timeout(self, client, monkeypatch):
        org, _, _ = _seeded_org(client, monkeypatch)
        _enable_gemini(monkeypatch)

        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("mock timeout", request=request)

        _install_mock_gemini(monkeypatch, handler)
        response = _assistant(client, org["id"], "Tôi có bao nhiêu phát hiện dark pattern?")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["source"] == "rule_based"
        assert "10 phát hiện" in body["answer"]

    def test_fallback_on_empty_gemini_response(self, client, monkeypatch):
        org, _, _ = _seeded_org(client, monkeypatch)
        _enable_gemini(monkeypatch)

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"candidates": []})

        _install_mock_gemini(monkeypatch, handler)
        response = _assistant(client, org["id"], "Tôi có bao nhiêu phát hiện dark pattern?")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["source"] == "rule_based"
        assert "10 phát hiện" in body["answer"]

    def test_greeting_never_calls_gemini(self, client, monkeypatch):
        org, _, _ = _seeded_org(client, monkeypatch)
        recorder = _GeminiRecorder()
        _enable_gemini(monkeypatch)
        _install_mock_gemini(monkeypatch, _recording_never_called_handler(recorder))
        response = _assistant(client, org["id"], "Xin chào")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["intent"] == "greeting"
        assert body["source"] == "rule_based"
        assert recorder.requests == []

    def test_org_b_assistant_prompt_has_no_org_a_data(self, client, monkeypatch):
        """Org A is seeded; org B is a different user's empty org.
        B's assistant context (and answer) must contain no trace of
        A's data."""
        org_a, _, _ = _seeded_org(client, monkeypatch)
        other_client = login_as(client, unique_email("other"))
        org_b = create_org(other_client, name=ORG_B_NAME)
        recorder = _GeminiRecorder()
        _enable_gemini(monkeypatch)
        _install_mock_gemini(
            monkeypatch,
            _recording_ok_handler(recorder, "Tổ chức của bạn chưa có phát hiện dark pattern nào."),
        )
        response = _assistant(other_client, org_b["id"], "Tôi có bao nhiêu phát hiện dark pattern?")
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["source"] == "gemini"
        assert body["intent"] == "findings"
        assert body["answer"] == "Tổ chức của bạn chưa có phát hiện dark pattern nào."
        prompt = recorder.prompt_text()
        assert ORG_A_NAME not in prompt
        assert ORG_A_TRS not in prompt
        assert "10 phát hiện" not in prompt
        assert ORG_B_NAME in prompt  # B's own overview is in its context
        assert ORG_A_NAME not in body["answer"]
        assert ORG_A_TRS not in body["answer"]

    def test_cross_org_assistant_still_404_with_gemini(self, client, monkeypatch):
        org_a, _, _ = _seeded_org(client, monkeypatch)
        other_client = login_as(client, unique_email("other"))
        create_org(other_client, name=ORG_B_NAME)
        _enable_gemini(monkeypatch)
        _install_mock_gemini(monkeypatch, _recording_ok_handler(_GeminiRecorder(), "leaked?"))
        response = _assistant(other_client, org_a["id"], "Tôi có bao nhiêu phát hiện dark pattern?")
        assert response.status_code == 404, response.text

    def test_assistant_response_carries_source_in_both_modes(self, client, monkeypatch):
        org, _, _ = _seeded_org(client, monkeypatch)
        # Gemini mode.
        _enable_gemini(monkeypatch)
        _install_mock_gemini(
            monkeypatch,
            _recording_ok_handler(_GeminiRecorder(), "Bạn có 10 phát hiện."),
        )
        gemini_body = _assistant(
            client, org["id"], "Tôi có bao nhiêu phát hiện dark pattern?"
        ).json()
        assert gemini_body["source"] == "gemini"
        # Rule-based mode (no key).
        _enable_gemini(monkeypatch, api_key="")
        rule_body = _assistant(client, org["id"], "Tôi có bao nhiêu phát hiện dark pattern?").json()
        assert rule_body["source"] == "rule_based"
        assert "10 phát hiện" in rule_body["answer"]
