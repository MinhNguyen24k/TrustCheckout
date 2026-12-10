"""Chatbot services — deterministic retrieval/matching, no LLM.

Two bots, one matching approach:

- Public sales bot: answers ONLY from the curated knowledge base
  (``app/data/sales_knowledge_base.json``) plus the live plan table
  for pricing, so it can never quote a stale price. Out-of-scope
  questions get an honest "I don't have that information" fallback.
- Authenticated product assistant: answers about the caller's OWN
  organization by calling the real service layer. Every number in an
  answer comes from a real query; when there is no data the answer
  says so instead of inventing a figure. Org scoping is enforced by
  the router (``require_permission``) and by the service calls, which
  are all org-scoped — the assistant never sees another org's data.

No LLM API key is required: matching is keyword scoring over
diacritic-stripped text (Vietnamese and English), so "gia goi"
matches "giá gói". An optional Gemini layer
(``app/services/gemini_client.py``) sits on top of the same
retrieval: ``answer_public_with_gemini`` /
``answer_assistant_with_gemini`` send the rule-based context to
Gemini and fall back silently to the rule-based answer when Gemini
is not configured or the call fails. Grounded-then-AI: Gemini only
ever sees context the rule-based layer already produced, and the
system prompt forbids inventing numbers, prices or features.
"""

from __future__ import annotations

import json
import re
import unicodedata
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditJob
from app.models.identity import Organization, OrganizationMember
from app.models.recommendations import Recommendation
from app.models.risk import RiskAssessment
from app.models.website import Website
from app.services import (
    audit_service,
    billing_service,
    detection_service,
    gemini_client,
    journey_service,
    overview_service,
    process_mining_service,
    website_service,
)
from app.services.report_service import CATEGORY_LABELS

KB_PATH = Path(__file__).resolve().parent.parent / "data" / "sales_knowledge_base.json"

# ---------------------------------------------------------------------------
# Text matching
# ---------------------------------------------------------------------------


def normalize(text: str) -> str:
    """Lowercase + strip Vietnamese diacritics + collapse whitespace, so
    keyword matching works with or without accents ("gia" = "giá").
    ``đ`` has no NFKD decomposition, so fold it to ``d`` by hand —
    otherwise "bắt đầu" would normalize to "bat đau" and never match
    the keyword "bat dau"."""
    decomposed = unicodedata.normalize("NFKD", text.lower())
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    stripped = stripped.replace("đ", "d")
    return re.sub(r"\s+", " ", stripped).strip()


def _score(normalized_message: str, keywords: list[str]) -> int:
    """Keyword hits. Long keywords score on substring match; short
    keywords (3 characters or fewer, e.g. "hi", "the", "phi") only
    score on a whole-word match, so they cannot fire inside another
    word ("nhieu" must not match "hi"). Longer keywords score more,
    so a specific phrase beats a generic word."""
    score = 0
    for keyword in keywords:
        if not keyword:
            continue
        if len(keyword) <= 3:
            if re.search(rf"\b{re.escape(keyword)}\b", normalized_message):
                score += 1
        elif keyword in normalized_message:
            score += 1 + len(keyword) // 8
    return score


def _strip_brand(normalized_message: str) -> str:
    """Remove the product name before matching: "checkout" is part
    of "TrustCheckout", so without this every question mentioning
    the product would match the checkout/funnel keywords."""
    return normalized_message.replace("trustcheckout", " ").strip()


# ---------------------------------------------------------------------------
# Public sales bot
# ---------------------------------------------------------------------------

_KB: dict | None = None


def _load_kb() -> list[dict]:
    global _KB
    if _KB is None:
        with open(KB_PATH, encoding="utf-8") as handle:
            data = json.load(handle)
        entries = []
        for entry in data["entries"]:
            entries.append(
                {
                    **entry,
                    "_keywords_vi": [normalize(k) for k in entry["keywords_vi"]],
                    "_keywords_en": [normalize(k) for k in entry["keywords_en"]],
                }
            )
        _KB = entries
    return _KB


def public_topics(lang: str = "vi") -> list[dict]:
    topics = []
    for entry in _load_kb():
        topics.append(
            {
                "id": entry["id"],
                "topic": entry["topic"],
                "sample_question": entry[f"sample_question_{lang}"],
            }
        )
    topics.append(
        {
            "id": "pricing",
            "topic": "pricing",
            "sample_question": (
                "Các gói giá bao nhiêu?" if lang == "vi" else "How much are the plans?"
            ),
        }
    )
    return topics


