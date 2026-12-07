"""Report generation — Phase 11, Workflow 10.

A report is generated synchronously from the platform's own stored
and computed data — latest risk assessment (Phase 9), dark-pattern
findings (Phase 6), journey funnel (Phase 7), process mining
(Phase 8) and recommendations (Phase 10) — and stored as a snapshot
(see ``app.models.reports.Report``). Nothing is invented: a section
with no data says so (``null`` / empty lists), never a fabricated
number.

Report types (master prompt, Workflow 10): audit, dark-pattern
findings, customer journey, process mining, risk assessment,
management summary, improvement progress. The five single-source
types require a website; management summary and improvement
progress may be org-wide (``website_id`` null) or for one website.

Exports: JSON (the stored snapshot), CSV (real tabular rows, one
table per report type — see ``build_csv``) and PDF (real reportlab
output from the same snapshot — see ``app.services.pdf_export``).
HTML export is not built: it would need a second renderer for the
same content.
"""

from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditEvidence, AuditJob
from app.models.findings import DetectionRun, Finding
from app.models.recommendations import Recommendation, RecommendationStatus
from app.models.reports import (
    REPORT_TYPE_LABELS,
    WEBSITE_REQUIRED_TYPES,
    Report,
    ReportType,
)
from app.models.website import Website
from app.services import (
    activity_log_service,
    audit_service,
    data_service,
    detection_service,
    journey_service,
    process_mining_service,
    recommendation_service,
    risk_service,
    website_service,
)

LIMITATIONS: dict[ReportType, list[str]] = {
    ReportType.AUDIT: [
        "An audit only covers the pages the crawl reached within its "
        "max_pages / max_depth limits; pages behind a login were not collected.",
        "A failed or partially completed audit is reported as such — "
        "its counts are partial, not complete.",
    ],
    ReportType.DARK_PATTERN_FINDINGS: [
        "Findings are rule-based signals over stored HTML snapshots "
        "(rules version 6.1); confidence is a documented heuristic, "
        "not a probability and not a legal judgement.",
        "Unreviewed findings are signals, not verdicts — only a human "
        "review decides whether a finding is a dark pattern.",
    ],
    ReportType.CUSTOMER_JOURNEY: [
        "The funnel counts a session for a step only if it reached "
        "every previous step earlier in the same session.",
        "Rates are null when their denominator is 0.",
    ],
    ReportType.PROCESS_MINING: [
        "Conformance is token-based replay against the canonical "
        "checkout funnel; a deviation is a difference from that "
        "model, not automatically an error.",
    ],
    ReportType.RISK_ASSESSMENT: [
        "TRS-1.1 is a proposed academic model, not an established legal or industry standard. "
        "Scores stored under TRS-1.0 were not recalculated and are not directly comparable "
        "to TRS-1.1 scores.",
        "A null score means there was no usable input, not that the website was measured safe.",
    ],
    ReportType.MANAGEMENT_SUMMARY: [
        "This summary aggregates the sections below; each section's "
        "own methodology and limitations apply.",
    ],
    ReportType.IMPROVEMENT_PROGRESS: [
        "Progress is measured from stored recommendation statuses and "
        "risk assessments over time. No outcome is claimed for a "
        "recommendation that is still in progress.",
        "A risk score can move for reasons other than the tracked "
        "recommendations (new findings, new events).",
    ],
}

METHODOLOGY: dict[ReportType, str] = {
    ReportType.AUDIT: (
        "Playwright crawl (Phase 5): homepage + same-domain links, "
        "HTML snapshots stored as evidence."
    ),
    ReportType.DARK_PATTERN_FINDINGS: (
        "Rule-based detection engine v6.1 (Phase 6) over stored HTML snapshots."
    ),
    ReportType.CUSTOMER_JOURNEY: (
        "Ordered checkout funnel over validated imported events (Phase 7); "
        "sessions split per case_id on gaps over the session timeout."
    ),
    ReportType.PROCESS_MINING: (
        "PM4Py DFG / variants / token-based replay conformance over "
        "validated imported events (Phase 8)."
    ),
    ReportType.RISK_ASSESSMENT: (
        "Transparency Risk Score TRS-1.1 (Phase 9): "
        "TRS = 0.30*S + 0.25*V + 0.25*U + 0.20*E, "
        "weights renormalised over present components. "
        "V uses distinct categories / 7 (Mathur 7 types). "
        "Scores stored under TRS-1.0 were not recalculated and "
        "are not directly comparable to TRS-1.1 scores."
    ),
    ReportType.MANAGEMENT_SUMMARY: (
        "Aggregation of the audit, findings, journey, process-mining, "
        "risk and recommendation sections below."
    ),
    ReportType.IMPROVEMENT_PROGRESS: (
        "Recommendation lifecycle statuses (Phase 10, BPS-1.0) and the "
        "stored risk-assessment history (Phase 9)."
    ),
}


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


async def _validate_scope(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID | None,
    dataset_id: uuid.UUID | None,
    audit_job_id: uuid.UUID | None,
) -> Website | None:
    """Website / dataset / audit scope must belong to the org (and
    to the website, when one is given) — otherwise 404, so the
    caller never learns another org's data exists."""
    website = None
    if website_id is not None:
        website = await website_service.get_website(db, organization_id, website_id)
    if dataset_id is not None:
        dataset = await data_service.get_dataset(db, organization_id, dataset_id)
        if website is not None and dataset.website_id != website_id:
            raise HTTPException(status_code=404, detail="Dataset not found for this website")
    if audit_job_id is not None:
        await audit_service.get_audit(db, organization_id, audit_job_id, website_id)
    return website


