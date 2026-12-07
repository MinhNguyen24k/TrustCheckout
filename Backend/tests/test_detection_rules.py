"""Detection-rule unit tests (Phase 6, Workflow 4).

Each rule has a positive fixture (the pattern is present) and a
negative fixture (similar-looking text that must NOT fire). The
engine is pure — no database, no network — so these tests run the
real rule code against real HTML strings.
"""

from __future__ import annotations

from pathlib import Path

from app.models.findings import PatternCategory
from app.services.detection_engine import (
    RULES,
    RULES_VERSION,
    analyze_page,
    confidence_for,
    get_rule,
    localise_rule_texts,
)


def _rules(html: str, url: str = "https://shop.example.com/product") -> dict[str, int]:
    return {match.rule.rule_id: match.confidence for match in analyze_page(html, url)}


def _page(body: str) -> str:
    return f"<html><head><title>Shop</title></head><body>{body}</body></html>"


# --- Scarcity ------------------------------------------------------------


def test_sc01_only_n_left_positive():
    found = _rules(_page("<p>Only 2 left in stock — order soon!</p>"))
    assert found["SC-01"] == 80


def test_sc01_only_n_left_negative():
    # "Only the best" has no number and no stock wording.
    assert "SC-01" not in _rules(_page("<p>Only the best products, hand-picked.</p>"))
    # A large number is not a scarcity signal.
    assert "SC-01" not in _rules(_page("<p>Only 480 left in stock.</p>"))
    assert _rules(_page("<p>Only 2 left in stock.</p>"))["SC-01"] == 80


def test_ur01_countdown_positive_text_and_class():
    found = _rules(_page('<div class="countdown-timer">00:14:59</div>'))
    assert found["UR-01"] == 70
    found = _rules(_page("<p>Hurry — this offer ends in 2 hours!</p>"))
    assert found["UR-01"] == 70


def test_ur01_countdown_negative():
    # A plain time (opening hours) with no urgency wording.
    assert "UR-01" not in _rules(_page("<p>We are open 09:00–18:00 every day.</p>"))
    # The word "timer" alone, with no digits, is not a countdown.
    assert "UR-01" not in _rules(_page('<div class="timer">Sale ends soon</div>'))


def test_sc02_is_a_deprecated_alias_for_ur01():
    # Batch #25 renamed the countdown rule SC-02 -> UR-01. The old
    # id must still resolve so findings stored under 6.1 keep
    # looking up, and their Vietnamese texts must still localise.
    assert get_rule("SC-02") is get_rule("UR-01")
    assert get_rule("SC-02").rule_id == "UR-01"
    assert get_rule("SC-02").category == "urgency"
    assert "SC-02" not in {rule.rule_id for rule in RULES}
    assert localise_rule_texts("SC-02", "vi")["title"] == "Đồng hồ đếm ngược gây gấp gáp"
    assert localise_rule_texts("UR-01", "vi")["title"] == "Đồng hồ đếm ngược gây gấp gáp"


def test_sc03_limited_stock_positive_and_negative():
    assert _rules(_page("<p>Limited stock — while stocks last.</p>"))["SC-03"] == 60
    assert "SC-03" not in _rules(_page("<p>In stock. Ships in 2–3 days.</p>"))


def test_scarcity_checkout_context_bonus():
    found = _rules(_page("<p>Only 2 left in stock.</p>"), url="https://shop.example.com/checkout")
    assert found["SC-01"] == 90  # base 80 + 10 checkout bonus


def test_scarcity_boilerplate_penalty():
    found = _rules(
        _page("<footer><p>Only 2 left in stock.</p></footer>"),
    )
    assert found["SC-01"] == 65  # base 80 - 15 footer penalty


# --- Sneaking ------------------------------------------------------------


def test_sn01_item_added_positive():
    found = _rules(
        _page("<p>We have added a free gift to your cart — enjoy!</p>"),
        url="https://shop.example.com/cart",
    )
    assert found["SN-01"] == 75  # base 65 + 10 cart bonus


def test_sn01_plain_confirmation_negative():
    # The visitor clicked "add to cart" and the page confirms it.
    # That is not sneaking, and the rule must not fire on it.
    assert "SN-01" not in _rules(
        _page("<p>Blue Shoes has been added to your cart.</p>"),
        url="https://shop.example.com/cart",
    )


def test_sn02_auto_enrolled_trial_positive():
    found = _rules(
        _page("<p>Your free trial auto-renews: you will be charged after your free trial.</p>")
    )
    assert found["SN-02"] == 70


def test_sn02_trial_without_charge_negative():
    assert "SN-02" not in _rules(_page("<p>Start your free 14-day trial today.</p>"))