CONTACT_LINE = {
    "vi": "Liên hệ Zalo / SĐT: 0355359297 — https://zalo.me/0355359297",
    "en": "Contact via Zalo / phone: 0355359297 — https://zalo.me/0355359297",
}

FALLBACK = {
    "vi": (
        "Tôi chưa có thông tin này. Tôi chỉ trả lời được về TrustCheckout — "
        "sản phẩm là gì, 12 module, các gói giá, thanh toán SePay, cách xác minh "
        "website, kiểm toán và phát hiện dark pattern. Bạn thử hỏi một trong các "
        "câu gợi ý nhé.\n\n" + CONTACT_LINE["vi"]
    ),
    "en": (
        "I don't have that information. I can only answer about TrustCheckout — "
        "what the product is, the 12 modules, pricing plans, SePay payment, "
        "how website verification, audits and dark-pattern detection work. "
        "Please try one of the suggested questions.\n\n" + CONTACT_LINE["en"]
    ),
}

_PRICING_KEYWORDS = {
    "vi": ["goi", "phi", "bao nhieu", "thanh toan goi", "mua goi", "plan", "price"],
    "en": ["price", "pricing", "plan", "cost", "how much", "subscription", "fee"],
}

_PLAN_KEYWORDS = {
    "free": ["free", "mien phi"],
    "starter": ["starter"],
    "growth": ["growth"],
    "enterprise": ["enterprise"],
}


def _format_vnd(price: int, lang: str) -> str:
    grouped = f"{price:,}"
    if lang == "vi":
        grouped = grouped.replace(",", ".")
    return f"{grouped} ₫"


def _pricing_answer(
    lang: str, plan_code: str | None, hidden_codes: frozenset[str] | None = None
) -> str:
    """Pricing comes from the live plan table (the single source of
    truth in ``billing_service.PLANS``), never from the static KB, so
    the bot can never quote a stale price. Prices are sample prices,
    labelled as such. Batch 26.68: ``hidden_codes`` are the plan
    codes the platform admin hid — a hidden plan is left out of
    the list, and asking about one by name answers that it is no
    longer available instead of quoting its price."""
    hidden = hidden_codes or frozenset()
    plans = billing_service.PLANS

    # Batch 26.28: plan limits are organizations + browser
    # scans/month. Every organization registers at most 1 website
    # regardless of plan, and audits have no monthly limit.
    def _limits(spec: dict) -> str:
        orgs = spec["max_organizations"]
        scans = spec["max_browser_scans_per_month"]
        if lang == "vi":
            orgs_text = "không giới hạn tổ chức" if orgs is None else f"tối đa {orgs} tổ chức"
            scans_text = (
                "không giới hạn lượt quét trình duyệt"
                if scans is None
                else f"{scans} lượt quét trình duyệt/tháng"
            )
        else:
            orgs_text = (
                "unlimited organizations"
                if orgs is None
                else f"up to {orgs} organization" + ("s" if orgs != 1 else "")
            )
            scans_text = (
                "unlimited browser scans"
                if scans is None
                else f"{scans} browser scan" + ("s" if scans != 1 else "") + "/month"
            )
        return f"{orgs_text}, {scans_text}"

    if plan_code is not None:
        spec = plans[plan_code]
        if plan_code in hidden:
            if lang == "vi":
                return (
                    f"Gói {spec['name']} hiện không còn bán nữa. "
                    "Bạn có thể xem các gói đang bán trên trang giá của TrustCheckout."
                )
            return (
                f"The {spec['name']} plan is no longer available. "
                "You can see the plans currently on sale on the TrustCheckout pricing page."
            )
        if lang == "vi":
            return (
                f"Gói {spec['name']}: {_format_vnd(spec['price_monthly_vnd'], lang)}/tháng "
                f"(giá mẫu) — {_limits(spec)}; mỗi tổ chức đăng ký tối đa 1 website, "
                f"audit không giới hạn theo gói. "
                f"{spec['description']} Tính năng: {', '.join(spec['features'])}."
            )
        return (
            f"The {spec['name']} plan costs {_format_vnd(spec['price_monthly_vnd'], lang)}/month "
            f"(sample price) — {_limits(spec)}; each organization registers at most "
            f"1 website and audits have no monthly limit. "
            f"{spec['description']} Features: {', '.join(spec['features'])}."
        )
    lines = []
    for code in ("free", "starter", "growth", "enterprise"):
        if code in hidden:
            continue
        spec = plans[code]
        lines.append(
            f"- {spec['name']}: {_format_vnd(spec['price_monthly_vnd'], lang)}/month, "
            f"{_limits(spec)}"
        )
    if not lines:
        if lang == "vi":
            return "Hiện không có gói nào đang bán. Bạn liên hệ Zalo 0355359297 để được tư vấn."
        return "No plans are currently on sale. Contact us via Zalo 0355359297."
    if lang == "vi":
        return (
            f"TrustCheckout có {len(lines)} gói (giá mẫu, tính theo tháng; mỗi tổ chức "
            "đăng ký tối đa 1 website, audit không giới hạn theo gói):\n"
            + "\n".join(lines)
            + "\nBạn mua gói qua chuyển khoản SePay; trạng thái Paid chỉ được kích hoạt khi "
            "backend xác minh webhook từ SePay. Hỏi tên một gói cụ thể để xem chi tiết."
        )
    return (
        f"TrustCheckout has {len(lines)} plans (sample prices, per month; each organization "
        "registers at most 1 website and audits have no monthly limit):\n"
        + "\n".join(lines)
        + "\nYou buy a plan through SePay bank transfer; Paid status is only activated once "
        "the backend verifies SePay's webhook. Ask about one plan by name for details."
    )


