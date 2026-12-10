"""BPS unit tests (Phase 10, Workflow 9).

``compute_bps`` is a pure function, so the exact component scores,
total and priority are pinned here with hand-computed numbers — no
database, no HTTP. The fixture:

* I = 80, R = 60, F = 40, C = 90
* BPS = 0.40·80 + 0.30·60 + 0.20·40 + 0.10·90
*     = 32 + 18 + 8 + 9 = 67.0 → high
"""

from __future__ import annotations

import uuid

import pytest

from app.models.findings import Finding, PatternCategory, Severity
from app.models.recommendations import (
    Recommendation,
    RecommendationSource,
    RecommendationStatus,
)
from app.services.recommendation_service import (
    action_template_for_category,
    action_template_vi_for_category,
    build_candidates,
    category_label_for,
    category_label_vi_for,
    compute_bps,
    feasibility_for_category,
    fix_priority_rank_for_category,
    localise_recommendation_texts,
    priority_for,
    recommendation_response,
)


def test_exact_components_total_and_priority():
    result = compute_bps(80.0, 60.0, 40.0, 90.0)
    assert result["formula_version"] == "BPS-1.0"
    assert result["components"] == {
        "impact": 80.0,
        "risk": 60.0,
        "frequency": 40.0,
        "feasibility": 90.0,
        "weights_used": {
            "impact": 0.40,
            "risk": 0.30,
            "frequency": 0.20,
            "feasibility": 0.10,
        },
    }
    assert result["score"] == 67.0
    assert result["priority"] == "high"


def test_missing_risk_renormalises_weights():
    # No risk assessment yet: R is missing, not 0 — the score is the
    # weighted mean over I, F and C alone.
    # (0.40·80 + 0.20·40 + 0.10·90) / 0.70 = 49 / 0.70 = 70.0
    result = compute_bps(80.0, None, 40.0, 90.0)
    assert result["components"]["risk"] is None
    assert result["components"]["weights_used"] == {
        "impact": 0.40,
        "frequency": 0.20,
        "feasibility": 0.10,
    }
    assert result["score"] == 70.0
    assert result["priority"] == "high"


def test_empty_inputs_give_null_score_not_zero():
    result = compute_bps(None, None, None, None)
    assert result["components"]["weights_used"] == {}
    assert result["score"] is None
    assert result["priority"] is None


def test_single_component_is_the_score():
    # Only Impact is known: BPS is Impact alone, not 0.40 · Impact.
    result = compute_bps(50.0, None, None, None)
    assert result["score"] == 50.0
    assert result["priority"] == "high"


def test_out_of_range_component_is_a_bug_not_a_score():
    with pytest.raises(ValueError):
        compute_bps(101.0, None, None, None)
    with pytest.raises(ValueError):
        compute_bps(None, -1.0, None, None)


@pytest.mark.parametrize(
    "score,priority",
    [
        (None, None),
        (0.0, "low"),
        (24.9999, "low"),
        (25.0, "medium"),
        (49.9999, "medium"),
        (50.0, "high"),
        (74.9999, "high"),
        (75.0, "critical"),
        (100.0, "critical"),
    ],
)
def test_priority_thresholds(score, priority):
    assert priority_for(score) == priority


# ---------------------------------------------------------------------------
# Vietnamese rendering (Batch #11)
# ---------------------------------------------------------------------------


def _row(source_type, evidence, title="Stored English title"):
    """An in-memory Recommendation row (never persisted): the
    localiser only reads the four text fields, source_type and
    evidence."""
    return Recommendation(
        source_type=source_type,
        title=title,
        problem_description="Stored English problem.",
        suggested_action="Stored English action.",
        expected_outcome="Stored English outcome.",
        status=RecommendationStatus.DRAFT,
        evidence=evidence,
    )


