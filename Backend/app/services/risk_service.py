"""Risk Assessment — Phase 9, Workflow 8.

Computes the Transparency Risk Score (TRS) from the master prompt:

    TRS = 0.30·S + 0.25·V + 0.25·U + 0.20·E

where S = Severity, V = Visibility, U = User Control, E = Evidence
Confidence, every component normalised to 0–100. This is the
**proposed academic model** from the master prompt / Phase 0 — not
an established legal or industry standard — and the formula version
``TRS-1.1`` is pinned on every stored assessment, so a score can
always be reproduced from its recorded inputs. ``TRS-1.1`` (batch
TRS-1.1, 2026-12-07) differs from ``TRS-1.0`` in one place only:
V's category term divides by the 7 active Mathur categories
instead of the old 4, and deprecated stored categories fold into
their Mathur 7 successor when distinct categories are counted
(see ``docs/phase9/DECISIONS.md``). Stored ``TRS-1.0`` rows are
never recomputed — a score computed under one version is not
directly comparable to a score computed under the other.

How each component is derived from real computed data (see
``docs/phase9/DECISIONS.md`` for the rationale and the exact
thresholds):

* **S — Severity.** Counted findings are ``confirmed`` (weight 1.0)
  and ``unreviewed`` (weight 0.5); ``dismissed`` / ``false_positive``
  findings are excluded — a human has already decided they are not
  dark patterns. Severity values: high = 100, medium = 60, low = 25.
  S is the review-weighted mean. No counted findings but at least
  one completed detection run in scope means the website was looked
  at and nothing counted was found, so S = 0. No detection run at
  all means S is missing (``None``), not 0.
* **V — Visibility.** How widely the counted findings show up:
  ``0.7 · (pages with counted findings / pages scanned) +
  0.3 · (distinct categories / 7)``, scaled to 0–100, where
  ``distinct categories`` counts the Mathur 7 categories only:
  a counted finding stored under a deprecated category
  (``hidden_costs`` / ``preselection``) folds into its successor
  (``sneaking`` / ``forced_action``), so the count can never
  exceed 7. The result is clamped to 100 as a defensive bound
  (with the /7 denominator both ratios are ≤ 1, so the clamp
  should never bite). Pages scanned
  comes from the completed detection runs in scope. No completed
  run, or a run that scanned no pages, means V is missing.
* **U — User Control.** Loss of control / friction, from the two
  behavioural computations: journey drop-off
  (``1 − overall_conversion`` over sessions) and process-mining
  non-conformance (``1 − overall_fitness`` over cases). U is
  ``100 · mean`` of the sub-signals that exist. The slowest
  bottleneck transition is recorded as evidence alongside U, not
  converted into a number: waiting time has no agreed 0–100 scale
  in the brief, and inventing one would be a fabricated input.
* **E — Evidence Confidence.** The review-weighted mean of the
  counted findings' ``confidence`` (the documented Phase 6
  heuristic, 0–100). With no counted findings, E is missing —
  there is no evidence to be confident about.

**Missing components.** A component that has no input is ``None``
and its weight is *renormalised away*: the score is the weighted
mean over the components that are present. A score built from only
one component is still a score, but the response says which
components were present, so a reader can see how thin the evidence
was. When *no* component is present the score is ``None`` and the
band is ``None`` with status ``insufficient_data`` — never 0, which
would claim the website was measured safe.

**Bands** (documented thresholds): score < 25 Low, < 50 Medium,
< 75 High, otherwise Critical.

**IMT display (Batch #25).** The assessment also stores an IMT
profile of the counted findings — which maxim (quality, quantity,
relevance, clarity) is violated most, and which dark-pattern
category dominates — computed by ``compute_imt_profile`` from the
same review-weighted counted findings. It is display-only: it
never enters the TRS formula. The maxims come from the detection
engine's own ``DetectionRule.maxims`` (read live); a per-category
fallback covers only rules the engine does not know, and the
profile's ``source`` says when that fallback was used.

**Reproducibility.** ``compute_trs`` is a pure function of the
three input summaries; ``compute_risk_assessment`` collects those
summaries from the database (findings via Phase 6 rows, journey via
``journey_service.compute_journey``, process mining via
``process_mining_service.compute_process_mining`` — never by
duplicating their computations) and stores the result together with
the full input snapshot. Re-computing creates a new row; stored
rows are never updated.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.findings import (
    DetectionRun,
    DetectionRunStatus,
    Finding,
    FindingStatus,
    PatternCategory,
    Severity,
)
from app.models.risk import RiskAssessment, RiskBand
from app.services import (
    activity_log_service,
    audit_service,
    detection_engine,
    journey_service,
    process_mining_service,
    website_service,
)

FORMULA_VERSION = "TRS-1.1"
FORMULA = (
    "TRS = 0.30*S + 0.25*V + 0.25*U + 0.20*E "
    "(weights renormalised over present components; "
    "V's category term divides distinct Mathur 7 categories by 7)"
)

# TRS-1.1: the category denominator is the number of active
# Mathur (2019) categories — 7 since batch #25 — not the old
# taxonomy size of 4. With /4 a site showing all 7 categories
# scored a category term of 52.5 out of 30, so V could reach
# 122.5; with /7 the term tops out at exactly 30.
MAX_DISTINCT_CATEGORIES = 7

# Deprecated categories fold into their Mathur 7 successor when
# distinct categories are counted, so the count can never exceed
# 7: hidden_costs is a form of sneaking and preselection is a
# form of forced_action (docs/phase6/DECISIONS.md, batch #25).
# This normalisation applies ONLY to the distinct-category count
# used by V. ``by_category`` in the stored snapshot keeps the
# category as stored, and stored findings are never rewritten.
DEPRECATED_CATEGORY_MAP: dict[str, str] = {
    "hidden_costs": "sneaking",
    "preselection": "forced_action",
}


def normalize_category_for_distinct(category: PatternCategory | str) -> str:
    """Map one finding's category to the Mathur 7 category it
    counts as for V's distinct-category term. Active categories
    pass through unchanged; the two deprecated ones fold into
    their successor. Unknown values pass through unchanged —
    they are real stored data, not a guess."""
    value = category.value if isinstance(category, PatternCategory) else str(category)
    return DEPRECATED_CATEGORY_MAP.get(value, value)


def count_distinct_categories(findings: list[Finding]) -> int:
    """Distinct Mathur 7 categories among the counted findings
    (``confirmed`` / ``unreviewed`` only). A pre-batch-#25
    ``hidden_costs`` finding and a ``sneaking`` finding count as
    one category, never two — so the count is at most
    ``MAX_DISTINCT_CATEGORIES``. ``by_category`` in the snapshot
    is NOT normalised; only this count is."""
    return len(
        {
            normalize_category_for_distinct(finding.category)
            for finding in findings
            if finding.status in COUNTED_STATUSES
        }
    )


WEIGHTS: dict[str, float] = {
    "severity": 0.30,
    "visibility": 0.25,
    "user_control": 0.25,
    "evidence_confidence": 0.20,
}

SEVERITY_VALUE: dict[Severity, float] = {
    Severity.HIGH: 100.0,
    Severity.MEDIUM: 60.0,
    Severity.LOW: 25.0,
}

# A confirmed finding counts in full; an unreviewed finding is a
# signal, not a verdict, so it counts half. Dismissed / false
# positive findings count 0 (they are excluded, not down-weighted).
REVIEW_WEIGHT: dict[FindingStatus, float] = {
    FindingStatus.CONFIRMED: 1.0,
    FindingStatus.UNREVIEWED: 0.5,
    FindingStatus.DISMISSED: 0.0,
    FindingStatus.FALSE_POSITIVE: 0.0,
}

COUNTED_STATUSES = (FindingStatus.CONFIRMED, FindingStatus.UNREVIEWED)


# ---------------------------------------------------------------------------
# IMT display — Batch #25 (Mathur 7, Group 2)
#
# Display-only: the IMT profile never enters the TRS formula
# (TRS-1.1 keeps it display-only). It answers two questions from the counted
# findings alone — which Information Manipulation Theory maxim is
# violated most, and which dark-pattern category dominates — so a
# reader can see *how* the site misleads, not just *how much* risk
# the score claims.
#
# Source of the maxims: the detection engine itself. Every rule in
# ``detection_engine.RULES`` (version 7.0) carries a ``maxims``
# field — scarcity = quantity + relevance and sneaking = all four
# come from Witte et al. 2025 directly; the other five mappings
# are the detection group's proposed mappings (see
# docs/phase6/DECISIONS.md, batch #25). This service reads them
# live via ``detection_engine.get_rule`` — it owns no copy of the
# rule table, so a rule change in the engine is picked up here
# with no edit. ``get_rule`` also resolves the deprecated SC-02
# alias, so findings stored under 6.1 still map.
#
# ``CATEGORY_MAXIMS`` is only a fallback for a counted finding
# whose rule is unknown to the engine (or carries no maxims): it
# mirrors the engine's per-category table, including the two
# deprecated categories (hidden_costs is sneaking per the new
# taxonomy, so it carries all four; preselection is forced_action,
# so it carries quantity + clarity). A finding neither its rule
# nor its category covers contributes to no maxim rather than
# being guessed at, and is counted in ``unmapped_findings``.
# The profile's ``source`` says whether any finding needed that
# fallback, so a reader can tell a fully rule-sourced profile
# from a partly estimated one.
# ---------------------------------------------------------------------------

IMT_MAXIMS: tuple[str, ...] = ("quality", "quantity", "relevance", "clarity")

# Per-category fallback, mirroring the engine's per-category
# table (docs/phase6/DECISIONS.md, batch #25). Only scarcity and
# sneaking are paper-grounded; the other five are the detection
# group's proposed mappings.
CATEGORY_MAXIMS: dict[str, tuple[str, ...]] = {
    "scarcity": ("quantity", "relevance"),
    "sneaking": ("quality", "quantity", "relevance", "clarity"),
    "hidden_costs": ("quality", "quantity", "relevance", "clarity"),
    "preselection": ("quantity", "clarity"),
    "misdirection": ("quality", "clarity"),
    "social_proof": ("quality", "relevance"),
    "forced_action": ("quantity", "clarity"),
    "obstruction": ("quantity", "clarity"),
    "urgency": ("quantity", "relevance"),
}

IMT_PROFILE_SOURCE = "detection_rule_maxims"
IMT_PROFILE_SOURCE_WITH_FALLBACK = "detection_rule_maxims_with_category_fallback"


def _maxims_for_finding(
    rule_id: str | None, category_value: str | None
) -> tuple[tuple[str, ...] | None, bool]:
    """Maxims for one counted finding: the detection rule's own
    ``maxims`` first (authoritative), the per-category fallback
    only when the rule is unknown or carries none. Returns
    ``(maxims, used_category_fallback)``; ``(None, False)`` when
    neither source knows the finding."""
    if rule_id:
        rule = detection_engine.get_rule(rule_id)
        if rule is not None and rule.maxims:
            return tuple(rule.maxims), False
    if category_value is not None:
        fallback = CATEGORY_MAXIMS.get(category_value)
        if fallback is not None:
            return fallback, True
    return None, False


def compute_imt_profile(counted: list[dict]) -> dict:
    """IMT profile of the counted findings — pure function of the
    counted list (the rule table it reads is a module constant).

    ``counted`` items carry ``category`` (a ``PatternCategory`` or
    its string value), ``rule_id`` (str | None) and ``weight``
    (the Phase 9 review weight: confirmed 1.0, unreviewed 0.5).
    Each counted finding adds its review weight to every maxim its
    rule (or, failing that, its category) violates. ``by_maxim``
    and ``by_category`` are review-weighted sums, rounded to 4
    decimals; ``most_violated`` lists every maxim tied at the
    highest sum, in canonical maxim order; ``dominant_category``
    is the category with the highest review-weighted counted
    weight. No counted findings (or none mapped) means empty
    ``most_violated`` and a null ``dominant_category`` — never an
    invented leader.
    """
    by_maxim: dict[str, float] = {maxim: 0.0 for maxim in IMT_MAXIMS}
    by_category: dict[str, float] = {}
    unmapped = 0
    used_fallback = 0
    for item in counted:
        weight = item.get("weight", 0.0)
        category = item.get("category")
        category_value = (
            category.value
            if isinstance(category, PatternCategory)
            else (str(category) if category is not None else None)
        )
        if category_value is not None:
            by_category[category_value] = by_category.get(category_value, 0.0) + weight
        maxims, fell_back = _maxims_for_finding(item.get("rule_id"), category_value)
        if fell_back:
            used_fallback += 1
        if not maxims:
            unmapped += 1
            continue
        for maxim in maxims:
            by_maxim[maxim] += weight
    rounded_maxim = {maxim: round(value, 4) for maxim, value in by_maxim.items()}
    rounded_category = {
        name: round(value, 4)
        for name, value in sorted(by_category.items(), key=lambda pair: -pair[1])
    }
    top = max(rounded_maxim.values()) if rounded_maxim else 0.0
    most_violated = [maxim for maxim in IMT_MAXIMS if rounded_maxim[maxim] == top and top > 0]
    return {
        "by_maxim": rounded_maxim,
        "most_violated": most_violated,
        "dominant_category": next(iter(rounded_category), None) if rounded_category else None,
        "by_category": rounded_category,
        "unmapped_findings": unmapped,
        "category_fallback_findings": used_fallback,
        "source": (IMT_PROFILE_SOURCE_WITH_FALLBACK if used_fallback else IMT_PROFILE_SOURCE),
    }


def band_for(score: float | None) -> str | None:
    """Risk band for a TRS score. ``None`` (no score) has no band."""
    if score is None:
        return None
    if score < 25:
        return RiskBand.LOW.value
    if score < 50:
        return RiskBand.MEDIUM.value
    if score < 75:
        return RiskBand.HIGH.value
    return RiskBand.CRITICAL.value


def compute_trs(
    findings: dict,
    journey: dict,
    process_mining: dict,
) -> dict:
    """Pure TRS computation from the three input summaries.

    ``findings``: ``counted`` — list of ``{"severity": Severity,
    "confidence": int, "weight": float}`` — plus ``pages_scanned``,
    ``pages_with_findings``, ``distinct_categories`` (int) and
    ``completed_detection_runs`` (int).
    ``journey``: ``total_sessions`` (int) and ``overall_conversion``
    (float | None).
    ``process_mining``: ``total_cases`` (int) and
    ``overall_fitness`` (float | None).
    """
    counted = findings.get("counted", [])
    total_weight = sum(item["weight"] for item in counted)

    if counted:
        severity = (
            sum(SEVERITY_VALUE[item["severity"]] * item["weight"] for item in counted)
            / total_weight
        )
        evidence = sum(item["confidence"] * item["weight"] for item in counted) / total_weight
    elif findings.get("completed_detection_runs", 0) > 0:
        # Looked at, nothing counted found: severity risk is 0, but
        # there is no evidence to be confident about.
        severity = 0.0
        evidence = None
    else:
        severity = None
        evidence = None

    pages_scanned = findings.get("pages_scanned", 0)
    if findings.get("completed_detection_runs", 0) > 0 and pages_scanned > 0:
        # TRS-1.1: the category term divides by the 7 active
        # Mathur categories. The min(..., 100.0) is a defensive
        # clamp only — with the /7 denominator both ratios are
        # ≤ 1, so V is already ≤ 100; it guards against a caller
        # passing a raw (pre-normalisation) distinct count > 7.
        visibility = min(
            0.7 * 100.0 * findings.get("pages_with_findings", 0) / pages_scanned
            + 0.3 * 100.0 * findings.get("distinct_categories", 0) / MAX_DISTINCT_CATEGORIES,
            100.0,
        )
    else:
        visibility = None

    signals: list[float] = []
    if journey.get("total_sessions", 0) > 0 and journey.get("overall_conversion") is not None:
        signals.append(1.0 - journey["overall_conversion"])
    if (
        process_mining.get("total_cases", 0) > 0
        and process_mining.get("overall_fitness") is not None
    ):
        signals.append(1.0 - process_mining["overall_fitness"])
    user_control = 100.0 * (sum(signals) / len(signals)) if signals else None

    components: dict[str, float | None] = {
        "severity": round(severity, 4) if severity is not None else None,
        "visibility": round(visibility, 4) if visibility is not None else None,
        "user_control": round(user_control, 4) if user_control is not None else None,
        "evidence_confidence": round(evidence, 4) if evidence is not None else None,
    }
    present = {name: WEIGHTS[name] for name, value in components.items() if value is not None}
    if present:
        score = round(
            sum(components[name] * weight for name, weight in present.items())
            / sum(present.values()),
            4,
        )
        status = "computed"
    else:
        score = None
        status = "insufficient_data"
    return {
        "formula_version": FORMULA_VERSION,
        "formula": FORMULA,
        "components": components,
        "weights_used": present,
        "score": score,
        "band": band_for(score),
        "status": status,
    }


async def _findings_summary(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    audit_job_id: uuid.UUID | None,
) -> tuple[dict, dict]:
    """Findings in scope, and the raw counts behind them (stored as
    the assessment's evidence snapshot)."""
    if audit_job_id is not None:
        await audit_service.get_audit(db, organization_id, audit_job_id, website_id)

    runs_stmt = select(DetectionRun).where(
        DetectionRun.organization_id == organization_id,
        DetectionRun.website_id == website_id,
        DetectionRun.status == DetectionRunStatus.COMPLETED,
    )
    if audit_job_id is not None:
        runs_stmt = runs_stmt.where(DetectionRun.audit_job_id == audit_job_id)
    runs = list((await db.execute(runs_stmt)).scalars().all())
    run_ids = [run.id for run in runs]

    # Findings carry no website_id of their own — the website scope
    # lives on their DetectionRun, so join through it.
    findings_stmt = (
        select(Finding)
        .join(DetectionRun, DetectionRun.id == Finding.detection_run_id)
        .where(
            Finding.organization_id == organization_id,
            DetectionRun.website_id == website_id,
        )
    )
    if audit_job_id is not None:
        findings_stmt = findings_stmt.where(Finding.audit_job_id == audit_job_id)
    findings = list((await db.execute(findings_stmt)).scalars().all())

    counted = [
        {
            "severity": finding.severity,
            "confidence": finding.confidence,
            "weight": REVIEW_WEIGHT[finding.status],
            # Extra keys for the Batch #25 IMT profile; compute_trs
            # ignores them — the TRS inputs are unchanged.
            "category": finding.category.value,
            "rule_id": finding.rule_id,
        }
        for finding in findings
        if finding.status in COUNTED_STATUSES
    ]
    by_status: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for finding in findings:
        by_status[finding.status.value] = by_status.get(finding.status.value, 0) + 1
        by_severity[finding.severity.value] = by_severity.get(finding.severity.value, 0) + 1
        by_category[finding.category.value] = by_category.get(finding.category.value, 0) + 1

    summary = {
        "counted": counted,
        "pages_scanned": sum(run.pages_scanned for run in runs),
        "pages_with_findings": len(
            {f.audit_page_id for f in findings if f.status in COUNTED_STATUSES}
        ),
        "distinct_categories": count_distinct_categories(findings),
        "completed_detection_runs": len(runs),
    }
    raw = {
        "total_findings": len(findings),
        "counted_findings": len(counted),
        "confirmed": by_status.get(FindingStatus.CONFIRMED.value, 0),
        "unreviewed": by_status.get(FindingStatus.UNREVIEWED.value, 0),
        "dismissed": by_status.get(FindingStatus.DISMISSED.value, 0),
        "false_positive": by_status.get(FindingStatus.FALSE_POSITIVE.value, 0),
        "by_severity": by_severity,
        "by_category": by_category,
        "pages_scanned": summary["pages_scanned"],
        "pages_with_findings": summary["pages_with_findings"],
        "distinct_categories": summary["distinct_categories"],
        "completed_detection_runs": len(runs),
        "detection_run_ids": [str(run_id) for run_id in run_ids],
        "audit_job_id": str(audit_job_id) if audit_job_id is not None else None,
    }
    return summary, raw


async def compute_risk_assessment(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    computed_by_id: uuid.UUID | None,
    dataset_id: uuid.UUID | None = None,
    audit_job_id: uuid.UUID | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    session_timeout_minutes: int = 30,
) -> RiskAssessment:
    """Collect the real inputs for one website and store a new TRS
    assessment. Journey uses the Phase 7 default timeout (30 min);
    process mining uses its Phase 8 default (one trace per case, no
    split) — both are recorded in ``scope``."""
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must not be after end")
    await website_service.get_website(db, organization_id, website_id)

    findings_summary, findings_raw = await _findings_summary(
        db, organization_id, website_id, audit_job_id
    )

    journey_body = await journey_service.compute_journey(
        db, organization_id, website_id, dataset_id, start, end, session_timeout_minutes
    )
    funnel_steps = journey_body["funnel"]
    overall_conversion = funnel_steps[-1]["overall_conversion"] if funnel_steps else None
    journey_summary = {
        "total_sessions": journey_body["totals"]["total_sessions"],
        "overall_conversion": overall_conversion,
    }
    journey_raw = {
        "total_events": journey_body["totals"]["total_events"],
        "total_cases": journey_body["totals"]["total_cases"],
        "total_sessions": journey_body["totals"]["total_sessions"],
        "completed_sessions": journey_body["totals"]["completed_sessions"],
        "overall_conversion": overall_conversion,
        "top_abandonment_step": journey_body["abandonment"]["top_abandonment_step"],
    }

    mining_body = await process_mining_service.compute_process_mining(
        db, organization_id, website_id, dataset_id, start, end, None
    )
    conformance = mining_body["conformance"]
    process_summary = {
        "total_cases": conformance["total_cases"],
        "overall_fitness": conformance["overall_fitness"],
    }
    process_raw = {
        "total_cases": conformance["total_cases"],
        "total_traces": mining_body["totals"]["total_traces"],
        "overall_fitness": conformance["overall_fitness"],
        "conforming_cases": conformance["conforming_cases"],
        "non_conforming_cases": conformance["non_conforming_cases"],
        "slowest_transition": mining_body["bottlenecks"]["slowest_transition"],
    }

    result = compute_trs(findings_summary, journey_summary, process_summary)

    # Batch 26.78: Premium supplementary evaluation. The TRS-1.1
    # score above is identical for every organization; Premium
    # organizations additionally get a process-deviation summary
    # from the Thực trạng hiện tại comparison, stored beside the
    # score and explicitly NOT folded into it, so scores stay
    # comparable across plans and history stays reproducible.
    premium_supplementary = None
    from app.services import process_premium_service

    if await process_premium_service.premium_enabled(db, organization_id):
        comparison = await process_premium_service.process_comparison(
            db, organization_id, website_id
        )
        summary = comparison.get("summary") or {}
        issues = comparison.get("issues") or []
        top_issue = issues[0] if issues else None
        premium_supplementary = {
            "status": (
                "ready"
                if comparison.get("has_standard_process")
                and comparison.get("has_event_data")
                else "missing_inputs"
            ),
            "included_in_trs": False,
            "case_count": comparison.get("case_count"),
            "event_count": comparison.get("event_count"),
            "issue_count": summary.get("issue_count"),
            "sla_breach_step_count": summary.get("sla_breach_step_count"),
            "skipped_standard_rate": summary.get("skipped_standard_rate"),
            "skipped_standard_cases": summary.get("skipped_standard_cases"),
            "unexpected_step_count": summary.get("unexpected_step_count"),
            "backward_transition_count": summary.get("backward_transition_count"),
            "repeat_transition_count": summary.get("repeat_transition_count"),
            "average_order_value": comparison.get("average_order_value"),
            "top_issue": (
                {
                    "id": top_issue.get("id"),
                    "type": top_issue.get("type"),
                    "activity": top_issue.get("activity"),
                    "from_activity": top_issue.get("from_activity"),
                    "to_activity": top_issue.get("to_activity"),
                    "severity": top_issue.get("severity"),
                    "priority_score": top_issue.get("priority_score"),
                    "evidence": top_issue.get("evidence"),
                    "predicted_impact": top_issue.get("predicted_impact"),
                    "preliminary_finding_count": top_issue.get(
                        "preliminary_finding_count"
                    ),
                    "confirmed_finding_count": top_issue.get(
                        "confirmed_finding_count"
                    ),
                }
                if top_issue
                else None
            ),
        }
    # Batch #25: the IMT profile is display-only — it is stored in
    # the findings input snapshot, never fed into the TRS above.
    findings_raw["imt"] = compute_imt_profile(findings_summary["counted"])
    computed_at = datetime.now(UTC)
    assessment = RiskAssessment(
        organization_id=organization_id,
        website_id=website_id,
        dataset_id=dataset_id,
        audit_job_id=audit_job_id,
        formula_version=FORMULA_VERSION,
        score=result["score"],
        band=result["band"],
        components={**result["components"], "weights_used": result["weights_used"]},
        inputs={
            "findings": findings_raw,
            "journey": journey_raw,
            "process_mining": process_raw,
            "premium_supplementary": premium_supplementary,
            "formula": FORMULA,
        },
        scope={
            "dataset_id": str(dataset_id) if dataset_id is not None else None,
            "audit_job_id": str(audit_job_id) if audit_job_id is not None else None,
            "start": start.isoformat() if start is not None else None,
            "end": end.isoformat() if end is not None else None,
            "session_timeout_minutes": session_timeout_minutes,
            "process_mining_timeout_minutes": None,
            "status": result["status"],
        },
        computed_by_id=computed_by_id,
        computed_at=computed_at,
    )
    db.add(assessment)
    await db.flush()
    await db.refresh(assessment)
    # Phase 11: computing a risk assessment is a key action in the
    # activity log. The router commits, so this only adds the row.
    activity_log_service.record(
        db,
        organization_id,
        computed_by_id,
        activity_log_service.ACTION_RISK_COMPUTED,
        "risk_assessment",
        assessment.id,
        {"website_id": str(website_id), "score": result["score"], "band": result["band"]},
    )
    await db.flush()
    return assessment


def assessment_response(
    assessment: RiskAssessment,
    computed_by_name: str | None = None,
    computed_by_email: str | None = None,
) -> dict:
    inputs = assessment.inputs if isinstance(assessment.inputs, dict) else {}
    findings_inputs = inputs.get("findings") if isinstance(inputs.get("findings"), dict) else {}
    return {
        "id": str(assessment.id),
        "organization_id": str(assessment.organization_id),
        "website_id": str(assessment.website_id),
        "dataset_id": str(assessment.dataset_id) if assessment.dataset_id else None,
        "audit_job_id": str(assessment.audit_job_id) if assessment.audit_job_id else None,
        "formula_version": assessment.formula_version,
        "formula": FORMULA,
        "score": assessment.score,
        "band": assessment.band,
        "status": assessment.scope.get("status") if isinstance(assessment.scope, dict) else None,
        "components": assessment.components,
        "inputs": assessment.inputs,
        # Batch #25: the IMT profile, surfaced top-level for the
        # risk card. Rows computed before Batch #25 have no
        # ``inputs.findings.imt`` and report ``None`` here.
        "imt": findings_inputs.get("imt"),
        "premium_supplementary": inputs.get("premium_supplementary"),
        "scope": assessment.scope,
        "computed_by_id": (str(assessment.computed_by_id) if assessment.computed_by_id else None),
        "computed_by_name": computed_by_name,
        "computed_by_email": computed_by_email,
        "computed_at": assessment.computed_at.isoformat() if assessment.computed_at else None,
        "created_at": assessment.created_at.isoformat() if assessment.created_at else None,
    }


async def list_assessments(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    page: int,
    page_size: int,
) -> tuple[list[RiskAssessment], int]:
    total_row = await db.execute(
        select(func.count())
        .select_from(RiskAssessment)
        .where(
            RiskAssessment.organization_id == organization_id,
            RiskAssessment.website_id == website_id,
        )
    )
    rows = await db.execute(
        select(RiskAssessment)
        .where(
            RiskAssessment.organization_id == organization_id,
            RiskAssessment.website_id == website_id,
        )
        .order_by(RiskAssessment.computed_at.desc(), RiskAssessment.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows.scalars().all()), int(total_row.scalar_one())


async def get_assessment(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID,
    assessment_id: uuid.UUID,
) -> RiskAssessment:
    assessment = await db.get(RiskAssessment, assessment_id)
    if (
        assessment is None
        or assessment.organization_id != organization_id
        or assessment.website_id != website_id
    ):
        raise HTTPException(status_code=404, detail="Risk assessment not found")
    return assessment


async def count_assessments_for_org(db: AsyncSession, organization_id: uuid.UUID) -> int:
    row = await db.execute(
        select(func.count())
        .select_from(RiskAssessment)
        .where(RiskAssessment.organization_id == organization_id)
    )
    return int(row.scalar_one())