def answer_public(
    message: str, lang: str = "vi", hidden_codes: frozenset[str] | None = None
) -> dict:
    """Answer a public sales question. Returns {answer, topic, matched}."""
    lang = lang if lang in ("vi", "en") else "vi"
    normalized = _strip_brand(normalize(message))

    # Pricing first: it is dynamic (live plan table), not in the KB.
    pricing_score = _score(normalized, _PRICING_KEYWORDS[lang])
    plan_code = None
    for code, keywords in _PLAN_KEYWORDS.items():
        if _score(normalized, keywords) > 0:
            plan_code = code
            break
    if pricing_score > 0 or plan_code is not None:
        return {
            "answer": _pricing_answer(lang, plan_code, hidden_codes),
            "topic": "pricing",
            "matched": True,
        }

    best: dict | None = None
    best_score = 0
    for entry in _load_kb():
        score = _score(normalized, entry["_keywords_vi"] + entry["_keywords_en"])
        if score > best_score:
            best, best_score = entry, score
    if best is not None and best_score > 0:
        return {
            "answer": best[f"answer_{lang}"],
            "topic": best["topic"],
            "matched": True,
        }
    return {"answer": FALLBACK[lang], "topic": None, "matched": False}


# ---------------------------------------------------------------------------
# Gemini layer — grounded-then-AI (optional, silent rule-based fallback)
# ---------------------------------------------------------------------------

SYSTEM_PROMPT_VI = (
    "Bạn là trợ lý ảo của TrustCheckout. Chỉ trả lời dựa trên ngữ cảnh "
    "được cung cấp dưới đây. Không được bịa số liệu, giá, tính năng hay "
    "thông tin không có trong ngữ cảnh. Nếu ngữ cảnh không có thông tin "
    "để trả lời, hãy nói thẳng là bạn không có thông tin đó và gợi ý "
    "người dùng hỏi về TrustCheckout hoặc liên hệ Zalo 0355359297. "
    "Trả lời bằng tiếng Việt, ngắn gọn và tự nhiên, tối đa khoảng 5 câu "
    "trừ khi cần liệt kê."
)

SYSTEM_PROMPT_EN = (
    "You are the TrustCheckout virtual assistant. Answer ONLY from the "
    "context provided below. Never invent numbers, prices, features or "
    "any information not present in the context. If the context does not "
    "contain the information needed to answer, say plainly that you do "
    "not have that information and suggest the user ask about "
    "TrustCheckout or contact Zalo 0355359297. Reply in English, briefly "
    "and naturally, in at most about 5 sentences unless a list is needed."
)


def build_public_context(
    message: str, lang: str = "vi", hidden_codes: frozenset[str] | None = None
) -> str:
    """Grounded context for the public bot: the most relevant KB
    entries for ``message`` (at most 3, by the same keyword scoring
    as ``answer_public``) plus the full live pricing table. No
    organization data is ever included here."""
    lang = lang if lang in ("vi", "en") else "vi"
    normalized = _strip_brand(normalize(message))
    scored = [
        (_score(normalized, entry["_keywords_vi"] + entry["_keywords_en"]), entry)
        for entry in _load_kb()
    ]
    scored.sort(key=lambda item: item[0], reverse=True)
    top = [entry for score, entry in scored[:3] if score > 0]
    if not top:
        top = _load_kb()[:3]
    sections = [f"[{entry['topic']}]\n{entry[f'answer_{lang}']}" for entry in top]
    sections.append(f"[pricing]\n{_pricing_answer(lang, None, hidden_codes)}")
    return "\n\n".join(sections)