def test_vi_journey_payment_initiated_exact_text():
    """The user's real recommendation #1: 2 of 5 sessions dropped
    off at Payment Initiated (40%), overall conversion 20%."""
    rec = _row(
        RecommendationSource.JOURNEY,
        {
            "funnel_step": "Payment Initiated",
            "from_activity": "Checkout Started",
            "sessions_reached_before": 5,
            "sessions_reached": 3,
            "dropoff_sessions": 2,
            "dropoff_rate": 0.4,
            "total_sessions": 10,
            "overall_conversion": 0.2,
        },
    )
    texts = localise_recommendation_texts(rec, "vi")
    assert texts["title"] == (
        "Giảm tỷ lệ không tiếp tục tại Khởi tạo thanh toán "
        "(Bắt đầu thanh toán → Khởi tạo thanh toán)"
    )
    assert texts["problem_description"] == (
        "2 trong 5 phiên (40% trong số các phiên đã tới Bắt đầu thanh toán) "
        "đã không tới Khởi tạo thanh toán."
    )
    assert texts["suggested_action"] == (
        "Kiểm tra bước Bắt đầu thanh toán → Khởi tạo thanh toán "
        "(tải trang, form khó dùng, chi phí chưa rõ, lỗi thanh toán) "
        "và sửa chỗ vướng nhất, rồi đo lại phễu."
    )
    assert texts["expected_outcome"] == (
        "Tỷ lệ không tiếp tục tại Khởi tạo thanh toán giảm và ít phiên không tiếp tục hơn ở đây."
    )


def test_en_stored_journey_outcome_drops_stale_overall_clause():
    """Batch 26.17: old stored English outcomes promised conversion
    would rise above a rate frozen in evidence; rendering drops it."""
    rec = _row(RecommendationSource.JOURNEY, {})
    rec.expected_outcome = (
        "Drop-off at Added to Cart falls and fewer sessions are lost there. "
        "Overall conversion rises above 20%."
    )
    texts = localise_recommendation_texts(rec, "en")
    assert texts["expected_outcome"] == (
        "Drop-off at Added to Cart falls and fewer sessions are lost there."
    )


def test_vi_journey_without_dropoff_rate_and_overall():
    rec = _row(
        RecommendationSource.JOURNEY,
        {
            "funnel_step": "Added to Cart",
            "from_activity": "Product Viewed",
            "sessions_reached_before": 10,
            "sessions_reached": 7,
            "dropoff_sessions": 3,
            "dropoff_rate": None,
            "total_sessions": 10,
            "overall_conversion": None,
        },
    )
    texts = localise_recommendation_texts(rec, "vi")
    assert texts["title"] == (
        "Giảm tỷ lệ không tiếp tục tại Thêm vào giỏ hàng (Xem sản phẩm → Thêm vào giỏ hàng)"
    )
    assert texts["problem_description"] == "3 phiên đã không tới Thêm vào giỏ hàng."
    assert "Tỉ lệ chuyển đổi chung" not in texts["expected_outcome"]


def test_vi_journey_unknown_activity_falls_back_to_english_name():
    rec = _row(
        RecommendationSource.JOURNEY,
        {
            "funnel_step": "Custom Step",
            "from_activity": "Product Viewed",
            "sessions_reached_before": 4,
            "sessions_reached": 3,
            "dropoff_sessions": 1,
            "dropoff_rate": 0.25,
            "total_sessions": 10,
            "overall_conversion": 0.2,
        },
    )
    texts = localise_recommendation_texts(rec, "vi")
    assert texts["title"] == (
        "Giảm tỷ lệ không tiếp tục tại Custom Step "
        "(Xem sản phẩm → Custom Step)"
    )
    assert (
        "1 trong 4 phiên (25% trong số các phiên đã tới Xem sản phẩm)"
        in texts["problem_description"]
    )