async def _findings_section(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID | None,
    audit_job_id: uuid.UUID | None,
    detection_run_id: uuid.UUID | None = None,
) -> dict:
    """Findings for the scope. A ``detection_run_id`` (batch #23)
    narrows it to one browser scan's findings — the per-scan
    report. Without it, an ``audit_job_id`` narrows to one audit;
    otherwise the whole website (which already included browser
    findings, since the filter joins through the run's website —
    but their ``audit_job_id`` used to render as the string
    "None", fixed below)."""
    stmt = (
        select(Finding)
        .join(DetectionRun, DetectionRun.id == Finding.detection_run_id)
        .where(Finding.organization_id == organization_id)
    )
    if detection_run_id is not None:
        stmt = stmt.where(Finding.detection_run_id == detection_run_id)
    elif audit_job_id is not None:
        stmt = stmt.where(Finding.audit_job_id == audit_job_id)
    elif website_id is not None:
        stmt = stmt.where(DetectionRun.website_id == website_id)
    findings = list((await db.execute(stmt.order_by(Finding.created_at.asc()))).scalars().all())
    by_category: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    rows = []
    for finding in findings:
        by_category[finding.category.value] = by_category.get(finding.category.value, 0) + 1
        by_severity[finding.severity.value] = by_severity.get(finding.severity.value, 0) + 1
        by_status[finding.status.value] = by_status.get(finding.status.value, 0) + 1
        rows.append(
            {
                "id": str(finding.id),
                "rule_id": finding.rule_id,
                "rule_name": finding.rule_name,
                "category": finding.category.value,
                "severity": finding.severity.value,
                "status": finding.status.value,
                "confidence": finding.confidence,
                "page_url": finding.page_url,
                "matched_text": finding.matched_text,
                "title": finding.title,
                # NULL for a browser-scan finding (batch #13) — a
                # real null, never the string "None" that str(None)
                # used to produce here.
                "audit_job_id": str(finding.audit_job_id) if finding.audit_job_id else None,
                "detection_run_id": str(finding.detection_run_id),
            }
        )
    return {
        "total": len(findings),
        "by_category": by_category,
        # Localised labels for the categories actually present
        # (batch #25: Mathur 7 + the 2 deprecated legacy ones) —
        # the snapshot keeps the raw codes in ``by_category`` and
        # in every row, labels are display-only.
        "by_category_labels": {
            code: _CATEGORY_LABEL.get(code, {"vi": code, "en": code}) for code in by_category
        },
        "by_severity": by_severity,
        "by_status": by_status,
        "findings": rows,
    }


async def _audit_section(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID | None,
    audit_job_id: uuid.UUID | None,
) -> dict:
    stmt = select(AuditJob).where(AuditJob.organization_id == organization_id)
    if audit_job_id is not None:
        stmt = stmt.where(AuditJob.id == audit_job_id)
    elif website_id is not None:
        stmt = stmt.where(AuditJob.website_id == website_id)
    jobs = list((await db.execute(stmt.order_by(AuditJob.created_at.desc()))).scalars().all())
    job_ids = [job.id for job in jobs]
    by_status: dict[str, int] = {}
    rows = []
    for job in jobs:
        by_status[job.status.value] = by_status.get(job.status.value, 0) + 1
        rows.append(
            {
                "id": str(job.id),
                "website_id": str(job.website_id),
                "status": job.status.value,
                "start_url": job.start_url,
                "pages_collected": job.pages_collected,
                "pages_failed": job.pages_failed,
                "progress": job.progress,
                "execution_mode": job.execution_mode,
                "failure_reason": job.failure_reason,
                "started_at": _iso(job.started_at),
                "finished_at": _iso(job.finished_at),
                "created_at": _iso(job.created_at),
            }
        )
    pages_collected = sum(job.pages_collected for job in jobs)
    pages_failed = sum(job.pages_failed for job in jobs)
    evidence_count = 0
    if job_ids:
        evidence_row = await db.execute(
            select(func.count())
            .select_from(AuditEvidence)
            .where(AuditEvidence.audit_job_id.in_(job_ids))
        )
        evidence_count = int(evidence_row.scalar_one())
    return {
        "total_jobs": len(jobs),
        "by_status": by_status,
        "pages_collected": pages_collected,
        "pages_failed": pages_failed,
        "evidence_files": evidence_count,
        "latest_job_id": str(jobs[0].id) if jobs else None,
        "jobs": rows,
    }


async def _risk_section(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID | None,
) -> dict:
    if website_id is None:
        return {"latest": None, "assessments": [], "count": 0}
    assessments, _ = await risk_service.list_assessments(db, organization_id, website_id, 1, 1000)
    items = [risk_service.assessment_response(a) for a in assessments]
    latest = items[0] if items else None
    return {"latest": latest, "assessments": items, "count": len(items)}


async def _recommendations_section(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID | None,
) -> dict:
    base = select(Recommendation).where(Recommendation.organization_id == organization_id)
    if website_id is not None:
        base = base.where(Recommendation.website_id == website_id)
    rows = list((await db.execute(base.order_by(Recommendation.created_at.desc()))).scalars().all())
    by_status: dict[str, int] = {}
    by_priority: dict[str, int] = {}
    items = []
    for rec in rows:
        by_status[rec.status.value] = by_status.get(rec.status.value, 0) + 1
        key = rec.priority or "unscored"
        by_priority[key] = by_priority.get(key, 0) + 1
        items.append(recommendation_service.recommendation_response(rec))
    open_count = sum(
        1
        for rec in rows
        if rec.status
        not in (
            RecommendationStatus.COMPLETED,
            RecommendationStatus.REJECTED,
            RecommendationStatus.CANCELLED,
        )
    )
    return {
        "total": len(rows),
        "open": open_count,
        "by_status": by_status,
        "by_priority": by_priority,
        "items": items,
    }


async def _executive_summary_section(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website_id: uuid.UUID | None,
    sections: dict,
) -> dict:
    """Top-3 open recommendations by BPS + the narrative built from
    the snapshot sections. The recommendations section itself is
    untouched — this reads the same rows again (at most 3)."""
    stmt = (
        select(Recommendation)
        .where(Recommendation.organization_id == organization_id)
        .where(
            ~Recommendation.status.in_(
                (
                    RecommendationStatus.COMPLETED,
                    RecommendationStatus.REJECTED,
                    RecommendationStatus.CANCELLED,
                )
            )
        )
        .where(Recommendation.bps_score.is_not(None))
        .order_by(Recommendation.bps_score.desc())
        .limit(3)
    )
    if website_id is not None:
        stmt = stmt.where(Recommendation.website_id == website_id)
    rows = list((await db.execute(stmt)).scalars().all())
    top_actions = []
    for rec in rows:
        vi = recommendation_service.localise_recommendation_texts(rec, "vi")
        en = recommendation_service.localise_recommendation_texts(rec, "en")
        top_actions.append(
            {
                "title_vi": vi["title"],
                "title_en": en["title"],
                "action_vi": vi["suggested_action"],
                "action_en": en["suggested_action"],
                "bps_score": rec.bps_score,
            }
        )
    return build_executive_summary(
        risk_latest=(sections.get("risk") or {}).get("latest"),
        findings=sections.get("findings") or {},
        journey=sections.get("journey"),
        mining=sections.get("process_mining"),
        website_scoped=website_id is not None,
        top_actions=top_actions,
    )


