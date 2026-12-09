"""Chatbot API tests — public sales bot + authenticated assistant.

The public bot is checked against the curated knowledge base and
the live plan table (it must never quote a price that is not in the
plan table). The assistant is checked against the Phase 9/10
fixture: a Phase 6 audit with 10 findings (2 confirmed), the
10-case / 30-event CSV import, a computed TRS assessment and 7
generated recommendations — every number in an answer must match
the real service output, and an empty org must get an honest
"no data" answer instead of an invented figure.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.api.v1 import chat as chat_api
from tests.conftest import (
    authed_org,
    create_org,
    create_website,
    login,
    login_as,
    unique_email,
)
from tests.test_recommendations import _confirm_findings, _generate
from tests.test_risk import _compute, _setup

FIXTURES = Path(__file__).parent / "fixtures"

PUBLIC_URL = "/api/v1/chat/public"
TOPICS_URL = "/api/v1/chat/public/topics"


def _assistant_url(org_id: str) -> str:
    return f"/api/v1/organizations/{org_id}/chat/assistant"


def _ask(client, message: str, **kwargs):
    return client.post(PUBLIC_URL, json={"message": message, **kwargs})


# ---------------------------------------------------------------------------
# Public sales bot
# ---------------------------------------------------------------------------


def test_public_pricing_lists_all_four_plans_from_the_plan_table(client):
    response = _ask(client, "Các gói giá bao nhiêu?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True
    assert body["topic"] == "pricing"
    assert body["sources"] == ["billing.plans"]
    # Prices come from the live plan table, not the static KB.
    for price in ("0 ₫", "299.000 ₫", "799.000 ₫", "2.990.000 ₫"):
        assert price in body["answer"], body["answer"]
    for plan in ("Free", "Starter", "Growth", "Enterprise"):
        assert plan in body["answer"]


def test_public_specific_plan_price(client):
    response = _ask(client, "Gói Growth giá bao nhiêu?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True
    assert "799.000 ₫" in body["answer"]
    # Batch 26.28: Growth = 10 organizations + 100 browser
    # scans/month; 1 website per organization, audits unlimited.
    assert "10 tổ chức" in body["answer"]
    assert "100 lượt quét trình duyệt/tháng" in body["answer"]
    assert "1 website" in body["answer"]


def test_public_modules_question(client):
    response = _ask(client, "TrustCheckout có những module nào?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True
    assert body["topic"] == "modules"
    assert "12 module" in body["answer"]


def test_public_english_question(client):
    response = _ask(client, "How does SePay payment work?", language="en")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True
    assert body["topic"] == "payment"
    assert "SePay" in body["answer"]
    assert "webhook" in body["answer"]


def test_public_out_of_scope_is_honest(client):
    response = _ask(client, "Thời tiết hôm nay ở Hà Nội thế nào?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is False
    assert body["topic"] is None
    assert "chưa có thông tin" in body["answer"]
    # Never invents a price for an out-of-scope question.
    assert "799" not in body["answer"]
    assert "₫" not in body["answer"]


def test_public_fallback_includes_contact_line(client):
    for language, label in (("vi", "Liên hệ Zalo"), ("en", "Contact via Zalo")):
        response = _ask(client, "Thời tiết hôm nay ở Hà Nội thế nào?", language=language)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["matched"] is False
        assert label in body["answer"]
        assert "0355359297" in body["answer"]
        assert "https://zalo.me/0355359297" in body["answer"]


# The exact questions the landing widget shows as suggestions when the
# input gains focus — every one must return a real answer, never the
# fallback. Keep in sync with PublicChatWidget's suggestion list.
SUGGESTED_VI = [
    ("TrustCheckout là gì?", "about"),
    ("Các gói giá bao nhiêu?", "pricing"),
    ("Thanh toán bằng SePay như thế nào?", "payment"),
    ("Điểm rủi ro TRS tính như thế nào?", "risk"),
    ("Bắt đầu dùng TrustCheckout như thế nào?", "getting-started"),
    ("Xác minh website như thế nào?", "verification"),
]
SUGGESTED_EN = [
    ("What is TrustCheckout?", "about"),
    ("How much are the plans?", "pricing"),
    ("How does SePay payment work?", "payment"),
    ("How is the TRS risk score calculated?", "risk"),
    ("How do I get started with TrustCheckout?", "getting-started"),
    ("How do I verify a website?", "verification"),
]


@pytest.mark.parametrize("question,topic", SUGGESTED_VI, ids=[t for _, t in SUGGESTED_VI])
def test_public_suggested_questions_vi_are_answerable(client, question, topic):
    chat_api._rate_limit_hits.clear()
    response = _ask(client, question)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True, body["answer"]
    assert body["topic"] == topic, body
    assert "0355359297" not in body["answer"]  # contact line is fallback-only


@pytest.mark.parametrize("question,topic", SUGGESTED_EN, ids=[t for _, t in SUGGESTED_EN])
def test_public_suggested_questions_en_are_answerable(client, question, topic):
    chat_api._rate_limit_hits.clear()
    response = _ask(client, question, language="en")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True, body["answer"]
    assert body["topic"] == topic, body
    assert "0355359297" not in body["answer"]  # contact line is fallback-only


def test_public_bot_says_it_is_not_human(client):
    response = _ask(client, "Bạn là người thật à?")
    assert response.status_code == 200, response.text
    assert response.json()["matched"] is True
    assert "không phải nhân viên" in response.json()["answer"]


def test_public_topics_lists_suggested_questions(client):
    response = client.get(TOPICS_URL, params={"language": "vi"})
    assert response.status_code == 200, response.text
    topics = response.json()
    ids = {topic["id"] for topic in topics}
    assert {"what-is", "modules", "pricing", "payment"} <= ids
    assert all(topic["sample_question"] for topic in topics)


# Batch #25: the sales bot answers from Mathur's 7 types, not the
# old 4 categories, and explains the IMT reading — published
# mapping only, no invented figures.
_MATHUR7_VI = (
    "Lén lút",
    "Gấp gáp",
    "Đánh lạc hướng",
    "Bằng chứng xã hội",
    "Khan hiếm",
    "Ép buộc hành động",
    "Cản trở",
)
_MATHUR7_EN = (
    "Sneaking",
    "Urgency",
    "Misdirection",
    "Social Proof",
    "Scarcity",
    "Forced Action",
    "Obstruction",
)


def test_public_dark_patterns_lists_mathur7_vi(client):
    response = _ask(client, "Dark pattern được phát hiện như thế nào?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True
    assert body["topic"] == "dark-patterns"
    assert "7 loại" in body["answer"]
    assert "Mathur" in body["answer"]
    for label in _MATHUR7_VI:
        assert label in body["answer"], label
    # The old 4-category wording is gone.
    assert "4 nhóm" not in body["answer"]
    assert "Chi phí ẩn" not in body["answer"]
    assert "Chọn trước" not in body["answer"]


def test_public_dark_patterns_lists_mathur7_en(client):
    response = _ask(client, "How are dark patterns detected?", language="en")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True
    assert body["topic"] == "dark-patterns"
    for label in _MATHUR7_EN:
        assert label in body["answer"], label
    assert "Hidden Costs" not in body["answer"]
    assert "Preselection" not in body["answer"]


def test_public_imt_question_answers_published_mapping_only(client):
    response = _ask(client, "IMT là gì?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True
    assert body["topic"] == "imt-principles"
    assert "Witte" in body["answer"]
    assert "Khan hiếm" in body["answer"]
    assert "Lén lút" in body["answer"]
    # The other five categories' mapping is a proposal, said as such.
    assert "chỉ là đề xuất" in body["answer"]


def test_public_message_validation(client):
    assert _ask(client, "").status_code == 422
    assert _ask(client, "x" * 1001).status_code == 422
    assert _ask(client, "giá?", language="fr").status_code == 422


def test_public_rate_limit(client):
    # Reset the in-memory counter so earlier tests in this module
    # (same TestClient IP) do not leak into this check.
    chat_api._rate_limit_hits.clear()
    for _ in range(30):
        response = _ask(client, "TrustCheckout là gì?")
        assert response.status_code == 200, response.text
    limited = _ask(client, "TrustCheckout là gì?")
    assert limited.status_code == 429, limited.text
    chat_api._rate_limit_hits.clear()


# ---------------------------------------------------------------------------
# Authenticated product assistant
# ---------------------------------------------------------------------------


def _seeded_org(client, monkeypatch):
    """Org with 10 findings (PR-01 + SC-01 confirmed), 30 events,
    one TRS assessment and 7 recommendations — the Phase 13 demo
    fixture (TRS 66.2441 High under TRS-1.1)."""
    org, website, job, dataset, owner_email = _setup(client, monkeypatch)
    _confirm_findings(client, org["id"], {"PR-01", "SC-01"})
    compute = _compute(client, org["id"], website["id"])
    assert compute.status_code == 201, compute.text
    assert compute.json()["score"] == pytest.approx(66.2441, abs=0.001)
    generated = _generate(client, org["id"], website["id"])
    assert generated.status_code == 201, generated.text
    assert len(generated.json()["created"]) == 7, generated.json()
    return org, website, owner_email


def _assistant(client, org_id, message, **kwargs):
    return client.post(_assistant_url(org_id), json={"message": message, **kwargs})


def test_assistant_requires_authentication(client):
    response = _assistant(
        client, "00000000-0000-0000-0000-000000000000", "Tôi có bao nhiêu phát hiện?"
    )
    assert response.status_code == 401, response.text


def test_assistant_cross_org_is_hidden(client, monkeypatch):
    org, _, _ = _seeded_org(client, monkeypatch)
    other_client = login_as(client, unique_email("other"))
    other_org = create_org(other_client)
    response = _assistant(other_client, org["id"], "Tôi có bao nhiêu phát hiện?")
    assert response.status_code == 404, response.text
    # The other org's own assistant works (empty org, honest answer).
    empty = _assistant(other_client, other_org["id"], "Tôi có bao nhiêu phát hiện?")
    assert empty.status_code == 200, empty.text
    assert "chưa có phát hiện" in empty.json()["answer"]


def test_assistant_findings_count_from_real_data(client, monkeypatch):
    org, _, _ = _seeded_org(client, monkeypatch)
    response = _assistant(client, org["id"], "Tôi có bao nhiêu phát hiện dark pattern?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True
    assert body["intent"] == "findings"
    assert "10 phát hiện" in body["answer"]
    # Batch #25: categories render with their Vietnamese label,
    # not the raw code ("Khan hiếm", not "scarcity") — and the
    # counts follow RULES_VERSION 7.0 (Mathur 7: hidden costs are
    # sneaking, preselection is forced_action, countdown is urgency).
    assert "khan hiếm: 2" in body["answer"].lower()
    assert "lén lút: 4" in body["answer"].lower()
    assert "gấp gáp: 1" in body["answer"].lower()
    assert "ép buộc hành động: 3" in body["answer"].lower()
    assert "scarcity:" not in body["answer"].lower()
    assert body["sources"] == ["dark_pattern.findings"]


def test_assistant_findings_uses_english_labels(client, monkeypatch):
    org, _, _ = _seeded_org(client, monkeypatch)
    response = _assistant(
        client, org["id"], "How many dark pattern findings do I have?", language="en"
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["matched"] is True
    assert body["intent"] == "findings"
    assert "10 dark-pattern findings" in body["answer"]
    assert "Scarcity: 2" in body["answer"]
    assert "Sneaking: 4" in body["answer"]
    assert "Urgency: 1" in body["answer"]
    assert "Forced action: 3" in body["answer"]


def test_assistant_trs_score_from_real_assessment(client, monkeypatch):
    org, _, _ = _seeded_org(client, monkeypatch)
    response = _assistant(client, org["id"], "Điểm rủi ro TRS của tôi là bao nhiêu?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == "risk"
    assert "66.2441" in body["answer"]
    assert "(high)" in body["answer"]  # band is stored lowercase


def test_assistant_top_abandonment_step(client, monkeypatch):
    org, _, _ = _seeded_org(client, monkeypatch)
    response = _assistant(client, org["id"], "Bước nào làm mất nhiều khách nhất?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == "funnel"
    assert "Added to Cart" in body["answer"]
    assert "20.0%" in body["answer"]  # overall conversion 2/10


def test_assistant_websites_suggestion(client, monkeypatch):
    org, website, _ = _seeded_org(client, monkeypatch)
    response = _assistant(client, org["id"], "Tôi có bao nhiêu website?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == "websites"
    assert "1 website" in body["answer"]
    assert website["name"] in body["answer"]


def test_assistant_top_recommendations(client, monkeypatch):
    org, _, _ = _seeded_org(client, monkeypatch)
    response = _assistant(client, org["id"], "Cho tôi xem các khuyến nghị hàng đầu")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == "recommendations"
    assert "BPS" in body["answer"]
    assert body["answer"].count("BPS") == 3  # top 3 only


def test_assistant_current_plan_is_free_by_default(client, monkeypatch):
    org, _, _ = _seeded_org(client, monkeypatch)
    response = _assistant(client, org["id"], "Gói hiện tại của tôi là gì?")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == "plan"
    assert "Free" in body["answer"]
    assert "0 ₫" in body["answer"]


def test_assistant_empty_org_answers_no_data_honestly(client):
    _, org, _ = authed_org(client)
    risk = _assistant(client, org["id"], "Điểm TRS của tôi là bao nhiêu?")
    assert risk.status_code == 200, risk.text
    assert "Chưa có đánh giá rủi ro" in risk.json()["answer"]
    funnel = _assistant(client, org["id"], "Funnel của tôi thế nào?")
    assert funnel.status_code == 200, funnel.text
    assert "chưa có website" in funnel.json()["answer"]
    recs = _assistant(client, org["id"], "Có khuyến nghị nào không?")
    assert recs.status_code == 200, recs.text
    assert "chưa có khuyến nghị" in recs.json()["answer"]


def test_assistant_out_of_scope_is_honest(client, monkeypatch):
    org, _, _ = _seeded_org(client, monkeypatch)
    response = _assistant(client, org["id"], "Món ăn ngon nhất Hà Nội là gì?")
    assert response.status_code == 200, response.text
    assert response.json()["matched"] is False
    assert "chưa hiểu" in response.json()["answer"]


def test_assistant_foreign_website_id_is_hidden(client, monkeypatch):
    org, website, owner_email = _seeded_org(client, monkeypatch)
    _, other_org, _ = authed_org(client, unique_email("second-owner"))
    other_website = create_website(client, other_org["id"])
    # Log back in as the first org's owner: the caller must be a
    # member of org 1, so the 404 can only come from the foreign website.
    login(client, owner_email)
    response = _assistant(
        client,
        org["id"],
        "Funnel của tôi thế nào?",
        website_id=other_website["website"]["id"],
    )
    assert response.status_code == 404, response.text


def test_assistant_greeting(client, monkeypatch):
    org, _, _ = _seeded_org(client, monkeypatch)
    response = _assistant(client, org["id"], "Xin chào")
    assert response.status_code == 200, response.text
    assert response.json()["intent"] == "greeting"