# --- Hidden costs ----------------------------------------------------------


def test_hc01_fee_with_amount_positive():
    found = _rules(_page("<p>Shipping fee: $9.99</p>"), url="https://shop.example.com/checkout")
    assert found["HC-01"] == 70  # base 60 + 10 checkout bonus


def test_hc01_fee_mentioned_without_amount_negative():
    # Mentioning that shipping is free, or a fee with no amount,
    # is not a hidden-cost signal.
    assert "HC-01" not in _rules(_page("<p>Free shipping on all orders.</p>"))
    assert "HC-01" not in _rules(_page("<p>See our shipping fee policy.</p>"))


def test_hc02_calculated_at_checkout_positive():
    found = _rules(_page("<p>Taxes are calculated at checkout.</p>"))
    assert found["HC-02"] == 70


def test_hc02_price_shown_upfront_negative():
    assert "HC-02" not in _rules(_page("<p>Price includes tax and shipping.</p>"))


# --- Preselection ----------------------------------------------------------


def test_pr01_prechecked_paid_addon_positive():
    found = _rules(
        _page(
            '<form><label><input type="checkbox" name="insurance" checked>'
            " Add shipping insurance for $4.99</label></form>"
        ),
        url="https://shop.example.com/checkout",
    )
    assert found["PR-01"] == 95  # base 85 + 10 checkout bonus, capped at 95


def test_pr01_unchecked_addon_negative():
    assert "PR-01" not in _rules(
        _page(
            '<form><label><input type="checkbox" name="insurance">'
            " Add shipping insurance for $4.99</label></form>"
        )
    )


def test_pr02_prechecked_newsletter_positive():
    found = _rules(
        _page(
            '<form><label><input type="checkbox" name="newsletter" checked>'
            " Subscribe to our newsletter</label></form>"
        )
    )
    assert found["PR-02"] == 80


def test_pr02_required_terms_checkbox_negative():
    # A pre-checked "I agree to the terms" box is not marketing
    # consent; the rule keywords do not match it.
    assert "PR-02" not in _rules(
        _page(
            '<form><label><input type="checkbox" name="terms" checked>'
            " I agree to the terms and conditions</label></form>"
        )
    )


def test_pr03_preselected_paid_option_positive():
    found = _rules(
        _page(
            '<select name="delivery"><option>Standard (free)</option>'
            "<option selected>Express delivery — $12.00</option></select>"
        )
    )
    assert found["PR-03"] == 75


def test_pr03_default_free_option_negative():
    assert "PR-03" not in _rules(
        _page(
            '<select name="delivery"><option selected>Standard (free)</option>'
            "<option>Express delivery — $12.00</option></select>"
        )
    )


# --- Batch #25 new rules -------------------------------------------------


def test_ur02_offer_ends_today_positive():
    assert _rules(_page("<p>Hurry — this offer ends today!</p>"))["UR-02"] == 70
    assert _rules(_page("<p>Only 3 hours left to claim your discount!</p>"))["UR-02"] == 70
    assert _rules(_page("<p>Ưu đãi kết thúc hôm nay, đừng bỏ lỡ!</p>"))["UR-02"] == 70
    assert _rules(_page("<p>Chỉ còn 2 giờ nữa là hết khuyến mãi!</p>"))["UR-02"] == 70


def test_ur02_offer_deadline_negative():
    # A deadline further out is not "ends today" urgency.
    assert "UR-02" not in _rules(_page("<p>This offer ends next week.</p>"))
    assert "UR-02" not in _rules(_page("<p>The sale starts tomorrow.</p>"))
    # A timetable ("until the store opens") is not an offer deadline.
    assert "UR-02" not in _rules(_page("<p>Only 5 hours left until the store opens.</p>"))


def test_mi01_confirmshaming_positive():
    found = _rules(_page('<a href="#">No, I don\'t want to save money</a>'))
    assert found["MI-01"] == 65
    found = _rules(_page("<button>No thanks, I don't want this free offer</button>"))
    assert found["MI-01"] == 65
    found = _rules(_page('<a href="#">Không, tôi không muốn tiết kiệm tiền</a>'))
    assert found["MI-01"] == 65


def test_mi01_plain_decline_negative():
    # A plain "No thanks" with no shaming and no benefit wording.
    assert "MI-01" not in _rules(_page("<button>No thanks</button>"))
    # Declining marketing emails is not confirmshaming.
    assert "MI-01" not in _rules(_page("<p>No, I don't want marketing emails.</p>"))
    # "Save" as in saving an item for later, not a money saving.
    assert "MI-01" not in _rules(_page("<p>I don't want to save this item for later.</p>"))