# -- Executive summary (Batch #18) ---------------------------------------
# Plain-language "Tóm tắt điều hành" for the Management Summary: a short
# narrative built ONLY from data already in the snapshot (latest TRS,
# findings counts, journey funnel, process-mining conformance, top open
# recommendations by BPS). Deterministic, no LLM — the same style as
# the plain-language explanations on the Risk / Recommendations pages
# (batches #9–#11). Both languages are pre-rendered into the snapshot
# (``text_vi`` / ``text_en``) with the structured ``facts`` they were
# built from, so the text is auditable and the PDF can reuse it.
# A signal that is absent produces no sentence about it — never a
# fabricated number.

_BAND_LABEL: dict[str, dict[str, str]] = {
    "low": {"vi": "thấp", "en": "low"},
    "medium": {"vi": "trung bình", "en": "medium"},
    "high": {"vi": "cao", "en": "high"},
    "critical": {"vi": "rất cao", "en": "very high"},
}

_COMPONENT_LABEL: dict[str, dict[str, str]] = {
    "severity": {"vi": "mức nghiêm trọng", "en": "severity"},
    "visibility": {"vi": "mức hiển thị", "en": "visibility"},
    "user_control": {"vi": "quyền kiểm soát của người dùng", "en": "user control"},
    "evidence_confidence": {"vi": "độ tin cậy bằng chứng", "en": "evidence confidence"},
}

_CATEGORY_LABEL: dict[str, dict[str, str]] = {
    # Mathur (2019) 7 types — batch #25, nhóm 3. The detection
    # group owns the enum / engine; these labels only render
    # whatever category string a finding carries, so a new
    # category reads correctly here the moment it exists.
    "sneaking": {"vi": "Lén lút", "en": "Sneaking"},
    "urgency": {"vi": "Gấp gáp", "en": "Urgency"},
    "misdirection": {"vi": "Đánh lạc hướng", "en": "Misdirection"},
    "social_proof": {"vi": "Bằng chứng xã hội", "en": "Social proof"},
    "scarcity": {"vi": "Khan hiếm", "en": "Scarcity"},
    "forced_action": {"vi": "Ép buộc hành động", "en": "Forced action"},
    "obstruction": {"vi": "Cản trở", "en": "Obstruction"},
    # Deprecated categories (batch #25): no new finding uses
    # them, but old findings keep their category, so the labels
    # stay — otherwise an old finding would render as a raw code.
    "hidden_costs": {"vi": "Chi phí ẩn", "en": "Hidden costs"},
    "preselection": {"vi": "Chọn trước", "en": "Preselection"},
}

# Public alias: the chatbot renders the same labels
# (``chat_service._answer_findings``) so the two surfaces never drift.
CATEGORY_LABELS: dict[str, dict[str, str]] = _CATEGORY_LABEL

_IMT_PRINCIPLE_LABEL: dict[str, dict[str, str]] = {
    "quality": {"vi": "chất lượng thông tin", "en": "quality of information"},
    "quantity": {"vi": "lượng thông tin", "en": "quantity of information"},
    "relevance": {"vi": "tính liên quan", "en": "relevance"},
    "clarity": {"vi": "tính rõ ràng", "en": "clarity"},
}

# IMT mapping, PUBLISHED results only (Witte et al. 2025, European
# Journal of Marketing 59(13), applying Information Manipulation
# Theory to Mathur's taxonomy): scarcity violates quantity +
# relevance; sneaking violates all four principles. Mappings for
# the other five Mathur types are NOT published results — the
# batch #25 proposal for them lives in docs/phase11/DECISIONS.md
# and is deliberately NOT in this table, so the executive summary
# can never state an unpublished mapping as fact.
IMT_VIOLATIONS_PUBLISHED: dict[str, tuple[str, ...]] = {
    "scarcity": ("quantity", "relevance"),
    "sneaking": ("quality", "quantity", "relevance", "clarity"),
}

_COMPONENT_KEYS = ("severity", "visibility", "user_control", "evidence_confidence")


def _fmt_pct(frac: float | None) -> str | None:
    if frac is None:
        return None
    return f"{frac * 100:.1f}".rstrip("0").rstrip(".") + "%"


def _fmt_duration(seconds: float | None, lang: str) -> str | None:
    """Plain-language duration: 1200s -> "20 phút" / "20 minutes"."""
    if seconds is None:
        return None
    seconds = float(seconds)
    if seconds < 60:
        n = int(round(seconds))
        return f"{n} giây" if lang == "vi" else f"{n} seconds"
    minutes = seconds / 60
    if minutes < 60:
        m = f"{minutes:.1f}".rstrip("0").rstrip(".")
        return f"{m} phút" if lang == "vi" else f"{m} minutes"
    hours = minutes / 60
    h = f"{hours:.1f}".rstrip("0").rstrip(".")
    return f"{h} giờ" if lang == "vi" else f"{h} hours"


def _activity_label(name: str | None, lang: str) -> str | None:
    if name is None:
        return None
    if lang == "vi":
        return recommendation_service.ACTIVITY_LABEL_VI.get(name, name)
    return name