async def answer_public_with_gemini(
    message: str, lang: str = "vi", hidden_codes: frozenset[str] | None = None
) -> dict:
    """Public answer via Gemini when configured, else rule-based.

    Returns the same shape as ``answer_public`` plus ``"source"``:
    ``"gemini"`` or ``"rule_based"``. Unmatched messages (the honest
    fallback) never call Gemini, to save quota.
    """
    lang = lang if lang in ("vi", "en") else "vi"
    rule = answer_public(message, lang, hidden_codes)
    if not rule["matched"]:
        return {**rule, "source": "rule_based"}
    context = build_public_context(message, lang, hidden_codes)
    text = await gemini_client.generate_reply(
        system_prompt=SYSTEM_PROMPT_VI if lang == "vi" else SYSTEM_PROMPT_EN,
        context=context,
        message=message,
        lang=lang,
    )
    if text:
        return {
            "answer": text,
            "topic": rule["topic"],
            "matched": True,
            "source": "gemini",
        }
    return {**rule, "source": "rule_based"}


# ---------------------------------------------------------------------------
# Authenticated product assistant
# ---------------------------------------------------------------------------

_ASSISTANT_FALLBACK = {
    "vi": (
        "Tôi chưa hiểu câu hỏi này. Tôi có thể trả lời về dữ liệu của tổ chức bạn: "
        "số phát hiện dark pattern, điểm rủi ro TRS, bước funnel nào mất nhiều "
        "khách nhất, các khuyến nghị hàng đầu, gói hiện tại, website và audit. "
        "Bạn thử hỏi, ví dụ: 'Tôi có bao nhiêu phát hiện?'"
    ),
    "en": (
        "I didn't understand that question. I can answer about your organization's "
        "data: dark-pattern finding counts, the TRS risk score, which funnel step "
        "loses the most customers, top recommendations, your current plan, "
        "websites and audits. Try, for example: 'How many findings do I have?'"
    ),
}

_GREETING = {
    "vi": (
        "Chào bạn, tôi là trợ lý của TrustCheckout. Tôi trả lời dựa trên dữ liệu "
        "thật của tổ chức bạn: số phát hiện dark pattern, điểm TRS, funnel, "
        "khuyến nghị, gói hiện tại, website và audit. Bạn muốn hỏi gì?"
    ),
    "en": (
        "Hello, I'm the TrustCheckout assistant. I answer from your organization's "
        "real data: dark-pattern finding counts, the TRS score, the funnel, "
        "recommendations, your current plan, websites and audits. What would "
        "you like to know?"
    ),
}

# intent -> (vietnamese keywords, english keywords)
_INTENTS: list[tuple[str, list[str], list[str]]] = [
    ("findings", ["phat hien", "dark pattern", "mau toi"], ["finding", "dark pattern"]),
    ("risk", ["trs", "rui ro", "diem rui ro"], ["trs", "risk"]),
    (
        "funnel",
        [
            "funnel",
            "pheu",
            "bo gio",
            "chuyen doi",
            "checkout",
            "roi",
            "hanh trinh",
            "mat khach",
            "buoc",
        ],
        [
            "funnel",
            "abandon",
            "conversion",
            "checkout",
            "drop-off",
            "dropoff",
            "step",
            "loses",
            "journey",
        ],
    ),
    ("recommendations", ["khuyen nghi", "goi y"], ["recommendation", "suggestion", "improve"]),
    ("plan", ["goi", "gia", "thanh toan", "phi"], ["plan", "subscription", "price", "billing"]),
    ("websites", ["website", "trang web"], ["website", "site"]),
    ("audits", ["audit", "kiem toan"], ["audit"]),
    (
        "process_mining",
        ["process mining", "fitness", "do phu hop", "luong"],
        ["process mining", "fitness", "conformance"],
    ),
    ("overview", ["tong quan", "tom tat", "tong hop"], ["overview", "summary"]),
    ("greeting", ["xin chao", "chao", "hello", "hi"], ["hello", "hi", "hey"]),
]