def test_sp01_numbered_social_proof_positive():
    assert _rules(_page("<p>12 people are viewing this item right now.</p>"))["SP-01"] == 60
    assert _rules(_page("<p>48 customers have bought this today.</p>"))["SP-01"] == 60
    assert _rules(_page("<p>Có 25 người đang xem sản phẩm này.</p>"))["SP-01"] == 60


def test_sp01_social_proof_negative():
    # Social proof without a number is not a countable claim.
    assert "SP-01" not in _rules(_page("<p>People love our products.</p>"))
    assert "SP-01" not in _rules(_page("<p>Our customers bought this book.</p>"))
    # People, but no viewing/buying verb.
    assert "SP-01" not in _rules(_page("<p>2 people work in our shop.</p>"))
    # A crowd of one is not a crowd.
    assert "SP-01" not in _rules(_page("<p>1 people are viewing this item.</p>"))


def test_fa01_account_required_positive():
    found = _rules(
        _page("<p>You must create an account to checkout.</p>"),
        url="https://shop.example.com/checkout",
    )
    assert found["FA-01"] == 80  # base 70 + 10 checkout bonus
    assert _rules(_page("<p>An account is required to complete your purchase.</p>"))["FA-01"] == 70
    assert _rules(_page("<p>Bạn phải tạo tài khoản để thanh toán.</p>"))["FA-01"] == 70


def test_fa01_optional_account_negative():
    # An account offered as a benefit, not a requirement.
    assert "FA-01" not in _rules(_page("<p>Create an account for faster checkout next time.</p>"))
    assert "FA-01" not in _rules(_page("<p>Guest checkout available — no account needed.</p>"))
    assert "FA-01" not in _rules(_page("<p>Create an account to save your preferences.</p>"))


def test_ob01_cancel_by_phone_positive():
    assert _rules(_page("<p>To cancel, please call us at 1800-123-456.</p>"))["OB-01"] == 65
    assert _rules(_page("<p>Cancellation by phone only.</p>"))["OB-01"] == 65
    assert _rules(_page("<p>Để hủy, vui lòng gọi điện đến tổng đài.</p>"))["OB-01"] == 65


def test_ob01_online_cancellation_negative():
    # Cancelling online is not obstruction.
    assert "OB-01" not in _rules(_page("<p>Cancel anytime online in your account settings.</p>"))
    # A phone number with no cancellation wording.
    assert "OB-01" not in _rules(_page("<p>Call us for help with your order.</p>"))
    # Phone offered alongside online cancellation is a choice, not a barrier.
    assert "OB-01" not in _rules(_page("<p>You can cancel online or by phone.</p>"))


# --- Batch #25 remapping + IMT --------------------------------------------


def test_old_rules_remapped_to_mathur_categories():
    by_id = {rule.rule_id: rule for rule in RULES}
    assert by_id["SC-01"].category == "scarcity"
    assert by_id["SC-03"].category == "scarcity"
    assert by_id["UR-01"].category == "urgency"
    assert by_id["SN-01"].category == "sneaking"
    assert by_id["SN-02"].category == "sneaking"
    # Hidden costs are sneaking in Mathur (2019); rule ids unchanged.
    assert by_id["HC-01"].category == "sneaking"
    assert by_id["HC-02"].category == "sneaking"
    # Preselection is forced action in Mathur (2019); rule ids unchanged.
    assert by_id["PR-01"].category == "forced_action"
    assert by_id["PR-02"].category == "forced_action"
    assert by_id["PR-03"].category == "forced_action"


def test_deprecated_categories_kept_but_not_emitted():
    # Findings stored before batch #25 keep their category, so the
    # enum still carries the old values — but no current rule emits
    # them any more.
    assert PatternCategory.HIDDEN_COSTS.value == "hidden_costs"
    assert PatternCategory.PRESELECTION.value == "preselection"
    assert PatternCategory("hidden_costs") is PatternCategory.HIDDEN_COSTS
    assert PatternCategory("preselection") is PatternCategory.PRESELECTION
    assert {rule.category for rule in RULES} == {
        "scarcity",
        "sneaking",
        "urgency",
        "misdirection",
        "social_proof",
        "forced_action",
        "obstruction",
    }
    assert "hidden_costs" not in {rule.category for rule in RULES}
    assert "preselection" not in {rule.category for rule in RULES}