def build_executive_summary(
    *,
    risk_latest: dict | None,
    findings: dict,
    journey: dict | None,
    mining: dict | None,
    website_scoped: bool,
    top_actions: list[dict],
) -> dict:
    """Build the executive summary from already-collected snapshot
    sections. Pure function of its inputs (no DB) so the text can be
    unit-tested and re-derived from a stored snapshot."""
    # Findings: only COUNTED findings (confirmed + unreviewed) are a
    # problem — the same set TRS scores. Dismissed / false-positive
    # findings are reported separately so the sentence stays honest
    # when every finding was dismissed after review.
    counted = [
        row
        for row in (findings.get("findings") or [])
        if row.get("status") in ("confirmed", "unreviewed")
    ]
    dismissed = [
        row
        for row in (findings.get("findings") or [])
        if row.get("status") in ("dismissed", "false_positive")
    ]
    by_category: dict[str, int] = {}
    high = 0
    for row in counted:
        by_category[row.get("category")] = by_category.get(row.get("category"), 0) + 1
        if row.get("severity") == "high":
            high += 1
    facts: dict = {
        "trs_score": None,
        "trs_band": None,
        "trs_driver": None,
        "trs_driver_points": None,
        "counted_findings": len(counted),
        "confirmed_findings": int((findings.get("by_status") or {}).get("confirmed", 0) or 0),
        "high_severity_findings": high,
        "dismissed_findings": len(dismissed),
        "top_category": None,
        "top_category_count": 0,
        # IMT principles the top category violates, per the
        # PUBLISHED mapping only (Witte et al. 2025) — None when
        # the top category has no published mapping, so no
        # unpublished claim can leak into the text.
        "top_category_imt_principles": None,
        "overall_conversion": None,
        "top_abandonment_step": None,
        "top_abandonment_sessions": None,
        "top_abandonment_reached": None,
        "top_abandonment_rate": None,
        "overall_fitness": None,
        "slowest_transition": None,
        "top_actions": top_actions,
    }

    # Risk: latest assessment + the component that drives the score.
    if risk_latest:
        facts["trs_score"] = risk_latest.get("score")
        facts["trs_band"] = risk_latest.get("band")
        components = risk_latest.get("components") or {}
        weights = components.get("weights_used") or {}
        contributions: dict[str, float] = {}
        for name in _COMPONENT_KEYS:
            value = components.get(name)
            weight = weights.get(name)
            if value is not None and weight:
                contributions[name] = float(value) * float(weight)
        if contributions:
            driver = max(contributions, key=lambda k: contributions[k])
            total_weight = sum(weights.get(n, 0) for n in contributions)
            facts["trs_driver"] = driver
            facts["trs_driver_points"] = (
                int(round(contributions[driver] / total_weight)) if total_weight else None
            )

    # Most common category among counted findings (ties: alphabetical).
    if by_category:
        top_category, top_count = sorted(by_category.items(), key=lambda kv: (-kv[1], kv[0]))[0]
        facts["top_category"] = top_category
        facts["top_category_count"] = int(top_count)
        published = IMT_VIOLATIONS_PUBLISHED.get(top_category)
        if published:
            facts["top_category_imt_principles"] = list(published)

    # Journey: usable only when at least one session exists.
    journey_usable = bool(
        journey is not None and (journey.get("totals") or {}).get("total_sessions", 0) > 0
    )
    if journey_usable:
        funnel = journey.get("funnel") or []
        if funnel:
            facts["overall_conversion"] = funnel[-1].get("overall_conversion")
        abandonment = journey.get("abandonment") or {}
        top_step = abandonment.get("top_abandonment_step")
        if top_step:
            facts["top_abandonment_step"] = top_step
            for step in abandonment.get("steps", []):
                if step.get("activity") == top_step:
                    facts["top_abandonment_sessions"] = step.get("sessions_abandoned")
                    facts["top_abandonment_rate"] = step.get("abandonment_rate")
                    break
            step_names = [f.get("activity") for f in funnel]
            if top_step in step_names:
                idx = step_names.index(top_step)
                if idx > 0:
                    facts["top_abandonment_reached"] = funnel[idx - 1].get("sessions_reached")

    # Process mining: usable only when at least one trace exists.
    mining_usable = bool(
        mining is not None and (mining.get("totals") or {}).get("total_traces", 0) > 0
    )
    if mining_usable:
        facts["overall_fitness"] = (mining.get("conformance") or {}).get("overall_fitness")
        slowest = (mining.get("bottlenecks") or {}).get("slowest_transition")
        if slowest:
            facts["slowest_transition"] = {
                "from_activity": slowest.get("from_activity"),
                "to_activity": slowest.get("to_activity"),
                "median_seconds": slowest.get("median_seconds"),
            }

    return {
        "text_vi": _executive_text(facts, "vi", website_scoped, journey_usable, mining_usable),
        "text_en": _executive_text(facts, "en", website_scoped, journey_usable, mining_usable),
        "facts": facts,
    }


def _join_list(items: list[str], lang: str) -> str:
    """'a, b và c' / 'a, b and c' — Oxford comma omitted, same as
    the rest of the summary's plain style."""
    if len(items) == 1:
        return items[0]
    joiner = " và " if lang == "vi" else " and "
    return ", ".join(items[:-1]) + joiner + items[-1]