def test_vi_bottleneck_seconds_and_fitness_clause():
    """The user's real bottleneck: median 1200 s. The template
    keeps seconds (1200 giây) — it does not convert to minutes."""
    rec = _row(
        RecommendationSource.BOTTLENECK,
        {
            "from_activity": "Product Viewed",
            "to_activity": "Order Completed",
            "median_seconds": 1200.0,
            "mean_seconds": 1200.0,
            "count": 1,
            "total_transitions": 20,
            "total_traces": 10,
            "traces_with_transition": 1,
            "overall_fitness": 0.7133333333333334,
        },
    )
    texts = localise_recommendation_texts(rec, "vi")
    assert texts["title"] == "Điều tra chuyển đổi chậm nhất: Xem sản phẩm → Hoàn tất đơn hàng"
    assert texts["problem_description"] == (
        "Thời gian chờ trung vị 1200 giây (trung bình 1200 giây) "
        "trong 1 lượt chuyển đổi giữa Xem sản phẩm và Hoàn tất đơn hàng; "
        "độ phù hợp tổng thể là 0.7133."
    )
    assert texts["suggested_action"] == (
        "Điều tra vì sao khách phải chờ giữa Xem sản phẩm và Hoàn tất đơn hàng "
        "(trang chậm, thêm bước, hướng dẫn chưa rõ) rồi rút ngắn hoặc bỏ "
        "bước chờ, sau đó chạy lại khai phá quy trình."
    )
    assert texts["expected_outcome"] == (
        "Thời gian chờ trung vị trên chuyển đổi này giảm và nhiều "
        "trường hợp đi theo phễu chuẩn hơn."
    )


def test_vi_bottleneck_without_fitness_omits_the_clause():
    rec = _row(
        RecommendationSource.BOTTLENECK,
        {
            "from_activity": "Product Viewed",
            "to_activity": "Order Completed",
            "median_seconds": 60.0,
            "mean_seconds": 90.0,
            "count": 2,
        },
    )
    texts = localise_recommendation_texts(rec, "vi")
    assert texts["problem_description"] == (
        "Thời gian chờ trung vị 60 giây (trung bình 90 giây) "
        "trong 2 lượt chuyển đổi giữa Xem sản phẩm và Hoàn tất đơn hàng."
    )


def test_vi_finding_title_stays_stored_and_texts_are_vietnamese():
    """The finding title and the engine explanation are not in the
    evidence, so they cannot be re-derived: the title stays exactly
    as stored and the problem has no explanation clause."""
    rec = _row(
        RecommendationSource.FINDING,
        {
            "category": "scarcity",
            "severity": "medium",
            "rule_id": "SC-01",
            "rule_name": "Low stock claim",
            "page_url": "https://example.com/checkout",
            "matched_text": "Only 2 left in stock",
            "same_rule_counted_findings": 1,
            "total_counted_findings": 10,
        },
        title="Only 2 left in stock — order soon!",
    )
    texts = localise_recommendation_texts(rec, "vi")
    assert texts["title"] == "Only 2 left in stock — order soon!"
    assert texts["problem_description"] == (
        "Phát hiện khan hiếm đã xác nhận (SC-01) trên "
        "https://example.com/checkout: 'Only 2 left in stock'. "
        "Có 1 trong 10 phát hiện đã đếm cùng quy tắc này."
    )
    assert texts["suggested_action"] == (
        "Xóa hoặc chứng minh nội dung khan hiếm trên https://example.com/checkout "
        "(hiển thị số lượng tồn kho thật, hoặc bỏ đồng hồ đếm ngược) "
        "và kiểm tra lại trang. Lưu ý: khách quen có thể dần bớt nhạy với nội dung "
        "khan hiếm (quen dần), nhưng con số tồn kho vẫn phải thật — hãy kiểm chứng "
        "tính thật và cập nhật của nó."
    )
    assert texts["expected_outcome"] == (
        "Phát hiện đã xác nhận không còn xuất hiện khi quét lại trang, "
        "và bước thanh toán mà nó ảnh hưởng đã minh bạch với khách hàng."
    )