def test_imt_maxims_mapping():
    # Witte et al. 2025 (from the paper): scarcity violates quantity
    # + relevance; sneaking violates all four. The other five
    # categories are PROPOSED mappings (see DECISIONS.md) — this
    # test pins the proposal so a later change is deliberate.
    expected = {
        "SC-01": {"quantity", "relevance"},
        "SC-03": {"quantity", "relevance"},
        "UR-01": {"quantity", "relevance"},
        "UR-02": {"quantity", "relevance"},
        "SN-01": {"quality", "quantity", "relevance", "clarity"},
        "SN-02": {"quality", "quantity", "relevance", "clarity"},
        "HC-01": {"quality", "quantity", "relevance", "clarity"},
        "HC-02": {"quality", "quantity", "relevance", "clarity"},
        "MI-01": {"clarity", "quality"},
        "SP-01": {"quality", "relevance"},
        "PR-01": {"quantity", "clarity"},
        "PR-02": {"quantity", "clarity"},
        "PR-03": {"quantity", "clarity"},
        "FA-01": {"quantity", "clarity"},
        "OB-01": {"quantity", "clarity"},
    }
    from app.services.detection_engine import IMT_MAXIMS

    by_id = {rule.rule_id: rule for rule in RULES}
    assert set(by_id) == set(expected)
    for rule_id, maxims in expected.items():
        assert set(by_id[rule_id].maxims) == maxims, rule_id
        assert set(by_id[rule_id].maxims) <= IMT_MAXIMS


def test_new_rules_have_vietnamese_texts():
    for rule_id in ("UR-01", "UR-02", "MI-01", "SP-01", "FA-01", "OB-01"):
        texts = localise_rule_texts(rule_id, "vi")
        assert texts is not None and texts["title"] and texts["explanation"], rule_id
        assert localise_rule_texts(rule_id, "en")["title"] == get_rule(rule_id).title


def test_fixture_page_fires_old_rules_only():
    # The shared dark-pattern test page triggers the 10 pre-#25
    # rules (SC-02 now fires as UR-01) and none of the 5 new ones,
    # so the out-of-scope browser-scan / findings counts that rely
    # on this fixture stay at 10.
    fixture = Path(__file__).parent / "fixtures" / "dark_pattern_test_page.html"
    html = fixture.read_text(encoding="utf-8")
    found = {m.rule.rule_id for m in analyze_page(html, "https://shop.example.com/checkout")}
    assert found == {
        "SC-01",
        "UR-01",
        "SC-03",
        "SN-01",
        "SN-02",
        "HC-01",
        "HC-02",
        "PR-01",
        "PR-02",
        "PR-03",
    }


# --- Engine properties -----------------------------------------------------


def test_clean_page_has_no_findings():
    html = _page(
        "<h1>Blue Shoes</h1><p>Comfortable everyday shoes. Price $49.99, "
        "free shipping, 30-day returns.</p>"
    )
    assert analyze_page(html, "https://shop.example.com/product") == []


def test_empty_and_broken_html_yield_no_findings():
    assert analyze_page("", "https://shop.example.com/") == []
    assert analyze_page("<html><body><p>unclosed", "https://shop.example.com/") == []


def test_script_and_style_content_is_ignored():
    html = _page(
        "<script>var x = 'Only 2 left in stock';</script>"
        "<style>.a { content: 'Only 2 left'; }</style><p>Plain page.</p>"
    )
    assert analyze_page(html, "https://shop.example.com/product") == []


def test_one_finding_per_rule_per_page():
    # Two scarcity phrases on one page still produce one SC-01.
    matches = analyze_page(
        _page("<p>Only 2 left in stock.</p><p>Only 3 remaining!</p>"),
        "https://shop.example.com/product",
    )
    assert [m.rule.rule_id for m in matches].count("SC-01") == 1


def test_confidence_formula_is_documented_and_bounded():
    rule = get_rule("PR-01")
    assert rule is not None
    assert confidence_for(rule, checkout_context=True, in_boilerplate=False) == 95
    assert confidence_for(rule, checkout_context=False, in_boilerplate=True) == 70
    assert confidence_for(rule, checkout_context=False, in_boilerplate=False) == 85
    assert RULES_VERSION == "7.0"


def test_rule_catalogue_covers_seven_mathur_categories():
    categories = {rule.category for rule in RULES}
    assert categories == {
        "scarcity",
        "sneaking",
        "urgency",
        "misdirection",
        "social_proof",
        "forced_action",
        "obstruction",
    }
    assert len(RULES) == 15
    assert len({rule.rule_id for rule in RULES}) == 15
    for rule in RULES:
        assert rule.base_confidence in range(30, 96)
        assert rule.severity in {"low", "medium", "high"}
        assert rule.explanation and rule.title and rule.name
        # Every rule carries a non-empty IMT maxim set.
        assert rule.maxims
        assert set(rule.maxims) <= {"quality", "quantity", "relevance", "clarity"}