def _executive_text(
    facts: dict,
    lang: str,
    website_scoped: bool,
    journey_usable: bool,
    mining_usable: bool,
) -> str:
    vi = lang == "vi"
    paras: list[str] = []

    # (1) One overall verdict sentence.
    score = facts["trs_score"]
    if score is not None:
        band = _BAND_LABEL.get(facts["trs_band"] or "", {}).get(lang, facts["trs_band"] or "")
        verdict = (
            f"Điểm rủi ro tổng thể là {int(round(score))} trên 100 (mức {band})."
            if vi
            else f"The overall risk score is {int(round(score))} out of 100 ({band} risk)."
        )
        if score == 0:
            verdict += " " + (
                "Điểm bằng 0 vì trong dữ liệu đã đo chưa thấy tín hiệu rủi ro nào."
                if vi
                else "The score is 0 because no risk signal was found in the measured data."
            )
        elif facts["trs_driver"]:
            driver_name = _COMPONENT_LABEL[facts["trs_driver"]][lang]
            points = facts["trs_driver_points"]
            if vi:
                verdict += (
                    f" Yếu tố ảnh hưởng nhiều nhất tới điểm là {driver_name} "
                    f"(đóng góp {points} điểm)."
                )
            else:
                verdict += (
                    f" The biggest contributor to the score is {driver_name} "
                    f"(contributing {points} points)."
                )
        paras.append(verdict)
    else:
        paras.append(
            "Chưa có đánh giá rủi ro nào được tính, nên chưa thể kết luận mức độ rủi ro tổng thể."
            if vi
            else "No risk assessment has been computed yet, so no overall risk level can be stated."
        )

    # (2) Where the problem is — one sentence per signal that exists.
    problems: list[str] = []
    counted = facts["counted_findings"]
    dismissed = facts["dismissed_findings"]
    if counted > 0:
        cat = facts["top_category"]
        cat_label = _CATEGORY_LABEL.get(cat or "", {}).get(lang, cat) if cat else None
        sentence = (
            f"Đã phát hiện {counted} dark pattern cần xử lý, trong đó "
            f"{facts['confirmed_findings']} đã được xác nhận và "
            f"{facts['high_severity_findings']} ở mức nghiêm trọng."
            if vi
            else f"{counted} dark pattern{'s' if counted != 1 else ''} need attention, of which "
            f"{facts['confirmed_findings']} confirmed and "
            f"{facts['high_severity_findings']} high severity."
        )
        if cat_label:
            if vi:
                sentence += (
                    f" Nhóm phổ biến nhất là {cat_label} ({facts['top_category_count']} phát hiện)."
                )
            else:
                sentence += (
                    f" The most common category is {cat_label} "
                    f"({facts['top_category_count']} findings)."
                )
            # IMT interpretation — ONLY from the published mapping
            # (Witte et al. 2025): scarcity → quantity + relevance,
            # sneaking → all four. Any other top category gets no
            # IMT sentence at all, never a proposed mapping stated
            # as fact. The sentence is built from the real counted
            # top category only — no number is invented here.
            principles = facts.get("top_category_imt_principles")
            if principles:
                names = _join_list([_IMT_PRINCIPLE_LABEL[p][lang] for p in principles], lang)
                if vi:
                    sentence += (
                        f" Theo khung IMT (Witte và cộng sự, 2025), nhóm {cat_label} "
                        f"vi phạm nguyên tắc {names}."
                    )
                else:
                    sentence += (
                        f" Under the IMT framework (Witte et al., 2025), the "
                        f"{cat_label} category violates the {names} principle"
                        f"{'s' if len(principles) != 1 else ''}."
                    )
        if dismissed > 0:
            if vi:
                sentence += f" Ngoài ra {dismissed} phát hiện đã bị bác bỏ sau khi xem xét."
            else:
                plural = "s" if dismissed != 1 else ""
                sentence += f" Another {dismissed} finding{plural} were dismissed after review."
        problems.append(sentence)
    elif dismissed > 0:
        problems.append(
            f"Không còn phát hiện dark pattern nào cần xử lý ({dismissed} đã bị bác bỏ)."
            if vi
            else f"No dark-pattern findings need attention ({dismissed} dismissed)."
        )
    else:
        problems.append(
            "Chưa có phát hiện dark pattern nào được ghi nhận."
            if vi
            else "No dark-pattern findings have been recorded."
        )
    if journey_usable:
        step = _activity_label(facts["top_abandonment_step"], lang)
        conv = _fmt_pct(facts["overall_conversion"])
        dropped = facts["top_abandonment_sessions"]
        reached = facts["top_abandonment_reached"]
        rate = _fmt_pct(facts["top_abandonment_rate"])
        if vi:
            sentence = f"Tỉ lệ chuyển đổi tổng thể là {conv}%; bước bỏ dở nhiều nhất là {step}"
            if dropped is not None and reached:
                sentence += f" ({dropped} trong {reached} phiên)"
            elif rate:
                sentence += f" ({rate} phiên bỏ dở)"
            sentence += "."
        else:
            sentence = f"Overall conversion is {conv}%; the step with the most drop-off is {step}"
            if dropped is not None and reached:
                sentence += f" ({dropped} of {reached} sessions)"
            elif rate:
                sentence += f" ({rate} drop-off)"
            sentence += "."
        problems.append(sentence)
    if mining_usable:
        slow = facts["slowest_transition"]
        a = _activity_label(slow["from_activity"], lang)
        b = _activity_label(slow["to_activity"], lang)
        wait = _fmt_duration(slow["median_seconds"], lang)
        problems.append(
            f"Độ phù hợp quy trình là {facts['overall_fitness']:.4f}; "
            f"chuyển đổi chậm nhất là {a} → {b} (chờ trung vị {wait})."
            if vi
            else f"Process conformance (fitness) is {facts['overall_fitness']:.4f}; "
            f"the slowest transition is {a} → {b} (median wait {wait})."
        )
    if not website_scoped and not journey_usable and not mining_usable:
        problems.append(
            "Báo cáo này bao quát toàn tổ chức nên không có dữ liệu hành trình "
            "và process mining — tạo báo cáo cho một website cụ thể để có hai phần này."
            if vi
            else "This report covers the whole organization, so it has no "
            "customer-journey or process-mining data — generate it for a "
            "specific website to include those two parts."
        )
    else:
        if not journey_usable and website_scoped:
            problems.append(
                "Chưa có dữ liệu hành trình khách hàng cho website này."
                if vi
                else "No customer-journey data for this website yet."
            )
        if not mining_usable and website_scoped:
            problems.append(
                "Chưa có dữ liệu process mining cho website này."
                if vi
                else "No process-mining data for this website yet."
            )
    paras.append(" ".join(problems))

    # (3) Do first — the top open recommendations by BPS. Each line
    # is the recommendation title only: the stored suggested_action
    # repeats the step already named in the title (and, for journey
    # recommendations, the same generic checklist in every line), so
    # including it would triple the section without adding anything a
    # manager needs here. The full action text stays in
    # ``facts.top_actions`` and in the report's own Recommendations
    # section directly below.
    actions = facts["top_actions"]
    if actions:
        lines = ["Ưu tiên làm trước:" if vi else "Do first:"]
        for i, action in enumerate(actions, 1):
            lines.append(f"{i}) {action['title_vi' if vi else 'title_en']}")
        paras.append("\n".join(lines))
    else:
        paras.append(
            "Chưa có khuyến nghị nào được tạo. Tạo khuyến nghị từ trang "
            "Khuyến nghị để có hướng xử lý cụ thể."
            if vi
            else "No recommendations have been created yet. Generate "
            "recommendations from the Recommendations page to get concrete "
            "next steps."
        )

    return "\n\n".join(paras)