async def _choose_website(
    db: AsyncSession, org: Organization, website_id: uuid.UUID | None
) -> Website | None:
    if website_id is not None:
        return await website_service.get_website(db, org.id, website_id)
    rows = await db.execute(
        select(Website)
        .where(Website.organization_id == org.id)
        .order_by(Website.created_at.asc())
        .limit(1)
    )
    return rows.scalars().first()


def _fmt_score(score: float | None) -> str:
    return "n/a" if score is None else f"{score:.4f}"


async def _answer_findings(db: AsyncSession, org: Organization, lang: str) -> dict:
    counts = await detection_service.finding_counts_by_category(db, org.id)
    total = counts["total"]
    if total == 0:
        answer = (
            "Tổ chức của bạn chưa có phát hiện dark pattern nào."
            if lang == "vi"
            else "Your organization has no dark-pattern findings yet."
        )
    else:
        # Categories render with their VI/EN label (batch #25:
        # Mathur 7 + the 2 deprecated legacy ones, shared with the
        # report service so the two surfaces never drift); unknown
        # codes fall back to the raw code, never a crash. Zero-count
        # categories are omitted — a category with no findings adds
        # nothing to "how many findings do I have".
        by_category = ", ".join(
            f"{CATEGORY_LABELS.get(category, {'vi': category, 'en': category})[lang]}: {count}"
            for category, count in counts["by_category"].items()
            if count > 0
        )
        by_status = ", ".join(f"{status}: {count}" for status, count in counts["by_status"].items())
        if lang == "vi":
            answer = (
                f"Tổ chức của bạn có {total} phát hiện dark pattern. "
                f"Theo nhóm: {by_category}. Theo trạng thái: {by_status}."
            )
        else:
            answer = (
                f"Your organization has {total} dark-pattern findings. "
                f"By category: {by_category}. By status: {by_status}."
            )
    return {"answer": answer, "sources": ["dark_pattern.findings"]}


async def _answer_risk(db: AsyncSession, org: Organization, lang: str) -> dict:
    rows = await db.execute(
        select(RiskAssessment)
        .where(RiskAssessment.organization_id == org.id)
        .order_by(RiskAssessment.computed_at.desc())
        .limit(1)
    )
    assessment = rows.scalars().first()
    if assessment is None:
        answer = (
            "Chưa có đánh giá rủi ro nào cho tổ chức của bạn. "
            "Hãy chạy tính toán rủi ro cho một website trước."
            if lang == "vi"
            else "There is no risk assessment for your organization yet. "
            "Compute a risk assessment for one of your websites first."
        )
    else:
        if lang == "vi":
            answer = (
                f"Điểm rủi ro TRS mới nhất của tổ chức bạn là "
                f"{_fmt_score(assessment.score)} ({assessment.band}), "
                f"tính ngày {assessment.computed_at.date().isoformat()} "
                f"cho website {assessment.website_id}."
            )
        else:
            answer = (
                f"Your organization's latest TRS risk score is "
                f"{_fmt_score(assessment.score)} ({assessment.band}), "
                f"computed on {assessment.computed_at.date().isoformat()} "
                f"for website {assessment.website_id}."
            )
    return {"answer": answer, "sources": ["risk.latest_assessment"]}


async def _answer_funnel(
    db: AsyncSession, org: Organization, website_id: uuid.UUID | None, lang: str
) -> dict:
    website = await _choose_website(db, org, website_id)
    if website is None:
        answer = (
            "Tổ chức của bạn chưa có website nào, nên chưa có funnel để phân tích."
            if lang == "vi"
            else "Your organization has no websites yet, so there is no funnel to analyse."
        )
        return {"answer": answer, "sources": ["journey.funnel"]}
    body = await journey_service.compute_journey(db, org.id, website.id, None, None, None, 30)
    totals = body["totals"]
    if totals["total_sessions"] == 0:
        answer = (
            f"Website {website.name} chưa có dữ liệu sự kiện nào, nên chưa tính được funnel."
            if lang == "vi"
            else f"Website {website.name} has no event data yet, so no funnel can be computed."
        )
        return {"answer": answer, "sources": ["journey.funnel"]}
    steps = " → ".join(f"{step['activity']}: {step['sessions_reached']}" for step in body["funnel"])
    top = body["abandonment"]["top_abandonment_step"]
    overall = body["funnel"][-1]["overall_conversion"]
    if lang == "vi":
        answer = (
            f"Funnel của website {website.name} ({totals['total_sessions']} phiên): {steps}. "
            f"Tỷ lệ hoàn tất tổng thể: {overall:.1%}. "
            f"Bước khách không tiếp tục nhiều nhất: {top if top else 'chưa xác định được'}."
        )
    else:
        answer = (
            f"Funnel for website {website.name} ({totals['total_sessions']} sessions): {steps}. "
            f"Overall completion rate: {overall:.1%}. "
            f"Step losing the most customers: {top if top else 'no step loses customers'}."
        )
    return {"answer": answer, "sources": ["journey.funnel"]}