def test_vi_finding_unknown_category_falls_back_to_stored():
    rec = _row(
        RecommendationSource.FINDING,
        {"category": "not_a_category", "page_url": "https://example.com", "matched_text": "x"},
    )
    texts = localise_recommendation_texts(rec, "vi")
    assert texts["title"] == "Stored English title"
    assert texts["problem_description"] == "Stored English problem."


def test_vi_missing_evidence_falls_back_to_stored():
    rec = _row(RecommendationSource.JOURNEY, {})
    assert localise_recommendation_texts(rec, "vi") == {
        "title": "Stored English title",
        "problem_description": "Stored English problem.",
        "suggested_action": "Stored English action.",
        "expected_outcome": "Stored English outcome.",
    }
    rec_no_evidence = _row(RecommendationSource.BOTTLENECK, None)
    assert localise_recommendation_texts(rec_no_evidence, "vi")["title"] == ("Stored English title")


def test_en_returns_stored_text_unchanged():
    rec = _row(
        RecommendationSource.JOURNEY,
        {
            "funnel_step": "Payment Initiated",
            "from_activity": "Checkout Started",
            "sessions_reached_before": 5,
            "sessions_reached": 3,
            "dropoff_sessions": 2,
            "dropoff_rate": 0.4,
            "total_sessions": 10,
            "overall_conversion": 0.2,
        },
    )
    assert localise_recommendation_texts(rec, "en") == {
        "title": "Stored English title",
        "problem_description": "Stored English problem.",
        "suggested_action": "Stored English action.",
        "expected_outcome": "Stored English outcome.",
    }


def test_recommendation_response_lang_vi_only_changes_texts():
    rec = _row(
        RecommendationSource.JOURNEY,
        {
            "funnel_step": "Payment Initiated",
            "from_activity": "Checkout Started",
            "sessions_reached_before": 5,
            "sessions_reached": 3,
            "dropoff_sessions": 2,
            "dropoff_rate": 0.4,
            "total_sessions": 10,
            "overall_conversion": 0.2,
        },
    )
    rec.id = uuid.uuid4()
    rec.organization_id = uuid.uuid4()
    rec.website_id = uuid.uuid4()
    rec.components = {"impact": 40.0, "risk": 16.9792, "frequency": 20.0, "feasibility": 60.0}
    rec.bps_score = 31.0938
    rec.priority = "medium"
    rec.formula_version = "BPS-1.0"
    body = recommendation_response(rec, "vi")
    assert body["title"].startswith("Giảm tỷ lệ không tiếp tục tại Khởi tạo thanh toán")
    assert body["bps_score"] == 31.0938
    assert body["priority"] == "medium"
    assert body["components"]["impact"] == 40.0
    assert body["evidence"]["dropoff_sessions"] == 2
    assert body["formula_version"] == "BPS-1.0"


# ---------------------------------------------------------------------------
# Mathur 7 templates + fix-first order — Batch #25
# ---------------------------------------------------------------------------

_NEW_CATEGORIES = (
    "misdirection",
    "social_proof",
    "forced_action",
    "obstruction",
    "urgency",
)


def test_mathur7_templates_use_finding_evidence():
    """Every new template renders from the finding's own page and
    matched text — no invented content."""
    for category in _NEW_CATEGORIES:
        template = action_template_for_category(category)
        assert template is not None, category
        rendered = template.format(
            page_url="https://example.com/checkout", matched_text="Only today!"
        )
        assert "https://example.com/checkout" in rendered
        assert "'Only today!'" in rendered
        vi = action_template_vi_for_category(category)
        assert vi is not None, category
        rendered_vi = vi.format(page_url="https://example.com/checkout", matched_text="Only today!")
        assert "https://example.com/checkout" in rendered_vi
        assert "'Only today!'" in rendered_vi


