"""Activity log — Phase 11, Workflow 11.

Append-only record of the key actions in an organization. The
service only *adds* rows; nothing in the application updates or
deletes them. Callers record the entry and then commit/flush as
their own flow already does — ``record`` itself does not commit,
so a log entry is stored in the same transaction as the action it
describes (an action that fails and rolls back leaves no log row
claiming it happened).

Reading: ``entry_response`` returns the stored row as-is (raw ids +
the stored detail JSON). ``enrich_entries`` (batch #14) adds the
human-readable display fields the Settings page shows — actor name
+ email, a human object label, and a short summary in both
languages — resolved in batch from the referenced rows. Every
enriched value is built from stored data only; when the referenced
row is gone (a deleted user, a deleted website) the field falls
back to the raw id or ``None`` and the frontend shows the id.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditJob
from app.models.findings import DetectionRun, Finding
from app.models.identity import Organization, User
from app.models.recommendations import Recommendation
from app.models.reports import ActivityLog
from app.models.risk import RiskAssessment
from app.models.website import Website

# Stable action names. The API and the tests use these exact strings.
ACTION_AUDIT_CREATED = "audit.created"
ACTION_BROWSER_SCAN_CREATED = "browser_scan.created"
ACTION_FINDING_REVIEWED = "finding.reviewed"
ACTION_RISK_COMPUTED = "risk.computed"
ACTION_RECOMMENDATION_STATUS_CHANGED = "recommendation.status_changed"
ACTION_RECOMMENDATION_DELETED = "recommendation.deleted"
ACTION_RECOMMENDATIONS_CLEANED_UP = "recommendation.cleanup"
ACTION_REPORT_GENERATED = "report.generated"
ACTION_REPORT_DELETED = "report.deleted"
ACTION_SETTINGS_UPDATED = "settings.updated"
ACTION_MEMBER_ADDED = "member.added"
ACTION_MEMBER_ROLE_CHANGED = "member.role_changed"
ACTION_MEMBER_REMOVED = "member.removed"
ACTION_PAYMENT_COMPLETED = "payment.completed"
ACTION_SUBSCRIPTION_CHANGED = "subscription.changed"

ACTIONS: frozenset[str] = frozenset(
    {
        ACTION_AUDIT_CREATED,
        ACTION_BROWSER_SCAN_CREATED,
        ACTION_FINDING_REVIEWED,
        ACTION_RISK_COMPUTED,
        ACTION_RECOMMENDATION_STATUS_CHANGED,
        ACTION_RECOMMENDATION_DELETED,
        ACTION_RECOMMENDATIONS_CLEANED_UP,
        ACTION_REPORT_GENERATED,
        ACTION_REPORT_DELETED,
        ACTION_SETTINGS_UPDATED,
        ACTION_MEMBER_ADDED,
        ACTION_MEMBER_ROLE_CHANGED,
        ACTION_MEMBER_REMOVED,
        ACTION_PAYMENT_COMPLETED,
        ACTION_SUBSCRIPTION_CHANGED,
    }
)


def record(
    db: AsyncSession,
    organization_id: uuid.UUID,
    actor_id: uuid.UUID | None,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | None = None,
    detail: dict | None = None,
) -> ActivityLog:
    """Append one log entry. Does not commit — the caller does."""
    entry = ActivityLog(
        organization_id=organization_id,
        actor_id=actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=detail or {},
        created_at=datetime.now(UTC),
    )
    db.add(entry)
    return entry


def entry_response(entry: ActivityLog) -> dict:
    return {
        "id": str(entry.id),
        "organization_id": str(entry.organization_id),
        "actor_id": str(entry.actor_id) if entry.actor_id else None,
        "action": entry.action,
        "entity_type": entry.entity_type,
        "entity_id": str(entry.entity_id) if entry.entity_id else None,
        "detail": entry.detail,
        "created_at": entry.created_at.isoformat() if entry.created_at else None,
    }


# --- Human-readable enrichment (batch #14) ---

_BAND_LABELS: dict[str, dict[str, str]] = {
    "vi": {
        "low": "thấp",
        "medium": "trung bình",
        "high": "cao",
        "critical": "nghiêm trọng",
    },
    "en": {"low": "low", "medium": "medium", "high": "high", "critical": "critical"},
}

_REC_STATUS_LABELS: dict[str, dict[str, str]] = {
    "vi": {
        "draft": "chờ xử lý",
        "pending_review": "chờ duyệt",
        "approved": "đã duyệt",
        "in_progress": "đang làm",
        "completed": "hoàn thành",
        "rejected": "từ chối",
        "cancelled": "đã hủy",
    },
    "en": {
        "draft": "to do",
        "pending_review": "pending review",
        "approved": "approved",
        "in_progress": "in progress",
        "completed": "completed",
        "rejected": "rejected",
        "cancelled": "cancelled",
    },
}



# Batch 26.93: localized labels for values that used to leak into
# the activity-log summary as raw codes (report types, roles,
# finding statuses, settings field names).
_REPORT_TYPE_LABELS: dict[str, dict[str, str]] = {
    "vi": {
        "audit": "kiểm toán",
        "dark_pattern_findings": "phát hiện dark pattern",
        "customer_journey": "hành trình khách hàng",
        "process_mining": "khai phá quy trình",
        "risk_assessment": "đánh giá rủi ro",
        "management_summary": "tổng hợp quản lý",
        "improvement_progress": "tiến triển cải thiện",
        "unified": "tổng hợp",
    },
    "en": {
        "audit": "audit",
        "dark_pattern_findings": "dark pattern findings",
        "customer_journey": "customer journey",
        "process_mining": "process mining",
        "risk_assessment": "risk assessment",
        "management_summary": "management summary",
        "improvement_progress": "improvement progress",
        "unified": "unified",
    },
}

_ROLE_LABELS: dict[str, dict[str, str]] = {
    "vi": {
        "owner": "Chủ tổ chức",
        "admin": "Quản trị viên",
        "viewer": "Chỉ xem",
        "analyst": "Phân tích (cũ)",
    },
    "en": {
        "owner": "Owner",
        "admin": "Administrator",
        "viewer": "Viewer",
        "analyst": "Analyst (legacy)",
    },
}

_FINDING_STATUS_LABELS: dict[str, dict[str, str]] = {
    "vi": {
        "unreviewed": "chưa xem xét",
        "confirmed": "đã xác nhận",
        "dismissed": "đã bác bỏ",
        "false_positive": "báo sai",
    },
    "en": {
        "unreviewed": "unreviewed",
        "confirmed": "confirmed",
        "dismissed": "dismissed",
        "false_positive": "false positive",
    },
}

_PLAN_LABELS: dict[str, str] = {
    "free": "Free",
    "starter": "Starter",
    "growth": "Growth",
    "enterprise": "Enterprise",
}

_SUB_STATUS_LABELS: dict[str, dict[str, str]] = {
    "vi": {
        "active": "đang hoạt động",
        "superseded": "đã bị thay thế",
        "expired": "đã hết hạn",
        "cancelled": "đã hủy",
    },
    "en": {
        "active": "active",
        "superseded": "superseded",
        "expired": "expired",
        "cancelled": "cancelled",
    },
}


_SETTINGS_FIELD_LABELS: dict[str, dict[str, str]] = {
    "vi": {
        "timezone": "múi giờ",
        "session_timeout_minutes": "khoảng ngắt phiên hành trình",
        "default_language": "ngôn ngữ mặc định",
        "notify_audit_completed": "thông báo kiểm toán hoàn thành",
        "notify_risk_computed": "thông báo đã tính điểm rủi ro",
        "notify_recommendation_approved": "thông báo khuyến nghị được phê duyệt",
    },
    "en": {
        "timezone": "timezone",
        "session_timeout_minutes": "journey session gap",
        "default_language": "default language",
        "notify_audit_completed": "audit-completed notification",
        "notify_risk_computed": "risk-computed notification",
        "notify_recommendation_approved": "recommendation-approved notification",
    },
}


def _short_id(value: uuid.UUID | None) -> str:
    return str(value)[:8] if value is not None else "—"


def _fmt_number(value) -> str:
    """A stored number as short text (16.9792, 0); ``—`` when None."""
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.4f}".rstrip("0").rstrip(".") or "0"
    return str(value)


def _summary(action: str, detail: dict) -> dict[str, str] | None:
    """A short readable summary of one entry, in both languages,
    built only from the stored detail — never invented values.
    Returns None when the action has no known summary shape; the
    frontend then falls back to the raw detail JSON."""
    if action == ACTION_AUDIT_CREATED:
        url = detail.get("start_url") or detail.get("website_id")
        if url:
            return {
                "vi": f"Đã tạo kiểm toán cho {url}",
                "en": f"Created audit of {url}",
            }
        return {"vi": "Đã tạo kiểm toán", "en": "Created audit"}
    if action == ACTION_BROWSER_SCAN_CREATED:
        url = detail.get("url") or "—"
        count = detail.get("findings_created")
        count_text = _fmt_number(count) if isinstance(count, (int, float)) else "—"
        return {
            "vi": f"Quét trình duyệt {url}: {count_text} phát hiện",
            "en": f"Browser scan of {url}: {count_text} findings",
        }
    if action == ACTION_RISK_COMPUTED:
        score = detail.get("score")
        band = detail.get("band")
        if score is None:
            return {
                "vi": "Đã tính điểm rủi ro: chưa đủ dữ liệu",
                "en": "Computed risk score: insufficient data",
            }
        out = {}
        for lang in ("vi", "en"):
            band_label = _BAND_LABELS[lang].get(band or "", band or "")
            text = f"{_fmt_number(score)} ({band_label})" if band_label else _fmt_number(score)
            out[lang] = (
                f"Đã tính điểm rủi ro: {text}" if lang == "vi" else f"Computed risk score: {text}"
            )
        return out
    if action == ACTION_RECOMMENDATION_STATUS_CHANGED:
        from_status = str(detail.get("from_status") or "")
        to_status = str(detail.get("to_status") or "")
        return {
            "vi": (
                f"Khuyến nghị: {_REC_STATUS_LABELS['vi'].get(from_status, from_status)}"
                f" → {_REC_STATUS_LABELS['vi'].get(to_status, to_status)}"
            ),
            "en": (
                f"Recommendation: {_REC_STATUS_LABELS['en'].get(from_status, from_status)}"
                f" → {_REC_STATUS_LABELS['en'].get(to_status, to_status)}"
            ),
        }
    if action == ACTION_RECOMMENDATION_DELETED:
        status = str(detail.get("status") or "")
        return {
            "vi": f"Đã xóa khuyến nghị ({_REC_STATUS_LABELS['vi'].get(status, status)})",
            "en": f"Deleted a recommendation ({_REC_STATUS_LABELS['en'].get(status, status)})",
        }
    if action == ACTION_RECOMMENDATIONS_CLEANED_UP:
        deleted = _fmt_number(detail.get("deleted"))
        cancelled = _fmt_number(detail.get("cancelled"))
        rejected = _fmt_number(detail.get("rejected"))
        return {
            "vi": (f"Đã xóa {deleted} khuyến nghị cũ ({cancelled} đã hủy, {rejected} đã từ chối)"),
            "en": (
                f"Deleted {deleted} old recommendations "
                f"({cancelled} cancelled, {rejected} rejected)"
            ),
        }
    if action in (ACTION_REPORT_GENERATED, ACTION_REPORT_DELETED):
        report_type = str(detail.get("report_type") or "")
        title = str(detail.get("title") or "")
        out = {}
        for lang in ("vi", "en"):
            type_label = _REPORT_TYPE_LABELS[lang].get(report_type, report_type)
            if action == ACTION_REPORT_DELETED:
                text = (
                    f"Đã xóa báo cáo {type_label}"
                    if lang == "vi"
                    else f"Deleted {type_label} report"
                )
                if title:
                    text = f"{text}: {title}"
            else:
                text = (
                    f"Đã tạo báo cáo {type_label}"
                    if lang == "vi"
                    else f"Generated {type_label} report"
                )
            out[lang] = text
        return out
    if action == ACTION_MEMBER_ADDED:
        email = detail.get("email") or "—"
        role = str(detail.get("role") or "")
        return {
            "vi": f"Thêm thành viên {email} ({_ROLE_LABELS['vi'].get(role, role)})",
            "en": f"Added member {email} ({_ROLE_LABELS['en'].get(role, role)})",
        }
    if action == ACTION_MEMBER_ROLE_CHANGED:
        role = str(detail.get("role") or "")
        return {
            "vi": f"Đổi vai trò thành {_ROLE_LABELS['vi'].get(role, role)}",
            "en": f"Changed role to {_ROLE_LABELS['en'].get(role, role)}",
        }
    if action == ACTION_MEMBER_REMOVED:
        role = str(detail.get("role") or "")
        if role:
            return {
                "vi": f"Xóa thành viên (vai trò: {_ROLE_LABELS['vi'].get(role, role)})",
                "en": f"Removed member (role: {_ROLE_LABELS['en'].get(role, role)})",
            }
        return {"vi": "Xóa thành viên", "en": "Removed member"}
    if action == ACTION_SETTINGS_UPDATED:
        changed = detail.get("changed") or {}
        fields = sorted(str(k) for k in changed) if isinstance(changed, dict) else []
        if fields:
            return {
                "vi": "Cập nhật cài đặt: "
                + ", ".join(_SETTINGS_FIELD_LABELS["vi"].get(f, f) for f in fields),
                "en": "Updated settings: "
                + ", ".join(_SETTINGS_FIELD_LABELS["en"].get(f, f) for f in fields),
            }
        return {"vi": "Cập nhật cài đặt", "en": "Updated settings"}
    if action == ACTION_FINDING_REVIEWED:
        rule_id = detail.get("rule_id") or "—"
        status = str(detail.get("status") or "")
        return {
            "vi": f"Đánh giá phát hiện {rule_id}: "
            f"{_FINDING_STATUS_LABELS['vi'].get(status, status)}",
            "en": f"Reviewed finding {rule_id}: "
            f"{_FINDING_STATUS_LABELS['en'].get(status, status)}",
        }
    if action == ACTION_PAYMENT_COMPLETED:
        amount = detail.get("amount_vnd")
        amount_text = (
            f"{amount:,}".replace(",", ".") + " ₫" if isinstance(amount, (int, float)) else "—"
        )
        plan_code = str(detail.get("plan_code") or "")
        plan = _PLAN_LABELS.get(plan_code, plan_code or "—")
        txn = detail.get("txn_ref") or "—"
        return {
            "vi": f"Thanh toán {amount_text} gói {plan} ({txn})",
            "en": f"Payment {amount_text} for plan {plan} ({txn})",
        }
    if action == ACTION_SUBSCRIPTION_CHANGED:
        if detail.get("cancel_at_period_end"):
            return {
                "vi": "Hủy gia hạn gói",
                "en": "Cancelled subscription renewal",
            }
        plan_code = str(detail.get("plan_code") or "")
        plan = _PLAN_LABELS.get(plan_code, plan_code or "—")
        status = str(detail.get("status") or "")
        if status:
            vi_status = _SUB_STATUS_LABELS["vi"].get(status, status)
            en_status = _SUB_STATUS_LABELS["en"].get(status, status)
            return {
                "vi": f"Gói đổi thành {plan} ({vi_status})",
                "en": f"Subscription changed to {plan} ({en_status})",
            }
        return {
            "vi": f"Gói đổi thành {plan}",
            "en": f"Subscription changed to {plan}",
        }
    return None


def _object_label(entry: ActivityLog, loaded: dict) -> str:
    """A human label for the row the entry is about. Falls back to
    the entity type + short id when the referenced row is gone."""
    detail = entry.detail or {}
    entity_type = entry.entity_type
    if entity_type == "audit_job":
        job = loaded["audit_jobs"].get(entry.entity_id)
        if job is not None:
            return loaded["websites"].get(job.website_id) or job.start_url
        return f"Audit {_short_id(entry.entity_id)}"
    if entity_type == "detection_run":
        if detail.get("url"):
            return str(detail["url"])
        run = loaded["detection_runs"].get(entry.entity_id)
        if run is not None:
            return loaded["websites"].get(run.website_id) or f"Browser scan {_short_id(run.id)}"
        return f"Browser scan {_short_id(entry.entity_id)}"
    if entity_type == "risk_assessment":
        assessment = loaded["risk_assessments"].get(entry.entity_id)
        url = None
        score = detail.get("score")
        band = detail.get("band")
        if assessment is not None:
            url = loaded["websites"].get(assessment.website_id)
            score = assessment.score
            band = assessment.band
        if url is None:
            url = f"Risk assessment {_short_id(entry.entity_id)}"
        if score is None:
            return url
        band_text = f" ({band})" if band else ""
        return f"{url} · TRS {_fmt_number(score)}{band_text}"
    if entity_type == "report":
        return str(detail.get("report_type") or f"Report {_short_id(entry.entity_id)}")
    if entity_type == "organization_member":
        user = loaded["users"].get(entry.entity_id)
        if user is not None:
            return user.email
        return str(detail.get("email") or f"Member {_short_id(entry.entity_id)}")
    if entity_type in ("organization_settings", "organization"):
        return loaded["org_names"].get(entry.organization_id) or "Organization"
    if entity_type == "recommendation":
        rec = loaded["recommendations"].get(entry.entity_id)
        if rec is not None and rec.title:
            return rec.title[:80]
        # Batch 26.76: a deleted recommendation keeps its stored
        # title in the log detail, so the entry stays readable.
        if detail.get("title"):
            return str(detail["title"])[:80]
        return f"Recommendation {_short_id(entry.entity_id)}"
    if entity_type == "finding":
        finding = loaded["findings"].get(entry.entity_id)
        if finding is not None:
            return finding.title or finding.rule_id
        return f"Finding {_short_id(entry.entity_id)}"
    if entity_type == "website":
        website = loaded["websites"].get(entry.entity_id)
        if website is not None:
            return website
        return f"Website {_short_id(entry.entity_id)}"
    if entity_type == "payment_order":
        txn = detail.get("txn_ref")
        return f"Order {txn}" if txn else f"Payment order {_short_id(entry.entity_id)}"
    if entity_type == "subscription":
        plan = detail.get("plan_code")
        return f"Subscription {plan}" if plan else f"Subscription {_short_id(entry.entity_id)}"
    return f"{entity_type} {_short_id(entry.entity_id)}" if entry.entity_id else entity_type


async def enrich_entries(db: AsyncSession, entries: list[ActivityLog]) -> list[dict]:
    """``entry_response`` plus human-readable display fields:
    ``actor_name`` / ``actor_email`` (None when the user is gone —
    the frontend falls back to the raw actor id), ``object_label``
    and ``summary`` (``{"vi": ..., "en": ...}`` or None). All
    referenced rows are loaded in batch — one query per entity
    type, not one per entry."""
    if not entries:
        return []
    user_ids = {e.actor_id for e in entries if e.actor_id}
    user_ids |= {
        e.entity_id for e in entries if e.entity_type == "organization_member" and e.entity_id
    }
    users: dict = {}
    if user_ids:
        rows = await db.execute(select(User).where(User.id.in_(user_ids)))
        users = {u.id: u for u in rows.scalars().all()}

    async def _load(model, ids: set):
        if not ids:
            return {}
        rows = await db.execute(select(model).where(model.id.in_(ids)))
        return {row.id: row for row in rows.scalars().all()}

    audit_jobs = await _load(
        AuditJob, {e.entity_id for e in entries if e.entity_type == "audit_job" and e.entity_id}
    )
    detection_runs = await _load(
        DetectionRun,
        {e.entity_id for e in entries if e.entity_type == "detection_run" and e.entity_id},
    )
    risk_assessments = await _load(
        RiskAssessment,
        {e.entity_id for e in entries if e.entity_type == "risk_assessment" and e.entity_id},
    )
    recommendations = await _load(
        Recommendation,
        {e.entity_id for e in entries if e.entity_type == "recommendation" and e.entity_id},
    )
    findings = await _load(
        Finding, {e.entity_id for e in entries if e.entity_type == "finding" and e.entity_id}
    )

    website_ids: set = set()
    for job in audit_jobs.values():
        website_ids.add(job.website_id)
    for run in detection_runs.values():
        website_ids.add(run.website_id)
    for assessment in risk_assessments.values():
        website_ids.add(assessment.website_id)
    for entry in entries:
        website_id = (entry.detail or {}).get("website_id")
        if isinstance(website_id, str):
            try:
                website_ids.add(uuid.UUID(website_id))
            except ValueError:
                pass
    websites: dict = {}
    if website_ids:
        rows = await db.execute(select(Website).where(Website.id.in_(website_ids)))
        websites = {w.id: w.url for w in rows.scalars().all()}

    org_ids = {e.organization_id for e in entries}
    org_names: dict = {}
    if org_ids:
        rows = await db.execute(select(Organization).where(Organization.id.in_(org_ids)))
        org_names = {o.id: o.name for o in rows.scalars().all()}

    loaded = {
        "users": users,
        "audit_jobs": audit_jobs,
        "detection_runs": detection_runs,
        "risk_assessments": risk_assessments,
        "recommendations": recommendations,
        "findings": findings,
        "websites": websites,
        "org_names": org_names,
    }
    enriched = []
    for entry in entries:
        base = entry_response(entry)
        actor = users.get(entry.actor_id) if entry.actor_id else None
        base["actor_name"] = actor.name if actor is not None else None
        base["actor_email"] = actor.email if actor is not None else None
        base["object_label"] = _object_label(entry, loaded)
        base["summary"] = _summary(entry.action, entry.detail or {})
        enriched.append(base)
    return enriched


async def list_entries(
    db: AsyncSession,
    organization_id: uuid.UUID,
    page: int,
    page_size: int,
    action: str | None = None,
    entity_type: str | None = None,
    actor_id: uuid.UUID | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
) -> tuple[list[ActivityLog], int]:
    stmt = select(ActivityLog).where(ActivityLog.organization_id == organization_id)
    if action is not None:
        stmt = stmt.where(ActivityLog.action == action)
    if entity_type is not None:
        stmt = stmt.where(ActivityLog.entity_type == entity_type)
    if actor_id is not None:
        stmt = stmt.where(ActivityLog.actor_id == actor_id)
    if start is not None:
        stmt = stmt.where(ActivityLog.created_at >= start)
    if end is not None:
        stmt = stmt.where(ActivityLog.created_at <= end)
    total_row = await db.execute(select(func.count()).select_from(stmt.subquery()))
    rows = await db.execute(
        stmt.order_by(ActivityLog.created_at.desc(), ActivityLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list(rows.scalars().all()), int(total_row.scalar_one())
