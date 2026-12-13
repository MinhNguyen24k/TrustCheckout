"""Recommendation Engine — Phase 10, Workflow 9.

Generates prioritised, evidence-backed improvement recommendations
from the platform's own computed data, and tracks them through a
human approval lifecycle.

The Business Priority Score (BPS) is the formula from the master
prompt / Phase 0:

    BPS = 0.40·I + 0.30·R + 0.20·F + 0.10·C

where I = Business Impact, R = Risk, F = Frequency, C = Feasibility,
every component normalised to 0–100. This is the **proposed
academic model** from the brief, not an objectively validated
industry standard, and the formula version ``BPS-1.0`` is pinned on
every stored recommendation, so a priority can always be reproduced
from its recorded inputs.

How each component is derived from real data (see
``docs/phase10/DECISIONS.md`` for the rationale and the exact
thresholds — the mappings below are the decisions, stated once here
so the code and the document cannot drift apart):

* **I — Business Impact.**
  - Finding: the TRS severity value of the finding (high 100,
    medium 60, low 25 — the same values Phase 9 uses).
  - Journey: ``100 · drop-off rate`` at the funnel step — the share
    of sessions that reached the previous step but not this one.
  - Bottleneck: ``100 · (transitions through the slow step /
    all transitions)`` — the share of observed traffic that waits
    there.
* **R — Risk.** The latest TRS score for the website (Phase 9), if
  one exists with a non-null score. No assessment (or an assessment
  with no score) means R is missing (``None``), not 0 — 0 would
  claim the website was measured low-risk.
* **F — Frequency.**
  - Finding: ``100 · (counted findings sharing the rule /
    all counted findings)`` — how much of the counted problem is
    this pattern. Counted = confirmed + unreviewed (the Phase 9
    definition); dismissed / false-positive findings are excluded.
  - Journey: ``100 · (sessions lost at the step / all sessions)``.
  - Bottleneck: ``100 · (traces containing the slow transition /
    all traces)``.
* **C — Feasibility.** A fixed proposed value per source, because
  the platform does not measure implementation effort: finding
  by category (preselection 90, scarcity 80, sneaking 60,
  hidden_costs 50; Batch #25 Mathur-7 additions — misdirection 70,
  social_proof 80, forced_action 60, obstruction 50, urgency 80),
  journey 60, bottleneck 50. These are proposed
  judgements for this academic model, not measured costs — see
  ``docs/phase10/DECISIONS.md``.

**Missing components** renormalise exactly like TRS: the score is
the weighted mean over the components that are present, and the
response lists ``weights_used``. No component present → score
``None`` and priority ``None``.

**Priority thresholds** (same round thresholds as the TRS bands):
score < 25 Low, < 50 Medium, < 75 High, otherwise Critical.

**Generation.** One recommendation per evidence item: one per
confirmed finding, one per funnel step with drop-off, one for the
slowest bottleneck transition. Finding candidates are ordered
fix-first (Batch #25: sneaking / forced_action / obstruction —
direct financial harm — before hidden_costs / preselection, and
those before urgency / scarcity / social_proof; the rank is stored
on the evidence as ``fix_priority_rank`` and does not enter BPS).
A generation never invents a
recommendation: with no confirmed findings, no sessions and no
bottleneck it creates nothing and says so in ``inputs``. An open
recommendation (any non-terminal status) for the same source blocks
a duplicate; a terminal one does not, so a problem that recurs
after completion can be raised again.

**Lifecycle.** Draft → Pending Review → Approved → In Progress →
Completed, plus Rejected and Cancelled; Pending Review may return
to Draft for rework. Approving / rejecting is a management decision
and requires Owner / Admin. Every transition is recorded in
``RecommendationHistory``.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

from fastapi import HTTPException
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.findings import DetectionRun, Finding, FindingStatus, PatternCategory
from app.models.identity import OrganizationMember
from app.models.notifications import UserNotification
from app.models.recommendations import (
    APPROVAL_ROLES,
    DELETABLE_STATUSES,
    OLD_STATUSES,
    TERMINAL_STATUSES,
    VALID_TRANSITIONS,
    Recommendation,
    RecommendationHistory,
    RecommendationSource,
    RecommendationStatus,
)
from app.models.risk import RiskAssessment
from app.services import (
    activity_log_service,
    audit_service,
    journey_service,
    process_mining_service,
    risk_service,
    website_service,
)
from app.services.risk_service import SEVERITY_VALUE

FORMULA_VERSION = "BPS-1.0"
FORMULA = "BPS = 0.40*I + 0.30*R + 0.20*F + 0.10*C (weights renormalised over present components)"

WEIGHTS: dict[str, float] = {
    "impact": 0.40,
    "risk": 0.30,
    "frequency": 0.20,
    "feasibility": 0.10,
}

# Proposed feasibility per dark-pattern category (see module
# docstring): removing a pre-selected default is a one-line change;
# disclosing hidden costs touches pricing and checkout copy.
FEASIBILITY_BY_CATEGORY: dict[PatternCategory, float] = {
    PatternCategory.PRESELECTION: 90.0,
    PatternCategory.SCARCITY: 80.0,
    PatternCategory.SNEAKING: 60.0,
    PatternCategory.HIDDEN_COSTS: 50.0,
}

FEASIBILITY_JOURNEY = 60.0
FEASIBILITY_BOTTLENECK = 50.0

CATEGORY_LABEL: dict[PatternCategory, str] = {
    PatternCategory.SCARCITY: "scarcity",
    PatternCategory.SNEAKING: "sneaking",
    PatternCategory.HIDDEN_COSTS: "hidden costs",
    PatternCategory.PRESELECTION: "preselection",
}

# Rule-based action templates, one per category. The text is filled
# from the finding's own evidence (page, matched text) — no LLM, no
# generic advice without a source.
ACTION_BY_CATEGORY: dict[PatternCategory, str] = {
    PatternCategory.SCARCITY: (
        "Remove or substantiate the scarcity wording on {page_url} "
        "(show the real stock count, or remove the countdown) and re-audit the page. "
        "Note: returning visitors may become less sensitive to scarcity wording over "
        "time (habituation), but the stock figure must still be genuine — verify it "
        "is real and current."
    ),
    PatternCategory.SNEAKING: (
        "Remove the item or add-on that is added without an explicit choice on "
        "{page_url} and require an explicit opt-in at checkout."
    ),
    PatternCategory.HIDDEN_COSTS: (
        "Disclose the full cost, including the charge in {matched_text!r}, before "
        "checkout on {page_url} so the price shown early equals the price paid."
    ),
    PatternCategory.PRESELECTION: (
        "Change the pre-selected option on {page_url} to unchecked / opt-in by "
        "default and let the customer choose it explicitly."
    ),
}


# ---------------------------------------------------------------------------
# Vietnamese rendering (Batch #11, 2026-12-06)
#
# English is the canonical stored text: generation stores English and
# never changes. Vietnamese is rendered ON READ from the stored
# evidence, so recommendations created before this batch get
# Vietnamese without regeneration and without a migration.
# Everything is deterministic and template-driven — no LLM, no
# invented text. Where the evidence cannot re-derive a field, the
# stored English is kept (see localise_recommendation_texts).
# ---------------------------------------------------------------------------

# Vietnamese names for the canonical funnel activities only. The
# journey / process-mining pages still show the English activity
# names — this mapping is for recommendation text only. Unknown
# activities fall back to the English name.
ACTIVITY_LABEL_VI: dict[str, str] = {
    "Product Viewed": "Xem sản phẩm",
    "Added to Cart": "Thêm vào giỏ hàng",
    "Checkout Started": "Bắt đầu thanh toán",
    "Payment Initiated": "Khởi tạo thanh toán",
    "Order Completed": "Hoàn tất đơn hàng",
    "Payment Failed": "Thanh toán thất bại",
    "Order Confirmed": "Xác nhận đơn",
    "Order Packed": "Đóng gói",
    "Order Shipped": "Đang giao hàng",
    "Order Delivered": "Giao thành công",
    "Delivery Failed": "Giao thất bại",
    "Refund Completed": "Hoàn tiền",
    "Support Requested": "Yêu cầu hỗ trợ",
}

# Vietnamese category labels (no VI labels existed anywhere in the
# codebase before this batch — the Findings page shows the English
# category key).
CATEGORY_LABEL_VI: dict[PatternCategory, str] = {
    PatternCategory.SCARCITY: "khan hiếm",
    PatternCategory.SNEAKING: "lén lút",
    PatternCategory.HIDDEN_COSTS: "chi phí ẩn",
    PatternCategory.PRESELECTION: "chọn trước",
}

# Vietnamese action templates, mirroring ACTION_BY_CATEGORY
# field-for-field (same {page_url} / {matched_text} slots).
ACTION_BY_CATEGORY_VI: dict[PatternCategory, str] = {
    PatternCategory.SCARCITY: (
        "Xóa hoặc chứng minh nội dung khan hiếm trên {page_url} "
        "(hiển thị số lượng tồn kho thật, hoặc bỏ đồng hồ đếm ngược) "
        "và kiểm tra lại trang. Lưu ý: khách quen có thể dần bớt nhạy với nội dung "
        "khan hiếm (quen dần), nhưng con số tồn kho vẫn phải thật — hãy kiểm chứng "
        "tính thật và cập nhật của nó."
    ),
    PatternCategory.SNEAKING: (
        "Xóa mặt hàng hoặc tiện ích được thêm mà không có lựa chọn rõ ràng "
        "trên {page_url} và yêu cầu khách chọn rõ ràng khi thanh toán."
    ),
    PatternCategory.HIDDEN_COSTS: (
        "Công khai toàn bộ chi phí, bao gồm khoản phí trong {matched_text!r}, "
        "trước khi thanh toán trên {page_url} để giá hiển thị ban đầu bằng "
        "giá phải trả."
    ),
    PatternCategory.PRESELECTION: (
        "Đổi tùy chọn được chọn sẵn trên {page_url} thành không chọn mặc "
        "định / khách tự chọn và để khách chọn rõ ràng."
    ),
}


# ---------------------------------------------------------------------------
# Mathur 7 templates — Batch #25 (Group 2)
#
# Action templates, labels and feasibility for the five Mathur 2019
# categories the current 4-category taxonomy does not have yet:
# misdirection, social_proof, forced_action, obstruction, urgency.
# They are keyed by category *string* (not PatternCategory) because
# ``app.models.findings.PatternCategory`` still has only the four
# old values — the detection group is adding the new categories in
# parallel and this file must not touch ``findings.py``. The
# resolvers below accept either form, so once the enum grows the
# same templates apply with no further change here; until then
# these tables are inert for stored findings (no finding row can
# carry a new category yet) and are exercised by the unit tests
# through the resolvers and the evidence-based VI renderer.
# ---------------------------------------------------------------------------

# English action templates, mirroring ACTION_BY_CATEGORY
# field-for-field (same {page_url} / {matched_text} slots, filled
# from the finding's own evidence — no LLM, no invented numbers).
ACTION_BY_CATEGORY_MATHUR7: dict[str, str] = {
    "misdirection": (
        "Remove or tone down the element on {page_url} that steers attention "
        "away from the customer's real choice ({matched_text!r}) so the "
        "important option is as visible as the promoted one, and re-audit "
        "the page."
    ),
    "social_proof": (
        "Remove or substantiate the social-proof claim on {page_url} "
        "({matched_text!r}) — show only real, verifiable reviews or counts "
        "— and re-audit the page."
    ),
    "forced_action": (
        "Remove the forced step on {page_url} ({matched_text!r}) so the "
        "customer can complete the purchase without creating an account or "
        "accepting an unrelated condition, and re-audit the page."
    ),
    "obstruction": (
        "Make cancelling or undoing as easy as signing up on {page_url} "
        "({matched_text!r}) — add a clear, working cancel or undo path "
        "where the customer entered — and re-audit the page."
    ),
    "urgency": (
        "Remove or substantiate the urgency wording on {page_url} "
        "({matched_text!r}) — show a real deadline, or remove the "
        "countdown — and re-audit the page."
    ),
}

ACTION_BY_CATEGORY_MATHUR7_VI: dict[str, str] = {
    "misdirection": (
        "Xóa hoặc giảm nhẹ yếu tố trên {page_url} đang đánh lạc hướng khách "
        "khỏi lựa chọn thật của họ ({matched_text!r}) để lựa chọn quan trọng "
        "hiển thị rõ như lựa chọn được quảng bá, và kiểm tra lại trang."
    ),
    "social_proof": (
        "Xóa hoặc chứng minh nội dung bằng chứng xã hội trên {page_url} "
        "({matched_text!r}) — chỉ hiển thị đánh giá hoặc số liệu thật, kiểm "
        "chứng được — và kiểm tra lại trang."
    ),
    "forced_action": (
        "Bỏ bước ép buộc trên {page_url} ({matched_text!r}) để khách hoàn tất "
        "mua hàng mà không cần tạo tài khoản hay chấp nhận điều kiện không "
        "liên quan, và kiểm tra lại trang."
    ),
    "obstruction": (
        "Làm việc hủy hoặc hoàn tác dễ dàng như lúc đăng ký trên {page_url} "
        "({matched_text!r}) — thêm đường hủy hoặc hoàn tác rõ ràng, hoạt động "
        "được, ngay nơi khách đã tham gia — và kiểm tra lại trang."
    ),
    "urgency": (
        "Xóa hoặc chứng minh nội dung gấp gáp trên {page_url} "
        "({matched_text!r}) — hiển thị hạn chót thật, hoặc bỏ đồng hồ đếm "
        "ngược — và kiểm tra lại trang."
    ),
}

CATEGORY_LABEL_MATHUR7: dict[str, str] = {
    "misdirection": "misdirection",
    "social_proof": "social proof",
    "forced_action": "forced action",
    "obstruction": "obstruction",
    "urgency": "urgency",
}

CATEGORY_LABEL_MATHUR7_VI: dict[str, str] = {
    "misdirection": "đánh lạc hướng",
    "social_proof": "bằng chứng xã hội",
    "forced_action": "ép buộc hành động",
    "obstruction": "cản trở",
    "urgency": "gấp gáp",
}

# Proposed feasibility for the five new categories, on the same
# judgement scale as FEASIBILITY_BY_CATEGORY (see the module
# docstring): social_proof and urgency are copy changes (80),
# misdirection is a layout change (70), forced_action is a
# checkout-flow change (60), obstruction touches the flow and the
# account backend (50).
FEASIBILITY_BY_CATEGORY_MATHUR7: dict[str, float] = {
    "misdirection": 70.0,
    "social_proof": 80.0,
    "forced_action": 60.0,
    "obstruction": 50.0,
    "urgency": 80.0,
}

# Fix-first order (Witte et al. 2025: sneaking causes direct
# financial harm and draws the strongest reaction; forced_action
# and obstruction do the same — they take money or block the exit
# — so they rank with it). Rank 2 is the other money-related
# categories; rank 3 is pressure cues, where scarcity is further
# subject to habituation (see the scarcity template note). The
# rank does NOT enter BPS — it only orders the finding candidates
# at generation time and is stored on the evidence as
# ``fix_priority_rank`` so the UI can show why this fix comes
# first. Unknown categories sort last (99).
CATEGORY_FIX_PRIORITY: dict[str, int] = {
    "sneaking": 1,
    "forced_action": 1,
    "obstruction": 1,
    "hidden_costs": 2,
    "preselection": 2,
    "urgency": 3,
    "scarcity": 3,
    "social_proof": 3,
}


def _category_value(category) -> str:
    """Category string for a ``PatternCategory`` or a raw string."""
    return category.value if isinstance(category, PatternCategory) else str(category)


# String-keyed views of the old enum tables, so the resolvers work
# identically for a PatternCategory and a raw category string (the
# VI renderer reads the category from stored evidence, which is
# always a string). The old and new key sets do not overlap, so
# the merge shadows nothing.
_LABEL_BY_VALUE: dict[str, str] = {
    cat.value: label for cat, label in CATEGORY_LABEL.items()
} | CATEGORY_LABEL_MATHUR7
_LABEL_VI_BY_VALUE: dict[str, str] = {
    cat.value: label for cat, label in CATEGORY_LABEL_VI.items()
} | CATEGORY_LABEL_MATHUR7_VI
_TEMPLATE_BY_VALUE: dict[str, str] = {
    cat.value: template for cat, template in ACTION_BY_CATEGORY.items()
} | ACTION_BY_CATEGORY_MATHUR7
_TEMPLATE_VI_BY_VALUE: dict[str, str] = {
    cat.value: template for cat, template in ACTION_BY_CATEGORY_VI.items()
} | ACTION_BY_CATEGORY_MATHUR7_VI
_FEASIBILITY_BY_VALUE: dict[str, float] = {
    cat.value: value for cat, value in FEASIBILITY_BY_CATEGORY.items()
} | FEASIBILITY_BY_CATEGORY_MATHUR7


def action_template_for_category(category) -> str | None:
    """English action template for a category (old enum or new
    Mathur-7 string). ``None`` when no template exists — the
    caller falls back to a generic evidence-based action."""
    return _TEMPLATE_BY_VALUE.get(_category_value(category))


def action_template_vi_for_category(category) -> str | None:
    """Vietnamese action template for a category. ``None`` when no
    template exists — the VI renderer then keeps the stored
    English text."""
    return _TEMPLATE_VI_BY_VALUE.get(_category_value(category))


def category_label_for(category) -> str | None:
    """Display label for a category. ``None`` for an unknown one."""
    return _LABEL_BY_VALUE.get(_category_value(category))


def category_label_vi_for(category) -> str | None:
    """Vietnamese display label for a category. ``None`` for an
    unknown one."""
    return _LABEL_VI_BY_VALUE.get(_category_value(category))


def feasibility_for_category(category) -> float | None:
    """Proposed BPS feasibility (C) for a category. ``None`` when
    the category has no proposed value — the BPS then renormalises
    without C instead of inventing one."""
    return _FEASIBILITY_BY_VALUE.get(_category_value(category))


def fix_priority_rank_for_category(category) -> int:
    """Fix-first rank for a category (1 = fix first). Unknown
    categories sort last."""
    return CATEGORY_FIX_PRIORITY.get(_category_value(category), 99)


def _activity_vi(name: str | None) -> str:
    """Vietnamese activity name, falling back to the English name."""
    if not name:
        return "—"
    return ACTIVITY_LABEL_VI.get(name, name)


def _journey_texts_vi(evidence: dict) -> dict[str, str] | None:
    """Vietnamese title / problem / action / outcome for a journey
    recommendation, re-rendered from its stored evidence. ``None``
    when the evidence lacks the fields the templates need."""
    step = evidence.get("funnel_step")
    prev = evidence.get("from_activity")
    dropoff = evidence.get("dropoff_sessions")
    reached_before = evidence.get("sessions_reached_before")
    if not step or not prev or dropoff is None or reached_before is None:
        return None
    step_vi = _activity_vi(step)
    prev_vi = _activity_vi(prev)
    rate = evidence.get("dropoff_rate")
    if rate is not None:
        problem = (
            f"{dropoff} trong {reached_before} phiên "
            f"({rate:.0%} trong số các phiên đã tới {prev_vi}) "
            f"đã không tới {step_vi}."
        )
    else:
        problem = f"{dropoff} phiên đã không tới {step_vi}."
    outcome = f"Tỷ lệ không tiếp tục tại {step_vi} giảm và ít phiên không tiếp tục hơn ở đây."
    return {
        "title": f"Giảm tỷ lệ không tiếp tục tại {step_vi} ({prev_vi} → {step_vi})",
        "problem_description": problem,
        "suggested_action": (
            f"Kiểm tra bước {prev_vi} → {step_vi} "
            "(tải trang, form khó dùng, chi phí chưa rõ, lỗi thanh toán) "
            "và sửa chỗ vướng nhất, rồi đo lại phễu."
        ),
        "expected_outcome": outcome,
    }


def _bottleneck_texts_vi(evidence: dict) -> dict[str, str] | None:
    """Vietnamese texts for a bottleneck recommendation, re-rendered
    from its stored evidence. ``None`` when a required field is
    missing. The fitness clause appears only when overall_fitness
    is in the evidence — it is never invented."""
    source = evidence.get("from_activity")
    target = evidence.get("to_activity")
    median = evidence.get("median_seconds")
    mean = evidence.get("mean_seconds")
    count = evidence.get("count")
    if not source or not target or median is None or mean is None or count is None:
        return None
    source_vi = _activity_vi(source)
    target_vi = _activity_vi(target)
    problem = (
        f"Thời gian chờ trung vị {median:.0f} giây (trung bình {mean:.0f} giây) "
        f"trong {count} lượt chuyển đổi giữa {source_vi} và {target_vi}"
    )
    fitness = evidence.get("overall_fitness")
    if fitness is not None:
        problem += f"; độ phù hợp tổng thể là {fitness:.4f}."
    else:
        problem += "."
    return {
        "title": f"Điều tra chuyển đổi chậm nhất: {source_vi} → {target_vi}",
        "problem_description": problem,
        "suggested_action": (
            f"Điều tra vì sao khách phải chờ giữa {source_vi} và {target_vi} "
            "(trang chậm, thêm bước, hướng dẫn chưa rõ) rồi rút ngắn hoặc bỏ "
            "bước chờ, sau đó chạy lại khai phá quy trình."
        ),
        "expected_outcome": (
            "Thời gian chờ trung vị trên chuyển đổi này giảm và nhiều "
            "trường hợp đi theo phễu chuẩn hơn."
        ),
    }


# Vietnamese display titles for the detection engine's fixed finding
# titles (batch 26.31). Exact-match only: an unknown stored title is
# shown as stored, never machine-translated or invented.
FINDING_TITLE_VI: dict[str, str] = {
    "Scarcity message: only a few items left": "Thông điệp khan hiếm: chỉ còn vài sản phẩm",
    "Urgency countdown timer": "Đồng hồ đếm ngược gây gấp gáp",
    "Limited-availability wording": "Cách diễn đạt số lượng có hạn",
    "An item was added to the cart or order": (
        "Một sản phẩm đã được thêm vào giỏ hàng hoặc đơn hàng"
    ),
    "Trial or subscription the visitor is enrolled in automatically": (
        "Dùng thử hoặc gói đăng ký mà khách bị tự động ghi danh"
    ),
    "A fee is shown with an amount": "Một khoản phí được hiển thị kèm số tiền",
    "Shipping, tax or fees calculated only at checkout": (
        "Phí vận chuyển, thuế hoặc phụ phí chỉ tính khi thanh toán"
    ),
    "A paid add-on is pre-checked": "Tiện ích trả phí được chọn sẵn",
    "Marketing consent is pre-checked": "Đồng ý nhận tiếp thị được chọn sẵn",
    "A paid option is pre-selected in a dropdown": (
        "Lựa chọn trả phí được chọn sẵn trong danh sách thả xuống"
    ),
    "An offer ends today, or only hours are left": "Ưu đãi kết thúc hôm nay, hoặc chỉ còn vài giờ",
    "A shaming decline option ('No, I don't want to save…')": (
        "Lựa chọn từ chối gây xấu hổ ('Không, tôi không muốn tiết kiệm…')"
    ),
    "A number of people are viewing or bought this": (
        "Một số người đang xem hoặc đã mua sản phẩm này"
    ),
    "The visitor must create an account (or log in) to check out": (
        "Khách phải tạo tài khoản (hoặc đăng nhập) để thanh toán"
    ),
    "Cancelling is only possible by phone": "Chỉ có thể hủy qua điện thoại",
}


def _finding_texts_vi(evidence: dict, stored_title: str | None = None) -> dict[str, str] | None:
    """Vietnamese title / problem / action / outcome for a finding
    recommendation. The title is translated only when it exactly
    matches a known detection-engine title (FINDING_TITLE_VI);
    otherwise it stays exactly as stored. The
    problem's explanation clause is omitted for the same reason; the
    full explanation still lives on the Findings page where the
    finding itself is shown."""
    category = evidence.get("category")
    page_url = evidence.get("page_url")
    matched = evidence.get("matched_text")
    if not category or not page_url or matched is None:
        return None
    label = category_label_vi_for(category)
    template = action_template_vi_for_category(category)
    if label is None or template is None:
        return None
    problem = f"Phát hiện {label} đã xác nhận"
    rule_id = evidence.get("rule_id")
    if rule_id:
        problem += f" ({rule_id})"
    problem += f" trên {page_url}: {matched!r}."
    same = evidence.get("same_rule_counted_findings")
    total = evidence.get("total_counted_findings")
    if same is not None and total is not None:
        problem += f" Có {same} trong {total} phát hiện đã đếm cùng quy tắc này."
    rendered = {
        "problem_description": problem,
        "suggested_action": template.format(page_url=page_url, matched_text=matched),
        "expected_outcome": (
            "Phát hiện đã xác nhận không còn xuất hiện khi quét lại trang, "
            "và bước thanh toán mà nó ảnh hưởng đã minh bạch với khách hàng."
        ),
    }
    title_vi = FINDING_TITLE_VI.get(stored_title or "")
    if title_vi:
        rendered["title"] = title_vi
    return rendered


def localise_recommendation_texts(rec: Recommendation, lang: str = "en") -> dict[str, str]:
    """The four display texts of a stored recommendation in the
    requested language. ``"en"`` returns the stored strings
    unchanged. ``"vi"`` re-renders them from the stored evidence;
    any source type whose evidence cannot support a re-render falls
    back to the stored English for the whole recommendation, so the
    function never crashes and never invents text."""
    stored = {
        "title": rec.title,
        "problem_description": rec.problem_description,
        "suggested_action": rec.suggested_action,
        # Older journey recommendations promised overall conversion
        # would rise above the rate stored in their evidence; that
        # rate goes stale as new sessions arrive, so the clause is
        # dropped at render time (batch 26.17).
        "expected_outcome": (rec.expected_outcome or "").split(" Overall conversion rises above ")[
            0
        ],
    }
    if lang != "vi":
        return stored
    evidence = rec.evidence if isinstance(rec.evidence, dict) else {}
    source = rec.source_type
    try:
        if source == RecommendationSource.JOURNEY:
            rendered = _journey_texts_vi(evidence)
        elif source == RecommendationSource.BOTTLENECK:
            rendered = _bottleneck_texts_vi(evidence)
        elif source == RecommendationSource.FINDING:
            rendered = _finding_texts_vi(evidence, rec.title)
        elif source == RecommendationSource.PREMIUM_ISSUE:
            rendered = _premium_texts_vi(evidence)
        else:
            rendered = None
    except Exception:  # noqa: BLE001 - legacy evidence must never 500 the list
        rendered = None
    if rendered is None:
        return stored
    return {**stored, **rendered}


def priority_for(score: float | None) -> str | None:
    """Priority for a BPS score. ``None`` (no score) has no priority."""
    if score is None:
        return None
    if score < 25:
        return "low"
    if score < 50:
        return "medium"
    if score < 75:
        return "high"
    return "critical"


def compute_bps(
    impact: float | None,
    risk: float | None,
    frequency: float | None,
    feasibility: float | None,
) -> dict:
    """Pure BPS computation. Each component is a float 0–100 or
    ``None`` (no input). Out-of-range values are a caller bug, not a
    score — they raise ``ValueError``."""
    components: dict[str, float | None] = {
        "impact": impact,
        "risk": risk,
        "frequency": frequency,
        "feasibility": feasibility,
    }
    for name, value in components.items():
        if value is not None and not 0.0 <= value <= 100.0:
            raise ValueError(f"BPS component {name} must be between 0 and 100, got {value}")
    present = {name: WEIGHTS[name] for name, value in components.items() if value is not None}
    if present:
        score = round(
            sum(components[name] * weight for name, weight in present.items())
            / sum(present.values()),
            4,
        )
    else:
        score = None
    return {
        "formula_version": FORMULA_VERSION,
        "formula": FORMULA,
        "components": {
            **{
                name: (round(value, 4) if value is not None else None)
                for name, value in components.items()
            },
            "weights_used": present,
        },
        "score": score,
        "priority": priority_for(score),
    }


def _bps_result(impact, risk, frequency, feasibility) -> dict:
    return compute_bps(impact, risk, frequency, feasibility)


def _add_history(
    db: AsyncSession,
    recommendation_id: uuid.UUID,
    from_status: str | None,
    to_status: str,
    changed_by_id: uuid.UUID | None,
    note: str | None = None,
) -> None:
    """Append one history row. ``created_at`` is stamped client-side
    with microsecond precision: the base model's server default is
    second-precision on SQLite, so same-second rows would otherwise
    have no deterministic order and the history could read out of
    sequence."""
    db.add(
        RecommendationHistory(
            recommendation_id=recommendation_id,
            from_status=from_status,
            to_status=to_status,
            changed_by_id=changed_by_id,
            note=note,
            created_at=datetime.now(UTC),
        )
    )


# ---------------------------------------------------------------------------
# Input collection
# ---------------------------------------------------------------------------


async def _collect_inputs(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    dataset_id: uuid.UUID | None,
    audit_job_id: uuid.UUID | None,
    start: datetime | None,
    end: datetime | None,
    session_timeout_minutes: int,
) -> dict:
    """Collect the real inputs for one website: confirmed findings,
    the latest risk assessment, the journey funnel and the process
    mining result (plus the traces behind the bottleneck). Scope
    validation is the same as Phase 9: the website must belong to
    the org, and a dataset / audit job must belong to that org and
    that website, otherwise 404."""
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must not be after end")
    await website_service.get_website(db, organization_id, website_id)
    if audit_job_id is not None:
        await audit_service.get_audit(db, organization_id, audit_job_id, website_id)

    # Findings: confirmed ones are the generation source; counted
    # ones (confirmed + unreviewed) are the frequency denominator.
    # Findings carry no website_id of their own — the website scope
    # lives on their DetectionRun, so join through it.
    findings_stmt = (
        select(Finding)
        .join(DetectionRun, DetectionRun.id == Finding.detection_run_id)
        .where(
            Finding.organization_id == organization_id,
            Finding.status == FindingStatus.CONFIRMED,
        )
    )
    counted_stmt = (
        select(Finding)
        .join(DetectionRun, DetectionRun.id == Finding.detection_run_id)
        .where(
            Finding.organization_id == organization_id,
            Finding.status.in_((FindingStatus.CONFIRMED, FindingStatus.UNREVIEWED)),
        )
    )
    if audit_job_id is not None:
        findings_stmt = findings_stmt.where(Finding.audit_job_id == audit_job_id)
        counted_stmt = counted_stmt.where(Finding.audit_job_id == audit_job_id)
    else:
        # Without an audit scope, findings must belong to this
        # website: restrict through the detection run's website.
        findings_stmt = findings_stmt.where(DetectionRun.website_id == website_id)
        counted_stmt = counted_stmt.where(DetectionRun.website_id == website_id)
    confirmed = list((await db.execute(findings_stmt)).scalars().all())
    counted = list((await db.execute(counted_stmt)).scalars().all())

    assessments, _ = await risk_service.list_assessments(db, organization_id, website_id, 1, 1)
    latest: RiskAssessment | None = assessments[0] if assessments else None
    trs_score = latest.score if latest is not None else None

    journey_body = await journey_service.compute_journey(
        db, organization_id, website_id, dataset_id, start, end, session_timeout_minutes
    )
    mining_body = await process_mining_service.compute_process_mining(
        db, organization_id, website_id, dataset_id, start, end, None
    )
    events, _ = await journey_service.fetch_events(
        db, organization_id, website_id, dataset_id, start, end
    )
    traces = process_mining_service.build_traces(events, None)

    # Batch 26.78: Premium Thực trạng issues join generation only
    # for Premium organizations and only for the unscoped (whole
    # website) generation the UI uses; a dataset/date-scoped run
    # says so instead of silently mixing scopes. Free organizations
    # never reach the comparison, so their generation is unchanged.
    from app.services import process_premium_service

    if not await process_premium_service.premium_enabled(db, organization_id):
        premium: dict = {"status": "not_premium", "comparison": None}
    elif dataset_id is not None or audit_job_id is not None or start is not None or end is not None:
        premium = {"status": "scoped_out", "comparison": None}
    else:
        comparison = await process_premium_service.process_comparison(
            db, organization_id, website_id
        )
        if not comparison.get("has_standard_process"):
            premium = {"status": "missing_standard", "comparison": comparison}
        elif not comparison.get("has_event_data"):
            premium = {"status": "missing_data", "comparison": comparison}
        else:
            premium = {"status": "included", "comparison": comparison}
            # Owner assignment only to current members; a standard
            # process owner who left the organization stays evidence,
            # not an assignee.
            member_rows = await db.execute(
                select(OrganizationMember.user_id).where(
                    OrganizationMember.organization_id == organization_id
                )
            )
            member_ids = {str(row[0]) for row in member_rows.all()}
            for issue in comparison.get("issues") or []:
                if issue.get("owner_user_id") not in member_ids:
                    issue["owner_user_id"] = None

    return {
        "confirmed_findings": confirmed,
        "counted_findings": counted,
        "risk_assessment": latest,
        "trs_score": trs_score,
        "journey": journey_body,
        "mining": mining_body,
        "traces": traces,
        "premium": premium,
        "scope": {
            "dataset_id": str(dataset_id) if dataset_id is not None else None,
            "audit_job_id": str(audit_job_id) if audit_job_id is not None else None,
            "start": start.isoformat() if start is not None else None,
            "end": end.isoformat() if end is not None else None,
            "session_timeout_minutes": session_timeout_minutes,
        },
    }


# ---------------------------------------------------------------------------
# Candidate builders (pure functions of the collected inputs)
# ---------------------------------------------------------------------------


def _finding_candidate(
    finding: Finding,
    counted: list[Finding],
    trs_score: float | None,
    risk_assessment_id: str | None,
) -> dict:
    same_rule = sum(1 for item in counted if item.rule_id == finding.rule_id)
    frequency = 100.0 * same_rule / len(counted) if counted else None
    # Resolvers (Batch #25): the old enum categories keep their
    # existing feasibility / template; a new Mathur-7 category uses
    # its own table. No template at all means a generic
    # evidence-based action rather than a crash — generation must
    # never fail on a category the tables do not know yet.
    template = action_template_for_category(finding.category)
    if template is None:
        action = (
            f"Review the {category_label_for(finding.category) or finding.category.value} "
            f"finding on {finding.page_url} ({finding.matched_text!r}) and remove or "
            "correct the pattern, then re-audit the page."
        )
    else:
        action = template.format(page_url=finding.page_url, matched_text=finding.matched_text)
    result = _bps_result(
        SEVERITY_VALUE[finding.severity],
        trs_score,
        frequency,
        feasibility_for_category(finding.category),
    )
    label = category_label_for(finding.category) or finding.category.value
    return {
        "source_type": RecommendationSource.FINDING,
        "source_key": f"finding:{finding.id}",
        "title": finding.title,
        "problem_description": (
            f"Confirmed {label} finding ({finding.rule_id}) on {finding.page_url}: "
            f"{finding.matched_text!r} — {finding.explanation}"
        ),
        "suggested_action": action,
        "expected_outcome": (
            "The confirmed finding no longer appears on a re-audit of the page, "
            "and the checkout step it affects is transparent to the customer."
        ),
        "bps": result,
        "risk_assessment_id": risk_assessment_id,
        "evidence": {
            "finding_ids": [str(finding.id)],
            "detection_run_id": str(finding.detection_run_id),
            "audit_job_id": str(finding.audit_job_id),
            "category": finding.category.value,
            "severity": finding.severity.value,
            "confidence": finding.confidence,
            "rule_id": finding.rule_id,
            "rule_name": finding.rule_name,
            "page_url": finding.page_url,
            "matched_text": finding.matched_text,
            "risk_assessment_id": risk_assessment_id,
            "trs_score": trs_score,
            "same_rule_counted_findings": same_rule,
            "total_counted_findings": len(counted),
            # Batch #25: fix-first rank (1 = fix first; direct
            # financial harm ranks above pressure cues). It does
            # not enter BPS — see CATEGORY_FIX_PRIORITY.
            "fix_priority_rank": fix_priority_rank_for_category(finding.category),
        },
    }


def _journey_candidates(
    journey: dict, trs_score: float | None, risk_assessment_id: str | None
) -> list[dict]:
    steps = journey["funnel"]
    total_sessions = journey["totals"]["total_sessions"]
    overall = steps[-1]["overall_conversion"] if steps else None
    candidates: list[dict] = []
    for index in range(1, len(steps)):
        step = steps[index]
        if not step["dropoff_sessions"]:
            continue
        previous = steps[index - 1]
        dropoff_rate = step["dropoff_rate"]
        result = _bps_result(
            100.0 * dropoff_rate if dropoff_rate is not None else None,
            trs_score,
            100.0 * step["dropoff_sessions"] / total_sessions if total_sessions else None,
            FEASIBILITY_JOURNEY,
        )
        outcome = f"Drop-off at {step['activity']} falls and fewer sessions are lost there."
        candidates.append(
            {
                "source_type": RecommendationSource.JOURNEY,
                "source_key": f"journey:{step['activity']}",
                "title": (
                    f"Reduce drop-off at {step['activity']} "
                    f"({previous['activity']} → {step['activity']})"
                ),
                "problem_description": (
                    f"{step['dropoff_sessions']} of {previous['sessions_reached']} sessions "
                    f"({dropoff_rate:.0%} of those that reached {previous['activity']}) "
                    f"did not reach {step['activity']}."
                    if dropoff_rate is not None
                    else f"{step['dropoff_sessions']} sessions did not reach {step['activity']}."
                ),
                "suggested_action": (
                    f"Investigate the {previous['activity']} → {step['activity']} step "
                    "(page load, form friction, unclear costs, payment errors) and fix "
                    "the largest friction found, then re-measure the funnel."
                ),
                "expected_outcome": outcome,
                "bps": result,
                "risk_assessment_id": risk_assessment_id,
                "evidence": {
                    "finding_ids": [],
                    "funnel_step": step["activity"],
                    "from_activity": previous["activity"],
                    "sessions_reached_before": previous["sessions_reached"],
                    "sessions_reached": step["sessions_reached"],
                    "dropoff_sessions": step["dropoff_sessions"],
                    "dropoff_rate": dropoff_rate,
                    "total_sessions": total_sessions,
                    "overall_conversion": overall,
                    "dataset_id": journey.get("dataset_id"),
                    "risk_assessment_id": risk_assessment_id,
                    "trs_score": trs_score,
                },
            }
        )
    return candidates


def _bottleneck_candidate(
    mining: dict, traces: list, trs_score: float | None, risk_assessment_id: str | None
) -> dict | None:
    slowest = mining["bottlenecks"]["slowest_transition"]
    if slowest is None:
        return None
    total_transitions = mining["totals"]["total_transitions"]
    total_traces = mining["totals"]["total_traces"]
    with_transition = sum(
        1
        for trace in traces
        if any(
            first.activity == slowest["from_activity"] and second.activity == slowest["to_activity"]
            for first, second in zip(trace.events, trace.events[1:])
        )
    )
    conformance = mining["conformance"]
    result = _bps_result(
        100.0 * slowest["count"] / total_transitions if total_transitions else None,
        trs_score,
        100.0 * with_transition / total_traces if total_traces else None,
        FEASIBILITY_BOTTLENECK,
    )
    return {
        "source_type": RecommendationSource.BOTTLENECK,
        "source_key": f"bottleneck:{slowest['from_activity']} -> {slowest['to_activity']}",
        "title": (
            "Investigate the slowest checkout transition: "
            f"{slowest['from_activity']} → {slowest['to_activity']}"
        ),
        "problem_description": (
            f"Median waiting time {slowest['median_seconds']:.0f}s "
            f"(mean {slowest['mean_seconds']:.0f}s) over {slowest['count']} transitions "
            f"between {slowest['from_activity']} and {slowest['to_activity']}; "
            f"overall conformance fitness is {conformance['overall_fitness']:.4f}."
        ),
        "suggested_action": (
            f"Investigate why customers wait between {slowest['from_activity']} and "
            f"{slowest['to_activity']} (slow page, extra step, unclear instruction) "
            "and shorten or remove the wait, then re-run process mining."
        ),
        "expected_outcome": (
            "Median waiting time on this transition falls and more cases follow "
            "the canonical checkout funnel."
        ),
        "bps": result,
        "risk_assessment_id": risk_assessment_id,
        "evidence": {
            "finding_ids": [],
            "from_activity": slowest["from_activity"],
            "to_activity": slowest["to_activity"],
            "median_seconds": slowest["median_seconds"],
            "mean_seconds": slowest["mean_seconds"],
            "count": slowest["count"],
            "total_transitions": total_transitions,
            "total_traces": total_traces,
            "traces_with_transition": with_transition,
            "overall_fitness": conformance["overall_fitness"],
            "total_cases": conformance["total_cases"],
            "non_conforming_cases": conformance["non_conforming_cases"],
            "risk_assessment_id": risk_assessment_id,
            "trs_score": trs_score,
        },
    }


# --- Batch 26.78: Premium issue candidates -------------------------------
#
# Premium organizations additionally get Draft recommendations from the
# top Thực trạng hiện tại issues. Free behaviour is untouched: these
# candidates only exist when inputs["premium"] was collected, which
# only happens when the organization's plan has Premium active.
# Cap: top 5 issues with priority_score >= 40 (medium or above), so a
# 23-issue analysis never floods the list. BPS mapping (new design
# judgement, BPS-1.0 formula unchanged): I = 0.7 * premium
# priority_score + 0.3 * money_score when a 20%-scenario money value
# and an average order value both exist (money_score = scenario money
# / average order value, capped at 100), else I = priority_score;
# R = latest TRS; F = 100 * affected cases / all cases;
# C = fixed feasibility by issue type below.

PREMIUM_ISSUE_CAP = 5
PREMIUM_ISSUE_MIN_PRIORITY = 40.0
PREMIUM_FEASIBILITY: dict[str, float] = {
    "dark_pattern_drop": 70.0,
    "dark_pattern_unmapped": 60.0,
    "skipped_standard_step": 60.0,
    "unexpected_step": 60.0,
    "backward_or_repeat": 60.0,
    "sla_breach": 50.0,
    "bottleneck": 50.0,
}

_PREMIUM_TITLES_EN: dict[str, str] = {
    "skipped_standard_step": "Premium: cases skip the standard step “{step}”",
    "unexpected_step": "Premium: step outside the standard process: “{step}”",
    "backward_or_repeat": "Premium: customers go backward or repeat steps: {from} → {to}",
    "sla_breach": "Premium: step “{step}” breaches the waiting SLA",
    "bottleneck": "Premium: long-wait bottleneck: {from} → {to}",
    "dark_pattern_drop": "Premium: dark pattern at the drop-off step: “{step}”",
    "dark_pattern_unmapped": "Premium: dark pattern not mapped to a process step yet",
}
_PREMIUM_TITLES_VI: dict[str, str] = {
    "skipped_standard_step": "Cao cấp: đơn bỏ qua bước chuẩn “{step}”",
    "unexpected_step": "Cao cấp: bước ngoài quy trình chuẩn: “{step}”",
    "backward_or_repeat": "Cao cấp: khách đi ngược hoặc lặp bước: {from} → {to}",
    "sla_breach": "Cao cấp: bước “{step}” vượt SLA chờ",
    "bottleneck": "Cao cấp: điểm nghẽn chờ lâu: {from} → {to}",
    "dark_pattern_drop": "Cao cấp: dark pattern trùng bước khách không tiếp tục: “{step}”",
    "dark_pattern_unmapped": "Cao cấp: dark pattern chưa gắn được bước quy trình",
}
_PREMIUM_ACTIONS_EN: dict[str, str] = {
    "skipped_standard_step": (
        "Check whether the standard step is realistic; simplify or merge it, or "
        "train/enforce the step, then re-run the Premium comparison."
    ),
    "unexpected_step": (
        "Review this non-standard step: add it to the standard process if it is "
        "legitimate, or remove/merge it, then re-run the Premium comparison."
    ),
    "backward_or_repeat": (
        "Fix navigation and unclear information that send customers backward, "
        "then re-run the Premium comparison."
    ),
    "sla_breach": (
        "Increase capacity or automate the handoff into this step, or revise an "
        "unrealistic SLA, then re-measure the breach rate."
    ),
    "bottleneck": (
        "Increase capacity or automate this handoff to cut the waiting time, "
        "then re-run the Premium comparison."
    ),
    "dark_pattern_drop": (
        "Remove or correct the dark pattern at this step, confirm the findings, "
        "then re-measure drop-off after the step."
    ),
    "dark_pattern_unmapped": (
        "Map these findings to their process step, confirm or dismiss them, "
        "then remove any confirmed pattern."
    ),
}
_PREMIUM_ACTIONS_VI: dict[str, str] = {
    "skipped_standard_step": (
        "Kiểm tra bước chuẩn có thực tế không; đơn giản hóa hoặc gộp bước, hoặc "
        "đào tạo/siết việc thực hiện, rồi chạy lại so sánh Cao cấp."
    ),
    "unexpected_step": (
        "Rà soát bước ngoài chuẩn này: đưa vào quy trình chuẩn nếu hợp lệ, hoặc "
        "bỏ/gộp lại, rồi chạy lại so sánh Cao cấp."
    ),
    "backward_or_repeat": (
        "Sửa điều hướng và thông tin chưa rõ khiến khách đi ngược, rồi chạy lại "
        "so sánh Cao cấp."
    ),
    "sla_breach": (
        "Tăng năng lực hoặc tự động hóa bàn giao vào bước này, hoặc sửa SLA "
        "chưa thực tế, rồi đo lại tỷ lệ vượt SLA."
    ),
    "bottleneck": (
        "Tăng năng lực hoặc tự động hóa khâu bàn giao này để giảm thời gian "
        "chờ, rồi chạy lại so sánh Cao cấp."
    ),
    "dark_pattern_drop": (
        "Bỏ hoặc sửa dark pattern ở bước này, xác nhận các phát hiện, rồi đo "
        "lại tỷ lệ khách không tiếp tục sau bước."
    ),
    "dark_pattern_unmapped": (
        "Gắn các phát hiện này vào bước quy trình tương ứng, xác nhận hoặc bác "
        "bỏ, rồi bỏ mẫu đã xác nhận."
    ),
}


def _premium_step_label(issue: dict, lang: str) -> str:
    activity = issue.get("activity")
    if activity:
        return _activity_vi(activity) if lang == "vi" else str(activity)
    return "—"


def _premium_title(issue: dict, lang: str) -> str:
    table = _PREMIUM_TITLES_VI if lang == "vi" else _PREMIUM_TITLES_EN
    template = table.get(str(issue.get("type")), table["unexpected_step"])
    from_activity = issue.get("from_activity")
    to_activity = issue.get("to_activity")
    return template.format(
        step=_premium_step_label(issue, lang),
        **{
            "from": (_activity_vi(from_activity) if lang == "vi" else from_activity) or "—",
            "to": (_activity_vi(to_activity) if lang == "vi" else to_activity) or "—",
        },
    )


def _premium_texts(issue: dict, lang: str) -> dict[str, str]:
    """Problem / action / outcome for a premium issue, EN or VI.

    Every number comes from the stored issue evidence; the 20%
    figure is always labelled a scenario, causes are hypotheses,
    and unreviewed findings are labelled preliminary.
    """
    evidence = issue.get("evidence") or {}
    impact = issue.get("predicted_impact") or {}
    affected = evidence.get("affected_cases")
    denominator = evidence.get("denominator_cases")
    preliminary = int(issue.get("preliminary_finding_count") or 0)
    confirmed = int(issue.get("confirmed_finding_count") or 0)
    money = impact.get("estimated_recovered_revenue")
    if money is None:
        money = impact.get("estimated_cost_saved")
    saved_seconds = impact.get("estimated_saved_seconds")
    if lang == "vi":
        problem = (
            f"Phân tích Cao cấp (Thực trạng hiện tại) ghi nhận vấn đề này "
            f"với điểm ưu tiên {issue.get('priority_score')} trên 100"
        )
        if affected is not None and denominator:
            problem += f", ảnh hưởng {affected} trong {denominator} đơn"
        problem += ". Nguyên nhân khả thi chỉ là giả thuyết cần kiểm chứng."
        if preliminary:
            problem += (
                f" Có {preliminary} phát hiện chưa xem xét (sơ bộ, chờ xác nhận)"
                f" và {confirmed} phát hiện đã xác nhận."
            )
        outcome = (
            "Đo lại bằng tab Thực trạng hiện tại sau khi sửa: vấn đề giảm "
            "về tần suất hoặc mức độ. Kịch bản giả định giảm 20% vấn đề"
        )
        if money is not None:
            outcome += f" tương ứng khoảng {money:,.0f} ₫"
        if saved_seconds is not None:
            outcome += f" và {saved_seconds / 3600:,.1f} giờ chờ cộng dồn"
        outcome += (
            " — đây là kịch bản ước tính để ưu tiên, không phải cam kết, "
            "và không cộng dồn với các bước lồng nhau."
        )
        action = _PREMIUM_ACTIONS_VI.get(
            str(issue.get("type")), _PREMIUM_ACTIONS_VI["unexpected_step"]
        )
    else:
        problem = (
            f"Premium analysis (current state) found this issue with "
            f"priority score {issue.get('priority_score')} of 100"
        )
        if affected is not None and denominator:
            problem += f", affecting {affected} of {denominator} cases"
        problem += ". Possible causes are hypotheses to verify."
        if preliminary:
            problem += (
                f" It includes {preliminary} unreviewed findings "
                f"(preliminary, awaiting confirmation) and {confirmed} confirmed."
            )
        outcome = (
            "Re-measure with the Premium current-state tab after the fix: "
            "the issue should fall in frequency or severity. The scenario "
            "assuming a 20% reduction of the issue"
        )
        if money is not None:
            outcome += f" corresponds to about {money:,.0f} VND"
        if saved_seconds is not None:
            outcome += f" and {saved_seconds / 3600:,.1f} cumulative waiting hours"
        outcome += (
            " — a prioritisation estimate, not a guarantee, and never summed across nested steps."
        )
        action = _PREMIUM_ACTIONS_EN.get(
            str(issue.get("type")), _PREMIUM_ACTIONS_EN["unexpected_step"]
        )
    return {
        "title": _premium_title(issue, lang),
        "problem_description": problem,
        "suggested_action": action,
        "expected_outcome": outcome,
    }


def _premium_texts_vi(evidence: dict) -> dict[str, str] | None:
    issue = evidence.get("premium_issue")
    if not isinstance(issue, dict) or not issue.get("type"):
        return None
    return _premium_texts(issue, "vi")


def _premium_candidates(
    premium: dict | None,
    trs_score: float | None,
    risk_assessment_id: str | None,
) -> list[dict]:
    if not premium or premium.get("status") != "included":
        return []
    comparison = premium.get("comparison") or {}
    case_count = comparison.get("case_count") or 0
    average_order_value = comparison.get("average_order_value")
    issues = [
        issue
        for issue in comparison.get("issues") or []
        if float(issue.get("priority_score") or 0) >= PREMIUM_ISSUE_MIN_PRIORITY
    ][:PREMIUM_ISSUE_CAP]
    candidates: list[dict] = []
    for issue in issues:
        evidence = issue.get("evidence") or {}
        impact = issue.get("predicted_impact") or {}
        priority = float(issue.get("priority_score") or 0)
        money = impact.get("estimated_recovered_revenue")
        if money is None:
            money = impact.get("estimated_cost_saved")
        money_score = None
        if money is not None and average_order_value:
            money_score = min(100.0, 100.0 * float(money) / float(average_order_value))
        impact_value = 0.7 * priority + 0.3 * money_score if money_score is not None else priority
        affected = evidence.get("affected_cases")
        frequency = (
            100.0 * float(affected) / case_count if affected is not None and case_count else None
        )
        result = _bps_result(
            impact_value,
            trs_score,
            frequency,
            PREMIUM_FEASIBILITY.get(str(issue.get("type")), 50.0),
        )
        texts = _premium_texts(issue, "en")
        owner_user_id = issue.get("owner_user_id")
        candidates.append(
            {
                "source_type": RecommendationSource.PREMIUM_ISSUE,
                "source_key": f"premium_issue:{issue.get('id')}",
                "title": texts["title"],
                "problem_description": texts["problem_description"],
                "suggested_action": texts["suggested_action"],
                "expected_outcome": texts["expected_outcome"],
                "bps": result,
                "risk_assessment_id": risk_assessment_id,
                "assignee_id": owner_user_id,
                "evidence": {
                    "premium_issue": issue,
                    "premium_priority_score": priority,
                    "premium_money_score": money_score,
                    "case_count": case_count,
                    "average_order_value": average_order_value,
                    "scenario_reduction_rate": impact.get("scenario_reduction_rate"),
                    "risk_assessment_id": risk_assessment_id,
                    "trs_score": trs_score,
                },
            }
        )
    return candidates


def build_candidates(inputs: dict) -> list[dict]:
    """All recommendation candidates for the collected inputs, in a
    deterministic order: confirmed findings (fix-first rank, then
    page, then rule — Batch #25: direct financial harm before
    pressure cues), then funnel steps in order, then the
    bottleneck."""
    latest = inputs["risk_assessment"]
    risk_id = str(latest.id) if latest is not None else None
    trs_score = inputs["trs_score"]
    candidates = [
        _finding_candidate(f, inputs["counted_findings"], trs_score, risk_id)
        for f in sorted(
            inputs["confirmed_findings"],
            key=lambda item: (
                fix_priority_rank_for_category(item.category),
                item.page_url,
                item.rule_id,
            ),
        )
    ]
    candidates.extend(_journey_candidates(inputs["journey"], trs_score, risk_id))
    bottleneck = _bottleneck_candidate(inputs["mining"], inputs["traces"], trs_score, risk_id)
    if bottleneck is not None:
        candidates.append(bottleneck)
    candidates.extend(_premium_candidates(inputs.get("premium"), trs_score, risk_id))
    return candidates


# ---------------------------------------------------------------------------
# Generation + CRUD + lifecycle
# ---------------------------------------------------------------------------


def _premium_inputs_summary(
    premium: dict | None,
    created: list[Recommendation],
    skipped: list[Recommendation],
) -> dict:
    """Generation-result summary for the Premium layer (26.78)."""
    premium = premium or {"status": "not_premium", "comparison": None}
    comparison = premium.get("comparison") or {}
    issues = comparison.get("issues") or []
    qualifying = [
        issue
        for issue in issues
        if float(issue.get("priority_score") or 0) >= PREMIUM_ISSUE_MIN_PRIORITY
    ]
    return {
        "status": premium.get("status", "not_premium"),
        "issue_count": len(issues),
        "qualifying_issue_count": len(qualifying),
        "candidate_cap": PREMIUM_ISSUE_CAP,
        "created": sum(
            1 for rec in created if rec.source_type == RecommendationSource.PREMIUM_ISSUE
        ),
        "skipped": sum(
            1 for rec in skipped if rec.source_type == RecommendationSource.PREMIUM_ISSUE
        ),
    }


async def generate_recommendations(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    created_by_id: uuid.UUID | None,
    dataset_id: uuid.UUID | None = None,
    audit_job_id: uuid.UUID | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    session_timeout_minutes: int = 30,
) -> dict:
    """Collect the real inputs, build candidates, and store the ones
    that are not already open for the same source. Returns the created
    and skipped recommendations plus the input summary — creating
    nothing when there is nothing to recommend from is a result, not
    an error."""
    inputs = await _collect_inputs(
        db,
        organization_id,
        website_id,
        dataset_id,
        audit_job_id,
        start,
        end,
        session_timeout_minutes,
    )
    candidates = build_candidates(inputs)
    created: list[Recommendation] = []
    skipped: list[Recommendation] = []
    for candidate in candidates:
        existing = await db.execute(
            select(Recommendation).where(
                Recommendation.organization_id == organization_id,
                Recommendation.website_id == website_id,
                Recommendation.source_key == candidate["source_key"],
                Recommendation.status.not_in(TERMINAL_STATUSES),
            )
        )
        open_rec = existing.scalar_one_or_none()
        if open_rec is not None:
            skipped.append(open_rec)
            continue
        # Batch 26.78: an open Premium remediation task for the same
        # bottleneck transition already covers a premium bottleneck
        # issue — skip instead of duplicating the work item.
        if candidate["source_type"] == RecommendationSource.PREMIUM_ISSUE:
            issue = candidate["evidence"].get("premium_issue") or {}
            if issue.get("type") == "bottleneck":
                remediation_key = (
                    f"process_bottleneck:{issue.get('from_activity')}->{issue.get('to_activity')}"
                )
                remediation_rows = await db.execute(
                    select(Recommendation).where(
                        Recommendation.organization_id == organization_id,
                        Recommendation.website_id == website_id,
                        Recommendation.source_key == remediation_key,
                        Recommendation.status.not_in(TERMINAL_STATUSES),
                    )
                )
                remediation = remediation_rows.scalar_one_or_none()
                if remediation is not None:
                    skipped.append(remediation)
                    continue
        bps = candidate["bps"]
        rec = Recommendation(
            organization_id=organization_id,
            website_id=website_id,
            risk_assessment_id=(
                uuid.UUID(candidate["risk_assessment_id"])
                if candidate["risk_assessment_id"]
                else None
            ),
            source_type=candidate["source_type"],
            source_key=candidate["source_key"],
            title=candidate["title"],
            problem_description=candidate["problem_description"],
            suggested_action=candidate["suggested_action"],
            expected_outcome=candidate["expected_outcome"],
            status=RecommendationStatus.DRAFT,
            priority=bps["priority"],
            bps_score=bps["score"],
            formula_version=FORMULA_VERSION,
            components=bps["components"],
            evidence=candidate["evidence"],
            assignee_id=(
                uuid.UUID(candidate["assignee_id"]) if candidate.get("assignee_id") else None
            ),
            created_by_id=created_by_id,
        )
        db.add(rec)
        await db.flush()
        _add_history(
            db,
            rec.id,
            None,
            RecommendationStatus.DRAFT.value,
            created_by_id,
        )
        created.append(rec)
    await db.flush()
    slowest = inputs["mining"]["bottlenecks"]["slowest_transition"]
    return {
        "created": created,
        "skipped": skipped,
        "inputs": {
            "confirmed_findings": len(inputs["confirmed_findings"]),
            "counted_findings": len(inputs["counted_findings"]),
            "risk_assessment_id": (
                str(inputs["risk_assessment"].id) if inputs["risk_assessment"] else None
            ),
            "trs_score": inputs["trs_score"],
            "total_sessions": inputs["journey"]["totals"]["total_sessions"],
            "total_events": inputs["journey"]["totals"]["total_events"],
            "top_abandonment_step": inputs["journey"]["abandonment"]["top_abandonment_step"],
            "overall_conversion": (
                inputs["journey"]["funnel"][-1]["overall_conversion"]
                if inputs["journey"]["funnel"]
                else None
            ),
            "slowest_transition": slowest,
            "total_traces": inputs["mining"]["totals"]["total_traces"],
            "overall_fitness": inputs["mining"]["conformance"]["overall_fitness"],
            "premium": _premium_inputs_summary(inputs.get("premium"), created, skipped),
            "scope": inputs["scope"],
        },
    }


def recommendation_response(rec: Recommendation, lang: str = "en") -> dict:
    """Serialise a stored recommendation. ``lang="vi"`` renders the
    four text fields in Vietnamese from the stored evidence
    (Batch #11); everything else is unchanged. The default is
    English, so report snapshots (Phase 11) and the MCP server keep
    the canonical stored text."""
    texts = localise_recommendation_texts(rec, lang)
    return {
        "id": str(rec.id),
        "organization_id": str(rec.organization_id),
        "website_id": str(rec.website_id),
        "risk_assessment_id": str(rec.risk_assessment_id) if rec.risk_assessment_id else None,
        "source_type": rec.source_type.value,
        "source_key": rec.source_key,
        "title": texts["title"],
        "problem_description": texts["problem_description"],
        "suggested_action": texts["suggested_action"],
        "expected_outcome": texts["expected_outcome"],
        "status": rec.status.value,
        "priority": rec.priority,
        "bps_score": rec.bps_score,
        "formula_version": rec.formula_version,
        "formula": FORMULA,
        # Legacy rows may hold empty/partial JSON; never 500 listing.
        "components": rec.components if isinstance(rec.components, dict) else {},
        "evidence": rec.evidence if isinstance(rec.evidence, dict) else {},
        "assignee_id": str(rec.assignee_id) if rec.assignee_id else None,
        "due_date": rec.due_date.isoformat() if rec.due_date else None,
        "completed_at": rec.completed_at.isoformat() if rec.completed_at else None,
        "created_by_id": str(rec.created_by_id) if rec.created_by_id else None,
        "created_at": rec.created_at.isoformat() if rec.created_at else None,
        "updated_at": rec.updated_at.isoformat() if rec.updated_at else None,
    }


async def list_recommendations(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    page: int,
    page_size: int,
    status: RecommendationStatus | None = None,
    priority: str | None = None,
    source_type: RecommendationSource | None = None,
    assignee_id: uuid.UUID | None = None,
) -> tuple[list[Recommendation], int]:
    stmt = select(Recommendation).where(
        Recommendation.organization_id == organization_id,
        Recommendation.website_id == website_id,
    )
    if status is not None:
        stmt = stmt.where(Recommendation.status == status)
    if priority is not None:
        stmt = stmt.where(Recommendation.priority == priority)
    if source_type is not None:
        stmt = stmt.where(Recommendation.source_type == source_type)
    if assignee_id is not None:
        stmt = stmt.where(Recommendation.assignee_id == assignee_id)
    total_row = await db.execute(select(func.count()).select_from(stmt.subquery()))
    # Highest BPS first; unscored recommendations last, then newest.
    rows = await db.execute(
        stmt.order_by(
            Recommendation.bps_score.is_(None),
            Recommendation.bps_score.desc(),
            Recommendation.created_at.desc(),
        )
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows.scalars().all()), int(total_row.scalar_one())


async def get_recommendation(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    recommendation_id: uuid.UUID,
) -> Recommendation:
    rec = await db.get(Recommendation, recommendation_id)
    if rec is None or rec.organization_id != organization_id or rec.website_id != website_id:
        raise HTTPException(status_code=404, detail="Recommendation not found")
    return rec


async def change_status(
    db: AsyncSession,
    rec: Recommendation,
    member: OrganizationMember,
    target: RecommendationStatus,
    note: str | None,
) -> Recommendation:
    """Move a recommendation through the lifecycle. An invalid
    transition is 409; approving / rejecting as an Analyst is 403
    (management decision — see the model docstring)."""
    current = rec.status
    if target == current or target not in VALID_TRANSITIONS.get(current, frozenset()):
        raise HTTPException(
            status_code=409,
            detail=f"Cannot move a recommendation from {current.value} to {target.value}",
        )
    if target in (RecommendationStatus.APPROVED, RecommendationStatus.REJECTED) and (
        member.role.value not in APPROVAL_ROLES
    ):
        raise HTTPException(
            status_code=403,
            detail=f"Role {member.role.value} may not approve or reject recommendations",
        )
    rec.status = target
    if target == RecommendationStatus.COMPLETED:
        rec.completed_at = datetime.now(UTC)
    _add_history(db, rec.id, current.value, target.value, member.user_id, note)
    # Phase 11: a lifecycle move is a key action in the activity log.
    activity_log_service.record(
        db,
        rec.organization_id,
        member.user_id,
        activity_log_service.ACTION_RECOMMENDATION_STATUS_CHANGED,
        "recommendation",
        rec.id,
        {"from_status": current.value, "to_status": target.value},
    )
    await db.flush()
    await db.refresh(rec)
    return rec


async def update_recommendation(
    db: AsyncSession,
    organization_id: uuid.UUID,
    rec: Recommendation,
    assignee_id: uuid.UUID | None,
    assignee_provided: bool,
    due_date: date | None,
    due_date_provided: bool,
    title: str | None,
    problem_description: str | None,
    suggested_action: str | None,
    expected_outcome: str | None,
) -> Recommendation:
    """Assign / schedule a recommendation, and edit its content while
    it is still a Draft. Content edits after Draft are 409 — a
    recommendation under review must be sent back to Draft first,
    so the history shows the rework instead of silently rewriting
    approved text."""
    changed = False
    if assignee_provided:
        if assignee_id is not None:
            member_row = await db.execute(
                select(OrganizationMember).where(
                    OrganizationMember.organization_id == organization_id,
                    OrganizationMember.user_id == assignee_id,
                )
            )
            if member_row.scalar_one_or_none() is None:
                raise HTTPException(
                    status_code=404, detail="Assignee is not a member of this organization"
                )
        rec.assignee_id = assignee_id
        changed = True
    if due_date_provided:
        rec.due_date = due_date
        changed = True
    content = {
        "title": title,
        "problem_description": problem_description,
        "suggested_action": suggested_action,
        "expected_outcome": expected_outcome,
    }
    if any(value is not None for value in content.values()):
        if rec.status != RecommendationStatus.DRAFT:
            raise HTTPException(
                status_code=409,
                detail="Recommendation content can only be edited while it is a Draft",
            )
        for field, value in content.items():
            if value is not None:
                setattr(rec, field, value)
                changed = True
    if not changed:
        raise HTTPException(status_code=422, detail="Nothing to update")
    await db.flush()
    await db.refresh(rec)
    return rec


async def list_history(
    db: AsyncSession,
    recommendation_id: uuid.UUID,
    page: int,
    page_size: int,
) -> tuple[list[RecommendationHistory], int]:
    total_row = await db.execute(
        select(func.count())
        .select_from(RecommendationHistory)
        .where(RecommendationHistory.recommendation_id == recommendation_id)
    )
    rows = await db.execute(
        select(RecommendationHistory)
        .where(RecommendationHistory.recommendation_id == recommendation_id)
        .order_by(RecommendationHistory.created_at.asc(), RecommendationHistory.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows.scalars().all()), int(total_row.scalar_one())


def history_response(entry: RecommendationHistory) -> dict:
    return {
        "id": str(entry.id),
        "recommendation_id": str(entry.recommendation_id),
        "from_status": entry.from_status,
        "to_status": entry.to_status,
        "changed_by_id": str(entry.changed_by_id) if entry.changed_by_id else None,
        "note": entry.note,
        "created_at": entry.created_at.isoformat() if entry.created_at else None,
    }


async def count_recommendations_for_org(db: AsyncSession, organization_id: uuid.UUID) -> int:
    row = await db.execute(
        select(func.count())
        .select_from(Recommendation)
        .where(Recommendation.organization_id == organization_id)
    )
    return int(row.scalar_one())


# --- Batch 26.76: deleting recommendations -------------------------------
#
# Generation skips a source that already has an open recommendation,
# so Cancelled / Rejected rows pile up beside their replacements and
# a stale Draft could only be cancelled, never removed. Deletion is
# deliberately narrow (see DELETABLE_STATUSES / OLD_STATUSES in the
# model) and Owner / Admin only (``recommendation.delete``).
#
# References: RecommendationHistory cascades at the database level,
# but the rows are deleted explicitly here too so the behaviour does
# not depend on the engine enforcing foreign keys (SQLite in tests
# does not, by default). Assignment notifications carry only an
# entity id, so they are removed with the recommendation instead of
# leaving a bell entry pointing at a row that no longer exists.
# Stored report snapshots are JSON copies and stay untouched.


async def _delete_rows(db: AsyncSession, recommendations: list[Recommendation]) -> None:
    ids = [rec.id for rec in recommendations]
    if not ids:
        return
    await db.execute(
        delete(RecommendationHistory).where(RecommendationHistory.recommendation_id.in_(ids))
    )
    await db.execute(
        delete(UserNotification).where(
            UserNotification.entity_type == "recommendation",
            UserNotification.entity_id.in_(ids),
        )
    )
    await db.execute(delete(Recommendation).where(Recommendation.id.in_(ids)))


async def delete_recommendation(
    db: AsyncSession, rec: Recommendation, member: OrganizationMember
) -> dict:
    """Delete one Draft / Cancelled / Rejected recommendation.

    Anything under review, approved, in progress or completed is a
    409: cancel or reject it through the lifecycle first where that
    is valid, and Completed work is kept as proof. Deleting a Draft
    frees its source, so the next generation creates a fresh
    recommendation from the current data."""
    if rec.status not in DELETABLE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail=(
                f"A recommendation in status {rec.status.value} cannot be deleted; "
                "only draft, cancelled or rejected recommendations can"
            ),
        )
    detail = {
        "title": rec.title,
        "status": rec.status.value,
        "source_type": rec.source_type.value,
        "website_id": str(rec.website_id),
    }
    # Same transaction as the delete: a rollback leaves no log row
    # claiming a deletion that never happened.
    activity_log_service.record(
        db,
        rec.organization_id,
        member.user_id,
        activity_log_service.ACTION_RECOMMENDATION_DELETED,
        "recommendation",
        rec.id,
        detail,
    )
    await _delete_rows(db, [rec])
    await db.flush()
    return {"deleted": 1, "status": detail["status"]}


async def cleanup_old_recommendations(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    member: OrganizationMember,
) -> dict:
    """Delete every Cancelled + Rejected recommendation of ONE
    website. Drafts stay (they are still actionable, and generation
    will keep skipping their sources), as do approved, in-progress
    and completed work. Returns the exact counts removed."""
    rows = await db.execute(
        select(Recommendation).where(
            Recommendation.organization_id == organization_id,
            Recommendation.website_id == website_id,
            Recommendation.status.in_(OLD_STATUSES),
        )
    )
    old = list(rows.scalars().all())
    cancelled = sum(1 for rec in old if rec.status == RecommendationStatus.CANCELLED)
    rejected = len(old) - cancelled
    if old:
        activity_log_service.record(
            db,
            organization_id,
            member.user_id,
            activity_log_service.ACTION_RECOMMENDATIONS_CLEANED_UP,
            "website",
            website_id,
            {"deleted": len(old), "cancelled": cancelled, "rejected": rejected},
        )
        await _delete_rows(db, old)
        await db.flush()
    return {"deleted": len(old), "cancelled": cancelled, "rejected": rejected}