async def _answer_recommendations(db: AsyncSession, org: Organization, lang: str) -> dict:
    rows = await db.execute(
        select(Recommendation)
        .where(Recommendation.organization_id == org.id)
        .order_by(Recommendation.bps_score.is_(None), Recommendation.bps_score.desc())
        .limit(3)
    )
    recs = rows.scalars().all()
    if not recs:
        answer = (
            "Tổ chức của bạn chưa có khuyến nghị nào. Khuyến nghị được sinh ra từ "
            "phát hiện dark pattern đã xác nhận, bước khách không tiếp tục "
            "trong phễu và điểm nghẽn."
            if lang == "vi"
            else "Your organization has no recommendations yet. Recommendations are "
            "generated from confirmed dark-pattern findings, funnel drop-off steps "
            "and bottlenecks."
        )
    else:
        lines = [f"- {rec.title} (BPS {_fmt_score(rec.bps_score)}, {rec.priority})" for rec in recs]
        if lang == "vi":
            answer = "Các khuyến nghị hàng đầu của tổ chức bạn:\n" + "\n".join(lines)
        else:
            answer = "Your organization's top recommendations:\n" + "\n".join(lines)
    return {"answer": answer, "sources": ["recommendations.top"]}


async def _answer_plan(db: AsyncSession, org: Organization, lang: str) -> dict:
    entitlements = await billing_service.get_entitlements(db, org.id)
    plan = entitlements["plan"]
    scans_limit = (
        "unlimited (fair use)"
        if entitlements["browser_scans_limit"] is None
        else str(entitlements["browser_scans_limit"])
    )
    if lang == "vi":
        answer = (
            f"Gói hiện tại của tổ chức bạn là {plan.name} "
            f"({_format_vnd(plan.price_monthly_vnd, lang)}/tháng, giá mẫu). "
            f"Đã dùng {entitlements['websites_used']}/{entitlements['websites_limit']} website "
            f"và {entitlements['browser_scans_used_this_month']}/{scans_limit} "
            f"lượt quét trình duyệt trong tháng này. Audit không giới hạn theo gói."
        )
    else:
        answer = (
            f"Your organization's current plan is {plan.name} "
            f"({_format_vnd(plan.price_monthly_vnd, lang)}/month, sample price). "
            f"You have used {entitlements['websites_used']}/"
            f"{entitlements['websites_limit']} website "
            f"and {entitlements['browser_scans_used_this_month']}/{scans_limit} "
            f"browser scans this month. Audits have no monthly limit."
        )
    return {"answer": answer, "sources": ["billing.entitlements"]}


async def _answer_websites(db: AsyncSession, org: Organization, lang: str) -> dict:
    rows = await db.execute(
        select(Website)
        .where(Website.organization_id == org.id)
        .order_by(Website.created_at.asc())
        .limit(5)
    )
    websites = rows.scalars().all()
    if not websites:
        answer = (
            "Tổ chức của bạn chưa đăng ký website nào."
            if lang == "vi"
            else "Your organization has no registered websites yet."
        )
    else:
        verified = sum(1 for w in websites if w.status.value == "verified")
        listing = ", ".join(f"{w.name} ({w.status.value})" for w in websites)
        if lang == "vi":
            answer = (
                f"Tổ chức của bạn có {len(websites)} website ({verified} đã xác minh): {listing}."
            )
        else:
            answer = (
                f"Your organization has {len(websites)} websites ({verified} verified): {listing}."
            )
    return {"answer": answer, "sources": ["websites.list"]}


async def _answer_audits(db: AsyncSession, org: Organization, lang: str) -> dict:
    count = await audit_service.count_audits_for_org(db, org.id)
    rows = await db.execute(
        select(AuditJob)
        .where(AuditJob.organization_id == org.id)
        .order_by(AuditJob.created_at.desc())
        .limit(1)
    )
    latest = rows.scalars().first()
    if count == 0 or latest is None:
        answer = (
            "Tổ chức của bạn chưa chạy audit nào."
            if lang == "vi"
            else "Your organization has not run any audits yet."
        )
    else:
        if lang == "vi":
            answer = (
                f"Tổ chức của bạn đã chạy {count} audit. "
                f"Audit gần nhất: {latest.status.value} "
                f"(tạo ngày {latest.created_at.date().isoformat()})."
            )
        else:
            answer = (
                f"Your organization has run {count} audits. "
                f"Latest audit: {latest.status.value} "
                f"(created {latest.created_at.date().isoformat()})."
            )
    return {"answer": answer, "sources": ["audits.list"]}