async def _build_content(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website: Website | None,
    report_type: ReportType,
    dataset_id: uuid.UUID | None,
    audit_job_id: uuid.UUID | None,
    start: datetime | None,
    end: datetime | None,
    session_timeout_minutes: int,
    organization_name: str,
    organization_slug: str,
    generated_at: datetime,
    generated_by_id: uuid.UUID | None,
    detection_run_id: uuid.UUID | None = None,
) -> tuple[dict, dict]:
    """Collect the real sections for the report type and build the
    stored snapshot + the short summary. Journey / process mining
    are computed on demand (Phases 7–8); risk / findings /
    recommendations / audits are read from stored rows."""
    website_id = website.id if website is not None else None
    content: dict = {
        "report_type": report_type.value,
        "label": REPORT_TYPE_LABELS[report_type],
        "organization": {
            "id": str(organization_id),
            "name": organization_name,
            "slug": organization_slug,
        },
        "website": (
            {
                "id": str(website.id),
                "name": website.name,
                "url": website.url,
                "domain": website.domain,
                "status": website.status.value,
            }
            if website is not None
            else None
        ),
        "period": {"start": _iso(start), "end": _iso(end)},
        "scope": {
            "dataset_id": str(dataset_id) if dataset_id is not None else None,
            "audit_job_id": str(audit_job_id) if audit_job_id is not None else None,
            # One browser scan (batch #23): the per-scan report is
            # scoped to this run's findings only. None otherwise.
            "detection_run_id": str(detection_run_id) if detection_run_id is not None else None,
            "session_timeout_minutes": session_timeout_minutes,
        },
        "generated_at": generated_at.isoformat(),
        "generated_by_id": str(generated_by_id) if generated_by_id else None,
        "methodology": METHODOLOGY[report_type],
        "limitations": LIMITATIONS[report_type],
        "sections": {},
    }
    summary: dict = {}

    if report_type in (
        ReportType.AUDIT,
        ReportType.MANAGEMENT_SUMMARY,
    ):
        audit = await _audit_section(db, organization_id, website_id, audit_job_id)
        content["sections"]["audit"] = audit
        if report_type == ReportType.AUDIT:
            summary = {
                "total_jobs": audit["total_jobs"],
                "by_status": audit["by_status"],
                "pages_collected": audit["pages_collected"],
                "pages_failed": audit["pages_failed"],
                "evidence_files": audit["evidence_files"],
            }

    if report_type in (
        ReportType.DARK_PATTERN_FINDINGS,
        ReportType.MANAGEMENT_SUMMARY,
        ReportType.IMPROVEMENT_PROGRESS,
    ):
        findings = await _findings_section(
            db, organization_id, website_id, audit_job_id, detection_run_id
        )
        content["sections"]["findings"] = findings
        if report_type == ReportType.DARK_PATTERN_FINDINGS:
            summary = {
                "total_findings": findings["total"],
                "by_category": findings["by_category"],
                "by_severity": findings["by_severity"],
                "by_status": findings["by_status"],
            }

    if report_type in (ReportType.CUSTOMER_JOURNEY, ReportType.MANAGEMENT_SUMMARY):
        if website_id is None:
            journey = None
        else:
            journey = await journey_service.compute_journey(
                db, organization_id, website_id, dataset_id, start, end, session_timeout_minutes
            )
        content["sections"]["journey"] = journey
        if report_type == ReportType.CUSTOMER_JOURNEY:
            summary = (
                {
                    "total_sessions": journey["totals"]["total_sessions"],
                    "total_events": journey["totals"]["total_events"],
                    "total_cases": journey["totals"]["total_cases"],
                    "overall_conversion": journey["funnel"][-1]["overall_conversion"]
                    if journey["funnel"]
                    else None,
                    "top_abandonment_step": journey["abandonment"]["top_abandonment_step"],
                }
                if journey is not None
                else {
                    "total_sessions": None,
                    "total_events": None,
                    "total_cases": None,
                    "overall_conversion": None,
                    "top_abandonment_step": None,
                    "note": "Customer journey needs a website; this report is org-wide.",
                }
            )

    if report_type in (ReportType.PROCESS_MINING, ReportType.MANAGEMENT_SUMMARY):
        if website_id is None:
            mining = None
        else:
            mining = await process_mining_service.compute_process_mining(
                db, organization_id, website_id, dataset_id, start, end, None
            )
        content["sections"]["process_mining"] = mining
        if report_type == ReportType.PROCESS_MINING:
            summary = (
                {
                    "total_traces": mining["totals"]["total_traces"],
                    "total_events": mining["totals"]["total_events"],
                    "total_transitions": mining["totals"]["total_transitions"],
                    "overall_fitness": mining["conformance"]["overall_fitness"],
                    "slowest_transition": mining["bottlenecks"]["slowest_transition"],
                }
                if mining is not None
                else {
                    "total_traces": None,
                    "total_events": None,
                    "total_transitions": None,
                    "overall_fitness": None,
                    "slowest_transition": None,
                    "note": "Process mining needs a website; this report is org-wide.",
                }
            )

    if report_type in (ReportType.RISK_ASSESSMENT, ReportType.MANAGEMENT_SUMMARY):
        risk = await _risk_section(db, organization_id, website_id)
        content["sections"]["risk"] = risk
        if report_type == ReportType.RISK_ASSESSMENT:
            latest = risk["latest"]
            summary = {
                "latest_score": latest["score"] if latest else None,
                "latest_band": latest["band"] if latest else None,
                "assessments_count": risk["count"],
                "formula_version": latest["formula_version"] if latest else None,
            }

    if report_type in (ReportType.MANAGEMENT_SUMMARY, ReportType.IMPROVEMENT_PROGRESS):
        recs = await _recommendations_section(db, organization_id, website_id)
        content["sections"]["recommendations"] = recs

    if report_type == ReportType.MANAGEMENT_SUMMARY:
        risk = content["sections"].get("risk", {})
        findings = content["sections"].get("findings", {})
        journey = content["sections"].get("journey")
        mining = content["sections"].get("process_mining")
        recs = content["sections"]["recommendations"]
        latest = risk.get("latest") if isinstance(risk, dict) else None
        summary = {
            "trs_score": latest["score"] if latest else None,
            "trs_band": latest["band"] if latest else None,
            "total_findings": findings.get("total"),
            "confirmed_findings": findings.get("by_status", {}).get("confirmed", 0),
            "total_sessions": journey["totals"]["total_sessions"] if journey else None,
            "overall_conversion": (
                journey["funnel"][-1]["overall_conversion"]
                if journey and journey["funnel"]
                else None
            ),
            "top_abandonment_step": (
                journey["abandonment"]["top_abandonment_step"] if journey else None
            ),
            "overall_fitness": mining["conformance"]["overall_fitness"] if mining else None,
            "total_recommendations": recs["total"],
            "open_recommendations": recs["open"],
        }
        # Batch #18: plain-language executive summary, built from the
        # sections above and stored in the snapshot.
        content["sections"]["executive_summary"] = await _executive_summary_section(
            db, organization_id, website_id, content["sections"]
        )

    if report_type == ReportType.IMPROVEMENT_PROGRESS:
        risk = await _risk_section(db, organization_id, website_id)
        content["sections"]["risk"] = risk
        assessments = risk["assessments"]
        trend = [
            {
                "assessment_id": item["id"],
                "score": item["score"],
                "band": item["band"],
                "computed_at": item["computed_at"],
            }
            for item in assessments
        ]
        # Assessments are newest first; first vs latest compares the
        # oldest stored score with the newest one.
        first_score = trend[-1]["score"] if trend else None
        latest_score = trend[0]["score"] if trend else None
        content["sections"]["risk_trend"] = {
            "assessments": trend,
            "first_score": first_score,
            "latest_score": latest_score,
            "delta": (
                round(latest_score - first_score, 4)
                if first_score is not None and latest_score is not None
                else None
            ),
        }
        recs = content["sections"]["recommendations"]
        findings = content["sections"]["findings"]
        summary = {
            "total_recommendations": recs["total"],
            "open_recommendations": recs["open"],
            "by_status": recs["by_status"],
            "by_priority": recs["by_priority"],
            "risk_assessments": risk["count"],
            "first_trs_score": first_score,
            "latest_trs_score": latest_score,
        }

    return content, summary