def test_mathur7_templates_exact_english_text():
    assert action_template_for_category("misdirection") == (
        "Remove or tone down the element on {page_url} that steers attention "
        "away from the customer's real choice ({matched_text!r}) so the "
        "important option is as visible as the promoted one, and re-audit "
        "the page."
    )
    assert action_template_for_category("forced_action") == (
        "Remove the forced step on {page_url} ({matched_text!r}) so the "
        "customer can complete the purchase without creating an account or "
        "accepting an unrelated condition, and re-audit the page."
    )
    assert action_template_for_category("obstruction") == (
        "Make cancelling or undoing as easy as signing up on {page_url} "
        "({matched_text!r}) — add a clear, working cancel or undo path "
        "where the customer entered — and re-audit the page."
    )
    assert action_template_for_category("urgency") == (
        "Remove or substantiate the urgency wording on {page_url} "
        "({matched_text!r}) — show a real deadline, or remove the "
        "countdown — and re-audit the page."
    )
    assert action_template_for_category("social_proof") == (
        "Remove or substantiate the social-proof claim on {page_url} "
        "({matched_text!r}) — show only real, verifiable reviews or counts "
        "— and re-audit the page."
    )


def test_mathur7_feasibility_values():
    assert feasibility_for_category("misdirection") == 70.0
    assert feasibility_for_category("social_proof") == 80.0
    assert feasibility_for_category("forced_action") == 60.0
    assert feasibility_for_category("obstruction") == 50.0
    assert feasibility_for_category("urgency") == 80.0
    # Old categories are unchanged through the same resolver.
    assert feasibility_for_category(PatternCategory.PRESELECTION) == 90.0
    assert feasibility_for_category(PatternCategory.SCARCITY) == 80.0
    assert feasibility_for_category(PatternCategory.SNEAKING) == 60.0
    assert feasibility_for_category(PatternCategory.HIDDEN_COSTS) == 50.0
    assert feasibility_for_category("not_a_category") is None


def test_fix_priority_rank_direct_harm_first():
    for category in ("sneaking", "forced_action", "obstruction"):
        assert fix_priority_rank_for_category(category) == 1
    for category in ("hidden_costs", "preselection"):
        assert fix_priority_rank_for_category(category) == 2
    for category in ("urgency", "scarcity", "social_proof"):
        assert fix_priority_rank_for_category(category) == 3
    assert fix_priority_rank_for_category("not_a_category") == 99


def test_mathur7_labels():
    assert category_label_for("forced_action") == "forced action"
    assert category_label_vi_for("forced_action") == "ép buộc hành động"
    assert category_label_for("obstruction") == "obstruction"
    assert category_label_vi_for("obstruction") == "cản trở"
    assert category_label_for("not_a_category") is None
    assert category_label_vi_for("not_a_category") is None
    # Old enum categories still resolve through the same functions.
    assert category_label_for(PatternCategory.SNEAKING) == "sneaking"
    assert category_label_vi_for(PatternCategory.SNEAKING) == "lén lút"


def test_old_category_templates_unchanged_through_resolvers():
    assert action_template_for_category(PatternCategory.SNEAKING).startswith(
        "Remove the item or add-on that is added without an explicit choice"
    )
    assert action_template_for_category(PatternCategory.PRESELECTION).startswith(
        "Change the pre-selected option"
    )
    assert action_template_for_category("not_a_category") is None
    assert action_template_vi_for_category("not_a_category") is None


def test_scarcity_template_carries_habituation_note():
    en = action_template_for_category(PatternCategory.SCARCITY)
    assert "habituation" in en
    assert "must still be genuine" in en
    vi = action_template_vi_for_category(PatternCategory.SCARCITY)
    assert "quen dần" in vi
    assert "vẫn phải thật" in vi