async def _answer_process_mining(
    db: AsyncSession, org: Organization, website_id: uuid.UUID | None, lang: str
) -> dict:
    website = await _choose_website(db, org, website_id)
    if website is None:
        answer = (
            "Tổ chức của bạn chưa có website nào, nên chưa có dữ liệu process mining."
            if lang == "vi"
            else "Your organization has no websites yet, so there is no process-mining data."
        )
        return {"answer": answer, "sources": ["process_mining.conformance"]}
    body = await process_mining_service.compute_process_mining(
        db, org.id, website.id, None, None, None, None
    )
    conformance = body["conformance"]
    if conformance["total_cases"] == 0:
        answer = (
            f"Website {website.name} chưa có dữ liệu sự kiện nào, "
            "nên chưa tính được process mining."
            if lang == "vi"
            else f"Website {website.name} has no event data yet, "
            "so process mining cannot be computed."
        )
        return {"answer": answer, "sources": ["process_mining.conformance"]}
    fitness = conformance["overall_fitness"]
    slowest = body["bottlenecks"]["slowest_transition"]
    if lang == "vi":
        answer = (
            f"Process mining của website {website.name}: "
            f"độ phù hợp (fitness) {_fmt_score(fitness)} trên "
            f"{conformance['total_cases']} trường hợp, "
            f"{conformance['conforming_cases']} trường hợp khớp funnel chuẩn. "
            f"Điểm nghẽn chậm nhất: {slowest['from_activity']} → {slowest['to_activity']} "
            f"(trung vị {slowest['median_seconds']} giây)."
            if slowest
            else f"Process mining của website {website.name}: "
            f"độ phù hợp (fitness) {_fmt_score(fitness)} trên "
            f"{conformance['total_cases']} trường hợp, "
            f"{conformance['conforming_cases']} trường hợp khớp funnel chuẩn."
        )
    else:
        answer = (
            f"Process mining for website {website.name}: "
            f"overall fitness {_fmt_score(fitness)} across "
            f"{conformance['total_cases']} cases, "
            f"{conformance['conforming_cases']} conforming to the standard funnel. "
            f"Slowest bottleneck: {slowest['from_activity']} → {slowest['to_activity']} "
            f"(median {slowest['median_seconds']} seconds)."
            if slowest
            else f"Process mining for website {website.name}: "
            f"overall fitness {_fmt_score(fitness)} across "
            f"{conformance['total_cases']} cases, "
            f"{conformance['conforming_cases']} conforming to the standard funnel."
        )
    return {"answer": answer, "sources": ["process_mining.conformance"]}


async def _answer_overview(db: AsyncSession, org: Organization, lang: str) -> dict:
    overview = await overview_service.get_overview(db, org)
    websites = overview["websites"]
    modules = overview["modules"]
    if lang == "vi":
        answer = (
            f"Tổng quan tổ chức {org.name}: {websites['total']} website "
            f"({websites['verified']} đã xác minh), {overview['members']['total']} thành viên, "
            f"{modules['dark_patterns']['count']} phát hiện dark pattern, "
            f"{modules['customer_journey']['count']} phiên hành trình, "
            f"{modules['risk_assessments']['count']} đánh giá rủi ro, "
            f"{modules['recommendations']['count']} khuyến nghị."
        )
    else:
        answer = (
            f"Overview of {org.name}: {websites['total']} websites "
            f"({websites['verified']} verified), {overview['members']['total']} members, "
            f"{modules['dark_patterns']['count']} dark-pattern findings, "
            f"{modules['customer_journey']['count']} journey sessions, "
            f"{modules['risk_assessments']['count']} risk assessments, "
            f"{modules['recommendations']['count']} recommendations."
        )
    return {"answer": answer, "sources": ["overview.summary"]}


_HANDLERS = {
    "findings": _answer_findings,
    "risk": _answer_risk,
    "recommendations": _answer_recommendations,
    "plan": _answer_plan,
    "websites": _answer_websites,
    "audits": _answer_audits,
    "overview": _answer_overview,
}


