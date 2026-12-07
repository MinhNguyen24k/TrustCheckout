"""TRS unit tests (Phase 9, Workflow 8).

``compute_trs`` is a pure function, so the exact component scores,
total and band are pinned here with hand-computed numbers — no
database, no HTTP. The fixture: 1 confirmed high (confidence 80),
1 confirmed medium (60), 1 unreviewed low (40) and 1 dismissed high
(90, excluded). Weights: confirmed 1.0, unreviewed 0.5.

* S = (100·1 + 60·1 + 25·0.5) / 2.5 = 172.5 / 2.5 = 69.0
* E = (80·1 + 60·1 + 40·0.5) / 2.5 = 160 / 2.5 = 64.0
* V = 0.7·100·(2/4) + 0.3·100·(2/7) = 35 + 8.5714 = 43.5714
* U = 100·mean(1 − 0.2, 1 − 0.7) = 100·mean(0.8, 0.3) = 55.0
* TRS = 0.30·69 + 0.25·43.5714 + 0.25·55 + 0.20·64
*     = 20.7 + 10.8929 + 13.75 + 12.8 = 58.1428 → High

TRS-1.1: V's category term divides by the 7 active Mathur
categories (``MAX_DISTINCT_CATEGORIES``), not the old 4 — see
``docs/phase9/DECISIONS.md``. S, U, E, the weights and the bands
are unchanged from TRS-1.0.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.models.findings import FindingStatus, PatternCategory, Severity
from app.services.risk_service import (
    MAX_DISTINCT_CATEGORIES,
    band_for,
    compute_imt_profile,
    compute_trs,
    count_distinct_categories,
    normalize_category_for_distinct,
)


def _findings(**overrides):
    base = {
        "counted": [
            {"severity": Severity.HIGH, "confidence": 80, "weight": 1.0},
            {"severity": Severity.MEDIUM, "confidence": 60, "weight": 1.0},
            {"severity": Severity.LOW, "confidence": 40, "weight": 0.5},
        ],
        "pages_scanned": 4,
        "pages_with_findings": 2,
        "distinct_categories": 2,
        "completed_detection_runs": 1,
    }
    base.update(overrides)
    return base


def _journey(**overrides):
    base = {"total_sessions": 10, "overall_conversion": 0.2}
    base.update(overrides)
    return base


def _process(**overrides):
    base = {"total_cases": 10, "overall_fitness": 0.7}
    base.update(overrides)
    return base


def test_exact_components_total_and_band():
    result = compute_trs(_findings(), _journey(), _process())
    assert result["formula_version"] == "TRS-1.1"
    assert result["components"] == {
        "severity": 69.0,
        "visibility": 43.5714,
        "user_control": 55.0,
        "evidence_confidence": 64.0,
    }
    assert result["weights_used"] == {
        "severity": 0.30,
        "visibility": 0.25,
        "user_control": 0.25,
        "evidence_confidence": 0.20,
    }
    assert result["score"] == 58.1428
    assert result["band"] == "high"
    assert result["status"] == "computed"


def test_dismissed_findings_are_excluded_not_down_weighted():
    # Only a dismissed high finding: nothing is counted, but the
    # completed run means the site was looked at — S = 0, V = 0,
    # E is missing (no evidence to be confident about).
    result = compute_trs(
        _findings(counted=[], pages_with_findings=0, distinct_categories=0),
        _journey(total_sessions=0, overall_conversion=None),
        _process(total_cases=0, overall_fitness=None),
    )
    assert result["components"]["severity"] == 0.0
    assert result["components"]["visibility"] == 0.0
    assert result["components"]["evidence_confidence"] is None
    assert result["components"]["user_control"] is None
    # Only S and V present: renormalised TRS = (0.30·0 + 0.25·0) / 0.55 = 0.
    assert result["score"] == 0.0
    assert result["band"] == "low"


def test_empty_inputs_give_null_score_not_zero():
    result = compute_trs(
        _findings(
            counted=[],
            pages_scanned=0,
            pages_with_findings=0,
            distinct_categories=0,
            completed_detection_runs=0,
        ),
        _journey(total_sessions=0, overall_conversion=None),
        _process(total_cases=0, overall_fitness=None),
    )
    assert result["components"] == {
        "severity": None,
        "visibility": None,
        "user_control": None,
        "evidence_confidence": None,
    }
    assert result["weights_used"] == {}
    assert result["score"] is None
    assert result["band"] is None
    assert result["status"] == "insufficient_data"


def test_missing_components_renormalise_weights():
    # Only the journey signal exists: TRS is that component alone,
    # not 0.25 · U with the other weights silently treated as 0.
    result = compute_trs(
        _findings(
            counted=[],
            pages_scanned=0,
            pages_with_findings=0,
            distinct_categories=0,
            completed_detection_runs=0,
        ),
        _journey(total_sessions=4, overall_conversion=0.25),
        _process(total_cases=0, overall_fitness=None),
    )
    assert result["components"]["user_control"] == 75.0
    assert result["weights_used"] == {"user_control": 0.25}
    assert result["score"] == 75.0
    assert result["band"] == "critical"


def test_user_control_uses_whichever_behavioural_signal_exists():
    journey_only = compute_trs(
        _findings(counted=[], completed_detection_runs=0, pages_scanned=0),
        _journey(total_sessions=5, overall_conversion=0.4),
        _process(total_cases=0, overall_fitness=None),
    )
    assert journey_only["components"]["user_control"] == 60.0
    process_only = compute_trs(
        _findings(counted=[], completed_detection_runs=0, pages_scanned=0),
        _journey(total_sessions=0, overall_conversion=None),
        _process(total_cases=5, overall_fitness=0.9),
    )
    assert process_only["components"]["user_control"] == 10.0


@pytest.mark.parametrize(
    "score,band",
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
def test_band_thresholds(score, band):
    assert band_for(score) == band


# ---------------------------------------------------------------------------
# IMT profile — Batch #25 (Mathur 7, Group 2)
#
# The profile is display-only: it never enters the TRS formula.
# Fixture: counted findings as _findings_summary builds them —
# (category, rule_id, review weight), confirmed 1.0 / unreviewed
# 0.5. Hand-computed from the maxims the detection engine carries
# on its rules (RULES_VERSION 7.0).
# ---------------------------------------------------------------------------


def _counted(*items):
    return [
        {"category": category, "rule_id": rule_id, "weight": weight}
        for category, rule_id, weight in items
    ]


def test_imt_sneaking_violates_all_four_maxims():
    profile = compute_imt_profile(_counted(("sneaking", "SN-02", 1.0)))
    assert profile["by_maxim"] == {
        "quality": 1.0,
        "quantity": 1.0,
        "relevance": 1.0,
        "clarity": 1.0,
    }
    assert profile["most_violated"] == ["quality", "quantity", "relevance", "clarity"]
    assert profile["dominant_category"] == "sneaking"
    assert profile["by_category"] == {"sneaking": 1.0}
    assert profile["unmapped_findings"] == 0
    assert profile["category_fallback_findings"] == 0
    assert profile["source"] == "detection_rule_maxims"


def test_imt_scarcity_only_quantity_and_relevance():
    # The paper's result: scarcity violates quantity + relevance
    # only — never quality or clarity.
    profile = compute_imt_profile(_counted(("scarcity", "SC-01", 1.0)))
    assert profile["by_maxim"] == {
        "quality": 0.0,
        "quantity": 1.0,
        "relevance": 1.0,
        "clarity": 0.0,
    }
    assert profile["most_violated"] == ["quantity", "relevance"]
    assert profile["dominant_category"] == "scarcity"


def test_imt_review_weights_and_dominant_category():
    # 1 confirmed sneaking (1.0) + 1 unreviewed scarcity (0.5):
    # quantity / relevance 1.5 each, quality / clarity 1.0 each.
    profile = compute_imt_profile(_counted(("sneaking", "SN-01", 1.0), ("scarcity", "SC-03", 0.5)))
    assert profile["by_maxim"] == {
        "quality": 1.0,
        "quantity": 1.5,
        "relevance": 1.5,
        "clarity": 1.0,
    }
    assert profile["most_violated"] == ["quantity", "relevance"]
    assert profile["dominant_category"] == "sneaking"
    assert profile["by_category"] == {"sneaking": 1.0, "scarcity": 0.5}


def test_imt_empty_counted_has_no_leader():
    profile = compute_imt_profile([])
    assert profile["by_maxim"] == {
        "quality": 0.0,
        "quantity": 0.0,
        "relevance": 0.0,
        "clarity": 0.0,
    }
    assert profile["most_violated"] == []
    assert profile["dominant_category"] is None
    assert profile["by_category"] == {}
    assert profile["unmapped_findings"] == 0


def test_imt_reads_maxims_from_the_engine_rules():
    """The profile reads DetectionRule.maxims live — it owns no
    copy of the rule table. HC-01 is a hidden-costs rule re-filed
    as sneaking (all four maxims); PR-01 is a preselection rule
    re-filed as forced_action (quantity + clarity); MI-01 is
    misdirection (quality + clarity)."""
    hidden_cost = compute_imt_profile(_counted(("sneaking", "HC-01", 1.0)))
    assert hidden_cost["most_violated"] == ["quality", "quantity", "relevance", "clarity"]
    forced = compute_imt_profile(_counted(("forced_action", "PR-01", 1.0)))
    assert forced["by_maxim"] == {
        "quality": 0.0,
        "quantity": 1.0,
        "relevance": 0.0,
        "clarity": 1.0,
    }
    assert forced["most_violated"] == ["quantity", "clarity"]
    misdirection = compute_imt_profile(_counted(("misdirection", "MI-01", 1.0)))
    assert misdirection["most_violated"] == ["quality", "clarity"]
    # The deprecated SC-02 alias still resolves (to UR-01).
    alias = compute_imt_profile(_counted(("urgency", "SC-02", 1.0)))
    assert alias["most_violated"] == ["quantity", "relevance"]
    assert alias["unmapped_findings"] == 0


def test_imt_unknown_rule_falls_back_to_category():
    # A rule the engine does not know still maps through its
    # category, and the profile says so in its source.
    profile = compute_imt_profile(_counted(("urgency", "UR-99", 1.0)))
    assert profile["by_maxim"] == {
        "quality": 0.0,
        "quantity": 1.0,
        "relevance": 1.0,
        "clarity": 0.0,
    }
    assert profile["most_violated"] == ["quantity", "relevance"]
    assert profile["dominant_category"] == "urgency"
    assert profile["unmapped_findings"] == 0
    assert profile["category_fallback_findings"] == 1
    assert profile["source"] == "detection_rule_maxims_with_category_fallback"


def test_imt_unmapped_category_counts_but_invents_nothing():
    # A category no mapping knows: the finding still counts toward
    # the dominant category (real data), but toward no maxim.
    profile = compute_imt_profile(_counted(("something_new", "XX-01", 1.0)))
    assert profile["by_maxim"] == {
        "quality": 0.0,
        "quantity": 0.0,
        "relevance": 0.0,
        "clarity": 0.0,
    }
    assert profile["most_violated"] == []
    assert profile["dominant_category"] == "something_new"
    assert profile["unmapped_findings"] == 1


def test_imt_accepts_pattern_category_enum():
    profile = compute_imt_profile(
        [{"category": PatternCategory.SNEAKING, "rule_id": "SN-01", "weight": 1.0}]
    )
    assert profile["most_violated"] == ["quality", "quantity", "relevance", "clarity"]
    assert profile["dominant_category"] == "sneaking"


# ---------------------------------------------------------------------------
# TRS-1.1 — V's category denominator is 7, deprecated categories fold
# into their Mathur 7 successor when distinct categories are counted.
# S, U, E, the weights and the bands are unchanged from TRS-1.0.
# ---------------------------------------------------------------------------


def _fake_finding(category, status=FindingStatus.CONFIRMED):
    return SimpleNamespace(category=category, status=status)


def test_visibility_seven_distinct_categories_give_full_category_points():
    # All 7 Mathur categories on every page: the category term is
    # exactly 30 (0.3 · 100 · 7/7), so V = 70 + 30 = 100.
    assert MAX_DISTINCT_CATEGORIES == 7
    result = compute_trs(
        _findings(pages_scanned=4, pages_with_findings=4, distinct_categories=7),
        _journey(),
        _process(),
    )
    assert result["components"]["visibility"] == 100.0
    # And with no page showing findings, the category term alone
    # is exactly 30 — no more, no less.
    result = compute_trs(
        _findings(pages_scanned=4, pages_with_findings=0, distinct_categories=7),
        _journey(),
        _process(),
    )
    assert result["components"]["visibility"] == 30.0


def test_visibility_never_exceeds_100():
    # A caller passing a raw (pre-normalisation) distinct count
    # above 7 would give 70 + 30·9/7 ≈ 108.57 without the clamp;
    # V is capped at 100.
    result = compute_trs(
        _findings(pages_scanned=4, pages_with_findings=4, distinct_categories=9),
        _journey(),
        _process(),
    )
    assert result["components"]["visibility"] == 100.0


def test_deprecated_categories_fold_into_mathur7_when_counted():
    # hidden_costs is sneaking and preselection is forced_action:
    # a deprecated finding plus its successor counts as ONE
    # distinct category, never two.
    assert normalize_category_for_distinct("hidden_costs") == "sneaking"
    assert normalize_category_for_distinct("preselection") == "forced_action"
    assert normalize_category_for_distinct(PatternCategory.HIDDEN_COSTS) == "sneaking"
    assert normalize_category_for_distinct(PatternCategory.PRESELECTION) == "forced_action"
    # Active categories and unknown values pass through unchanged.
    assert normalize_category_for_distinct("urgency") == "urgency"
    assert normalize_category_for_distinct("something_new") == "something_new"

    findings = [
        _fake_finding(PatternCategory.HIDDEN_COSTS),
        _fake_finding(PatternCategory.SNEAKING),
    ]
    assert count_distinct_categories(findings) == 1
    findings = [
        _fake_finding(PatternCategory.PRESELECTION, FindingStatus.UNREVIEWED),
        _fake_finding(PatternCategory.FORCED_ACTION),
        # Dismissed findings are not counted at all — not even
        # under their folded category.
        _fake_finding(PatternCategory.HIDDEN_COSTS, FindingStatus.DISMISSED),
    ]
    assert count_distinct_categories(findings) == 1
    # All 7 active categories plus both deprecated ones still
    # count as 7 — the distinct count can never exceed 7.
    findings = [
        _fake_finding(category)
        for category in (
            PatternCategory.SCARCITY,
            PatternCategory.SNEAKING,
            PatternCategory.URGENCY,
            PatternCategory.MISDIRECTION,
            PatternCategory.SOCIAL_PROOF,
            PatternCategory.FORCED_ACTION,
            PatternCategory.OBSTRUCTION,
            PatternCategory.HIDDEN_COSTS,
            PatternCategory.PRESELECTION,
        )
    ]
    assert count_distinct_categories(findings) == 7