def test_vi_finding_new_category_renders_vietnamese():
    """A forced_action finding (Mathur 7) renders in Vietnamese
    from its evidence, like the old categories do."""
    rec = _row(
        RecommendationSource.FINDING,
        {
            "category": "forced_action",
            "severity": "high",
            "rule_id": "FA-01",
            "rule_name": "Account required to buy",
            "page_url": "https://example.com/checkout",
            "matched_text": "Create an account to continue",
            "same_rule_counted_findings": 2,
            "total_counted_findings": 5,
        },
        title="Account required to continue",
    )
    texts = localise_recommendation_texts(rec, "vi")
    assert texts["title"] == "Account required to continue"
    assert texts["problem_description"] == (
        "Phát hiện ép buộc hành động đã xác nhận (FA-01) trên "
        "https://example.com/checkout: 'Create an account to continue'. "
        "Có 2 trong 5 phát hiện đã đếm cùng quy tắc này."
    )
    assert texts["suggested_action"] == (
        "Bỏ bước ép buộc trên https://example.com/checkout "
        "('Create an account to continue') để khách hoàn tất mua hàng mà không cần "
        "tạo tài khoản hay chấp nhận điều kiện không liên quan, và kiểm tra lại trang."
    )


def _in_memory_finding(category, rule_id, page_url):
    """A Finding that was never persisted: the candidate builder
    only reads its fields."""
    return Finding(
        id=uuid.uuid4(),
        organization_id=uuid.uuid4(),
        detection_run_id=uuid.uuid4(),
        audit_job_id=None,
        page_url=page_url,
        category=category,
        severity=Severity.HIGH,
        rule_id=rule_id,
        rule_name="Rule",
        title="Title",
        explanation="Explanation",
        matched_text="matched",
        selector="div",
        confidence=80,
    )


def test_build_candidates_orders_direct_harm_before_scarcity():
    """A scarcity finding on an alphabetically earlier page still
    sorts after a sneaking finding: fix-first rank beats page
    order. The rank does not change BPS — both candidates keep
    the score the formula gives their own components."""
    scarcity = _in_memory_finding(PatternCategory.SCARCITY, "SC-01", "https://example.com/a")
    sneaking = _in_memory_finding(PatternCategory.SNEAKING, "SN-01", "https://example.com/z")
    inputs = {
        "risk_assessment": None,
        "trs_score": None,
        "confirmed_findings": [scarcity, sneaking],
        "counted_findings": [scarcity, sneaking],
        "journey": {"funnel": [], "totals": {"total_sessions": 0}},
        "mining": {
            "bottlenecks": {"slowest_transition": None},
            "totals": {"total_transitions": 0, "total_traces": 0},
            "conformance": {"overall_fitness": None, "total_cases": 0},
        },
        "traces": [],
    }
    candidates = build_candidates(inputs)
    assert [c["evidence"]["rule_id"] for c in candidates] == ["SN-01", "SC-01"]
    assert candidates[0]["evidence"]["fix_priority_rank"] == 1
    assert candidates[1]["evidence"]["fix_priority_rank"] == 3
    assert candidates[0]["bps"]["components"]["feasibility"] == 60.0
    assert candidates[1]["bps"]["components"]["feasibility"] == 80.0


def test_vi_finding_known_engine_title_is_translated():
    rec = _row(
        RecommendationSource.FINDING,
        {
            "category": "scarcity",
            "severity": "medium",
            "rule_id": "SC-01",
            "rule_name": "Low stock claim",
            "page_url": "https://example.com/checkout",
            "matched_text": "Only 2 left in stock",
            "same_rule_counted_findings": 1,
            "total_counted_findings": 10,
        },
        title="Scarcity message: only a few items left",
    )
    texts = localise_recommendation_texts(rec, "vi")
    assert texts["title"] == "Thông điệp khan hiếm: chỉ còn vài sản phẩm"
    assert localise_recommendation_texts(rec, "en")["title"] == (
        "Scarcity message: only a few items left"
    )