async def answer_assistant(
    db: AsyncSession,
    org: Organization,
    member: OrganizationMember,
    message: str,
    lang: str = "vi",
    website_id: uuid.UUID | None = None,
) -> dict:
    """Answer an authenticated question about the caller's own org.

    ``member`` is accepted (and required by the router) so the
    assistant is only ever reachable by an org member; Viewer members
    only reach read-only handlers, which is every handler here.
    """
    lang = lang if lang in ("vi", "en") else "vi"
    normalized = _strip_brand(normalize(message))

    best_intent: str | None = None
    best_score = 0
    for intent, keywords_vi, keywords_en in _INTENTS:
        score = _score(normalized, keywords_vi + keywords_en)
        if score > best_score:
            best_intent, best_score = intent, score
    if best_intent is None or best_score == 0:
        return {
            "answer": _ASSISTANT_FALLBACK[lang],
            "intent": None,
            "matched": False,
            "sources": [],
        }
    if best_intent == "greeting":
        return {
            "answer": _GREETING[lang],
            "intent": "greeting",
            "matched": True,
            "sources": [],
        }
    if best_intent in ("funnel", "process_mining"):
        if best_intent == "funnel":
            result = await _answer_funnel(db, org, website_id, lang)
        else:
            result = await _answer_process_mining(db, org, website_id, lang)
        return {"intent": best_intent, "matched": True, **result}
    handler = _HANDLERS[best_intent]
    result = await handler(db, org, lang)
    return {"intent": best_intent, "matched": True, **result}


# ---------------------------------------------------------------------------
# Gemini layer — assistant (org-scoped context only)
# ---------------------------------------------------------------------------


def _detect_assistant_intent(message: str) -> str | None:
    """The same intent detection as ``answer_assistant``: best-scoring
    intent by keyword hits, or ``None`` when nothing matches."""
    normalized = _strip_brand(normalize(message))
    best_intent: str | None = None
    best_score = 0
    for intent, keywords_vi, keywords_en in _INTENTS:
        score = _score(normalized, keywords_vi + keywords_en)
        if score > best_score:
            best_intent, best_score = intent, score
    return best_intent


async def build_assistant_context(
    db: AsyncSession,
    org: Organization,
    message: str,
    lang: str = "vi",
    website_id: uuid.UUID | None = None,
) -> str:
    """Grounded context for the assistant: the answer(s) of the
    handler(s) matching the detected intent, plus always the org
    overview. Every handler is org-scoped already, so no other
    organization's data can leak into the context. Greetings carry
    no data and contribute no section."""
    lang = lang if lang in ("vi", "en") else "vi"
    intent = _detect_assistant_intent(message)
    sections: list[str] = []
    if intent in ("funnel", "process_mining"):
        if intent == "funnel":
            result = await _answer_funnel(db, org, website_id, lang)
        else:
            result = await _answer_process_mining(db, org, website_id, lang)
        sections.append(f"[{intent}]\n{result['answer']}")
    elif intent in _HANDLERS:
        result = await _HANDLERS[intent](db, org, lang)
        sections.append(f"[{intent}]\n{result['answer']}")
    overview = await _answer_overview(db, org, lang)
    sections.append(f"[overview]\n{overview['answer']}")
    return "\n\n".join(sections)


async def answer_assistant_with_gemini(
    db: AsyncSession,
    org: Organization,
    member: OrganizationMember,
    message: str,
    lang: str = "vi",
    website_id: uuid.UUID | None = None,
) -> dict:
    """Assistant answer via Gemini when configured, else rule-based.

    Returns the same shape as ``answer_assistant`` plus ``"source"``:
    ``"gemini"`` or ``"rule_based"``. Greetings and unmatched
    messages never call Gemini, to save quota.
    """
    lang = lang if lang in ("vi", "en") else "vi"
    rule = await answer_assistant(db, org, member, message, lang, website_id)
    if not rule["matched"] or rule.get("intent") == "greeting":
        return {**rule, "source": "rule_based"}
    context = await build_assistant_context(db, org, message, lang, website_id)
    text = await gemini_client.generate_reply(
        system_prompt=SYSTEM_PROMPT_VI if lang == "vi" else SYSTEM_PROMPT_EN,
        context=context,
        message=message,
        lang=lang,
    )
    if text:
        return {
            "answer": text,
            "intent": rule["intent"],
            "matched": True,
            "sources": rule.get("sources", []),
            "source": "gemini",
        }
    return {**rule, "source": "rule_based"}