async def generate_report(
    db: AsyncSession,
    organization_id: uuid.UUID,
    organization_name: str,
    organization_slug: str,
    generated_by_id: uuid.UUID | None,
    report_type: ReportType,
    website_id: uuid.UUID | None = None,
    dataset_id: uuid.UUID | None = None,
    audit_job_id: uuid.UUID | None = None,
    detection_run_id: uuid.UUID | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    session_timeout_minutes: int = 30,
) -> Report:
    """Validate the scope, collect the real data, and store the
    report snapshot. The caller commits (as the other generate
    endpoints do).

    ``detection_run_id`` (batch #23) scopes a
    ``dark_pattern_findings`` report to ONE browser scan: only
    that run's findings are in the snapshot, so the extension —
    now the primary scan path — gets a per-scan report equivalent
    to the old audit report. It is rejected for any other report
    type (a browser run has no audit / journey / mining / risk
    data, so scoping those sections to one run would be a lie),
    and the run must be a browser run of this org (404 otherwise);
    the website is derived from the run when not given.
    """
    if start is not None and end is not None and start > end:
        raise HTTPException(status_code=422, detail="start must not be after end")
    if report_type in WEBSITE_REQUIRED_TYPES and website_id is None and detection_run_id is None:
        raise HTTPException(
            status_code=422,
            detail=f"website_id is required for a {report_type.value} report",
        )
    if detection_run_id is not None:
        if report_type != ReportType.DARK_PATTERN_FINDINGS:
            raise HTTPException(
                status_code=422,
                detail="detection_run_id is only supported for dark_pattern_findings reports",
            )
        run = await detection_service.get_detection_run(db, organization_id, detection_run_id)
        if run.source != "browser":
            raise HTTPException(
                status_code=422,
                detail="detection_run_id must be a browser scan run",
            )
        if website_id is not None and run.website_id != website_id:
            raise HTTPException(status_code=404, detail="Detection run not found for this website")
        website_id = run.website_id
    website = await _validate_scope(db, organization_id, website_id, dataset_id, audit_job_id)
    generated_at = datetime.now(UTC)
    content, summary = await _build_content(
        db,
        organization_id,
        website,
        report_type,
        dataset_id,
        audit_job_id,
        start,
        end,
        session_timeout_minutes,
        organization_name,
        organization_slug,
        generated_at,
        generated_by_id,
        detection_run_id,
    )
    label = REPORT_TYPE_LABELS[report_type]
    scope_name = website.name if website is not None else organization_name
    report = Report(
        organization_id=organization_id,
        website_id=website_id,
        report_type=report_type,
        status="generated",
        title=f"{label} — {scope_name} — {generated_at.date().isoformat()}",
        content=content,
        summary=summary,
        scope=content["scope"],
        generated_by_id=generated_by_id,
        generated_at=generated_at,
    )
    db.add(report)
    await db.flush()
    activity_log_service.record(
        db,
        organization_id,
        generated_by_id,
        activity_log_service.ACTION_REPORT_GENERATED,
        "report",
        report.id,
        {
            "report_type": report_type.value,
            "website_id": str(website_id) if website_id else None,
            "detection_run_id": str(detection_run_id) if detection_run_id else None,
        },
    )
    await db.flush()
    await db.refresh(report)
    return report


def report_response(report: Report, include_content: bool = True) -> dict:
    body = {
        "id": str(report.id),
        "organization_id": str(report.organization_id),
        "website_id": str(report.website_id) if report.website_id else None,
        "report_type": report.report_type.value,
        "label": REPORT_TYPE_LABELS[report.report_type],
        "status": report.status,
        "title": report.title,
        "summary": report.summary,
        "scope": report.scope,
        "generated_by_id": str(report.generated_by_id) if report.generated_by_id else None,
        "generated_at": report.generated_at.isoformat() if report.generated_at else None,
        "created_at": report.created_at.isoformat() if report.created_at else None,
    }
    if include_content:
        body["content"] = report.content
    return body


async def list_reports(
    db: AsyncSession,
    organization_id: uuid.UUID,
    page: int,
    page_size: int,
    report_type: ReportType | None = None,
    website_id: uuid.UUID | None = None,
) -> tuple[list[Report], int]:
    stmt = select(Report).where(Report.organization_id == organization_id)
    if report_type is not None:
        stmt = stmt.where(Report.report_type == report_type)
    if website_id is not None:
        stmt = stmt.where(Report.website_id == website_id)
    total_row = await db.execute(select(func.count()).select_from(stmt.subquery()))
    rows = await db.execute(
        stmt.order_by(Report.generated_at.desc(), Report.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows.scalars().all()), int(total_row.scalar_one())


async def get_report(db: AsyncSession, organization_id: uuid.UUID, report_id: uuid.UUID) -> Report:
    report = await db.get(Report, report_id)
    if report is None or report.organization_id != organization_id:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


async def count_reports_for_org(db: AsyncSession, organization_id: uuid.UUID) -> int:
    row = await db.execute(
        select(func.count()).select_from(Report).where(Report.organization_id == organization_id)
    )
    return int(row.scalar_one())


# ---------------------------------------------------------------------------
# CSV export
# ---------------------------------------------------------------------------


def _csv_text(header: list[str], rows: list[list[object]]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        writer.writerow(["" if value is None else value for value in row])
    return buffer.getvalue()


def _fmt(value: object) -> object:
    """Render a JSON value as a CSV cell: dicts/lists become their
    JSON-ish string, floats keep full precision."""
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        import json

        return json.dumps(value, ensure_ascii=False)
    return value


def build_csv(report: Report) -> tuple[str, str]:
    """Return (filename, csv text) for a stored report. Each report
    type exports one table, documented here and in DECISIONS.md:

    * audit → one row per audit job
    * dark_pattern_findings → one row per finding
    * customer_journey → one row per funnel step
    * process_mining → one row per DFG edge
    * risk_assessment → one row per stored assessment
    * management_summary → one row per key metric
    * improvement_progress → one row per recommendation
    """
    content = report.content
    sections = content.get("sections", {}) if isinstance(content, dict) else {}
    report_type = report.report_type
    short_id = str(report.id)[:8]
    filename = f"report_{report_type.value}_{short_id}.csv"

    if report_type == ReportType.AUDIT:
        jobs = sections.get("audit", {}).get("jobs", [])
        return filename, _csv_text(
            [
                "audit_job_id",
                "website_id",
                "status",
                "start_url",
                "pages_collected",
                "pages_failed",
                "progress",
                "execution_mode",
                "created_at",
                "finished_at",
            ],
            [
                [
                    j["id"],
                    j["website_id"],
                    j["status"],
                    j["start_url"],
                    j["pages_collected"],
                    j["pages_failed"],
                    j["progress"],
                    j["execution_mode"],
                    j["created_at"],
                    j["finished_at"],
                ]
                for j in jobs
            ],
        )
    if report_type == ReportType.DARK_PATTERN_FINDINGS:
        findings = sections.get("findings", {}).get("findings", [])
        return filename, _csv_text(
            [
                "finding_id",
                "rule_id",
                "rule_name",
                "category",
                "severity",
                "status",
                "confidence",
                "page_url",
                "matched_text",
                "audit_job_id",
            ],
            [
                [
                    f["id"],
                    f["rule_id"],
                    f["rule_name"],
                    f["category"],
                    f["severity"],
                    f["status"],
                    f["confidence"],
                    f["page_url"],
                    f["matched_text"],
                    f["audit_job_id"],
                ]
                for f in findings
            ],
        )
    if report_type == ReportType.CUSTOMER_JOURNEY:
        journey = sections.get("journey")
        steps = journey["funnel"] if journey else []
        return filename, _csv_text(
            [
                "step",
                "activity",
                "sessions_reached",
                "conversion_from_previous",
                "overall_conversion",
                "dropoff_sessions",
                "dropoff_rate",
            ],
            [
                [
                    s["step"],
                    s["activity"],
                    s["sessions_reached"],
                    s["conversion_from_previous"],
                    s["overall_conversion"],
                    s["dropoff_sessions"],
                    s["dropoff_rate"],
                ]
                for s in steps
            ],
        )
    if report_type == ReportType.PROCESS_MINING:
        mining = sections.get("process_mining")
        edges = mining["dfg"]["edges"] if mining else []
        return filename, _csv_text(
            ["from_activity", "to_activity", "count"],
            [[e["from_activity"], e["to_activity"], e["count"]] for e in edges],
        )
    if report_type == ReportType.RISK_ASSESSMENT:
        assessments = sections.get("risk", {}).get("assessments", [])
        return filename, _csv_text(
            [
                "assessment_id",
                "score",
                "band",
                "status",
                "formula_version",
                "computed_at",
                "severity",
                "visibility",
                "user_control",
                "evidence_confidence",
            ],
            [
                [
                    a["id"],
                    a["score"],
                    a["band"],
                    a["status"],
                    a["formula_version"],
                    a["computed_at"],
                    a["components"].get("severity"),
                    a["components"].get("visibility"),
                    a["components"].get("user_control"),
                    a["components"].get("evidence_confidence"),
                ]
                for a in assessments
            ],
        )
    if report_type == ReportType.MANAGEMENT_SUMMARY:
        summary = report.summary or {}
        rows = [[key, _fmt(value)] for key, value in summary.items()]
        return filename, _csv_text(["metric", "value"], rows)
    # improvement_progress
    items = sections.get("recommendations", {}).get("items", [])
    return filename, _csv_text(
        [
            "recommendation_id",
            "title",
            "source_type",
            "status",
            "priority",
            "bps_score",
            "created_at",
        ],
        [
            [
                r["id"],
                r["title"],
                r["source_type"],
                r["status"],
                r["priority"],
                r["bps_score"],
                r["created_at"],
            ]
            for r in items
        ],
    )
