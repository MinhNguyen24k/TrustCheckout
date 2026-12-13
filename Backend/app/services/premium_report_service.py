"""Premium process-comparison snapshot for reports (batch 26.63).

The report service calls this module only while it is generating a
new report.  It checks the organization's current plan first: when
Premium is not activated it returns ``None`` and the caller stores
no Premium section at all.  When Premium is activated it stores the
existing standard-vs-actual comparison plus a bilingual presentation
(conclusion, formatted evidence, causes, solutions, scenario impact,
owner and re-measure plan).  Web, PDF, CSV and JSON then render that
stored snapshot only, so later upgrades/downgrades never rewrite an
old report.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import OrganizationMember, User
from app.models.website import Website
from app.services import process_premium_service

SECTION_KEY = "premium_process_comparison"

ACTIVITY_VI = {
    "Product Viewed": "Xem sản phẩm",
    "Added to Cart": "Thêm vào giỏ hàng",
    "Checkout Started": "Bắt đầu thanh toán",
    "Payment Initiated": "Khởi tạo thanh toán",
    "Payment Failed": "Thanh toán thất bại",
    "Order Completed": "Hoàn tất đơn hàng",
    "Order Confirmed": "Xác nhận đơn",
    "Order Packed": "Đóng gói",
    "Order Shipped": "Đang giao hàng",
    "Order Delivered": "Giao thành công",
    "Delivery Failed": "Giao thất bại",
    "Refund Completed": "Hoàn tiền",
    "Support Requested": "Yêu cầu hỗ trợ",
}

_TEXT = {
    "vi": {
        "needs_website": (
            "Báo cáo này là toàn tổ chức nên phần Cao cấp chưa so sánh được. "
            "Hãy tạo báo cáo cho một website cụ thể để xem Thực trạng hiện tại "
            "và Giải pháp; hệ thống không ghép dữ liệu của nhiều website."
        ),
        "missing_both": (
            "Chưa có quy trình chuẩn và chưa có dữ liệu sự kiện thực tế nên "
            "chưa so sánh được và chưa đề xuất giải pháp."
        ),
        "missing_standard": (
            "Chưa khai báo quy trình chuẩn nên chưa so sánh được với quy trình "
            "thực tế và chưa đề xuất giải pháp."
        ),
        "missing_events": (
            "Chưa có dữ liệu sự kiện thực tế nên chưa so sánh được với quy trình "
            "chuẩn và chưa đề xuất giải pháp."
        ),
        "no_issue": (
            "Chưa thấy khác biệt đáng kể giữa quy trình chuẩn và thực tế trong dữ liệu hiện có."
        ),
        "top_issue": "Vấn đề ưu tiên cao nhất: {title}. Đây là đánh giá bổ sung Cao cấp, không tính vào điểm TRS; khuyến nghị Cao cấp trong báo cáo được chấm BPS như các khuyến nghị khác.",
        "owner_unassigned": "Chưa phân công",
        "owner_configured": "Đã cấu hình trong quy trình chuẩn",
        "impact_none": "Chưa đủ dữ liệu chi phí/doanh thu để ước tính tác động bằng số.",
        "impact_assumption": (
            "Kịch bản giả định cải thiện {rate} theo bằng chứng hiện có; đây là "
            "ước tính để cân nhắc, không phải cam kết kết quả."
        ),
        "findings": (
            "Phát hiện dark pattern liên quan: {total} ({preliminary} chờ xác nhận "
            "— sơ bộ · {confirmed} đã xác nhận)"
        ),
    },
    "en": {
        "needs_website": (
            "This is an organization-wide report, so the Premium comparison cannot "
            "run yet. Generate a report for one website to see Current state and "
            "Solutions; data from multiple websites is not merged."
        ),
        "missing_both": (
            "No standard process and no actual event data are available yet, so "
            "no comparison or solution can be produced."
        ),
        "missing_standard": (
            "No standard process has been declared yet, so it cannot be compared "
            "with the actual process and no solution is proposed."
        ),
        "missing_events": (
            "No actual event data is available yet, so it cannot be compared with "
            "the standard process and no solution is proposed."
        ),
        "no_issue": (
            "No significant difference between the standard and actual process "
            "was found in the current data."
        ),
        "top_issue": "Highest-priority issue: {title}. This is the Premium supplementary assessment and is not included in the TRS score; Premium recommendations in this report carry BPS like other recommendations.",
        "owner_unassigned": "Unassigned",
        "owner_configured": "Configured in the standard process",
        "impact_none": "Not enough cost/revenue data to estimate the impact in numbers yet.",
        "impact_assumption": (
            "Scenario assuming a {rate} improvement on the current evidence; this "
            "is an estimate for consideration, not a guaranteed result."
        ),
        "findings": (
            "Related dark-pattern findings: {total} ({preliminary} awaiting review "
            "— preliminary · {confirmed} confirmed)"
        ),
    },
}

_METRIC_LABELS = {
    "vi": {
        "cases": "Đơn/phiên gốc",
        "events": "Sự kiện",
        "standard_steps": "Bước chuẩn",
        "actual_steps": "Bước thực tế",
        "skipped": "Đơn bỏ qua bước chuẩn",
        "unexpected": "Bước ngoài chuẩn",
        "backward_repeat": "Chuyển đổi ngược / lặp",
        "sla_breach": "Bước vượt SLA",
        "issues": "Vấn đề phát hiện",
        "average_order_value": "Giá trị đơn trung bình",
    },
    "en": {
        "cases": "Cases",
        "events": "Events",
        "standard_steps": "Standard steps",
        "actual_steps": "Actual steps",
        "skipped": "Cases skipping a standard step",
        "unexpected": "Steps outside the standard",
        "backward_repeat": "Backward / repeat transitions",
        "sla_breach": "Steps breaching SLA",
        "issues": "Issues found",
        "average_order_value": "Average order value",
    },
}

_ISSUE_TITLES = {
    "vi": {
        "skipped_standard_step": "Đơn bỏ qua bước chuẩn “{step}”",
        "unexpected_step": "Bước ngoài quy trình chuẩn: “{step}”",
        "backward_or_repeat": "Khách đi ngược hoặc lặp bước: {from} → {to}",
        "sla_breach": "Bước “{step}” vượt SLA chờ",
        "bottleneck": "Điểm nghẽn chờ lâu: {from} → {to}",
        "dark_pattern_drop": "Dark pattern trùng bước khách không tiếp tục: “{step}”",
        "dark_pattern_unmapped": "Dark pattern chưa gắn được bước quy trình",
        "generic": "Vấn đề quy trình cần rà soát",
    },
    "en": {
        "skipped_standard_step": "Cases skip the standard step “{step}”",
        "unexpected_step": "Step outside the standard process: “{step}”",
        "backward_or_repeat": "Customers go backward or repeat steps: {from} → {to}",
        "sla_breach": "Step “{step}” breaches the waiting SLA",
        "bottleneck": "Long-wait bottleneck: {from} → {to}",
        "dark_pattern_drop": "Dark pattern at the drop-off step: “{step}”",
        "dark_pattern_unmapped": "Dark pattern not mapped to a process step yet",
        "generic": "Process issue to review",
    },
}

_CAUSES = {
    "vi": {
        "standard_unrealistic": (
            "Quy trình chuẩn đặt kỳ vọng chưa thực tế so với cách khách/nhân viên thật sự vận hành."
        ),
        "standard_complex": (
            "Quy trình chuẩn quá nhiều bước hoặc rườm rà khiến khách/nhân viên bỏ qua."
        ),
        "execution_not_followed": (
            "Nhân viên hoặc hệ thống chưa thực hiện đúng quy trình chuẩn đã khai báo."
        ),
        "customer_backtracking": "Khách quay lại bước trước để kiểm tra/sửa thông tin.",
        "staff_rework": "Nhân viên phải làm lại bước trước do lỗi hoặc thiếu thông tin.",
        "dark_pattern_trust": (
            "Dark pattern tại bước này có thể làm khách mất niềm tin và dừng lại."
        ),
        "capacity_or_handoff": "Năng lực xử lý hoặc bàn giao giữa các bước chưa đủ, gây chờ lâu.",
        "unclear_information": (
            "Thông tin ở bước này chưa rõ khiến khách/nhân viên phải quay lại hoặc chờ xác nhận."
        ),
    },
    "en": {
        "standard_unrealistic": (
            "The standard process sets expectations that do not match how "
            "customers/staff actually operate."
        ),
        "standard_complex": (
            "The standard process has too many or overly convoluted steps, so "
            "customers/staff skip them."
        ),
        "execution_not_followed": (
            "Staff or the system are not following the declared standard process."
        ),
        "customer_backtracking": (
            "Customers go back to an earlier step to check or fix information."
        ),
        "staff_rework": "Staff must redo an earlier step because of errors or missing information.",
        "dark_pattern_trust": (
            "A dark pattern at this step may erode trust and make customers stop."
        ),
        "capacity_or_handoff": (
            "Processing capacity or the handoff between steps is insufficient, causing long waits."
        ),
        "unclear_information": (
            "Information at this step is unclear, forcing customers/staff to go "
            "back or wait for confirmation."
        ),
    },
}

_ACTIONS = {
    "vi": {
        "simplify_standard": "Đơn giản hóa quy trình chuẩn cho khớp thực tế vận hành.",
        "remove_or_merge_step": "Bỏ hoặc gộp bước này với bước kề bên.",
        "enforce_or_train": "Nhắc/đào tạo nhân viên thực hiện đúng bước và kiểm tra việc tuân thủ.",
        "fix_navigation": "Sửa điều hướng/luồng thao tác để khách không phải quay lại bước trước.",
        "automate_handoff": "Tự động hóa bàn giao giữa hai bước để giảm chờ.",
        "increase_capacity": "Tăng năng lực xử lý tại bước nghẽn (nhân sự hoặc hệ thống).",
        "remove_dark_pattern": (
            "Gỡ hoặc sửa dark pattern tại bước này rồi đo lại tỷ lệ không tiếp tục sau bước."
        ),
        "clarify_information": "Làm rõ thông tin/giá/phí tại bước này trước khi khách quyết định.",
        "review_step": "Rà soát lại bước này cùng người chịu trách nhiệm để xác nhận nguyên nhân.",
        "map_dark_pattern_step": (
            "Gắn phát hiện dark pattern vào đúng bước quy trình để đo tác động."
        ),
    },
    "en": {
        "simplify_standard": "Simplify the standard process to match real operations.",
        "remove_or_merge_step": "Remove this step or merge it with a neighbouring step.",
        "enforce_or_train": "Remind/train staff to perform the step and check compliance.",
        "fix_navigation": "Fix navigation/flow so customers do not need to go back.",
        "automate_handoff": "Automate the handoff between the two steps to cut waiting.",
        "increase_capacity": (
            "Increase processing capacity at the bottleneck step (staff or system)."
        ),
        "remove_dark_pattern": (
            "Remove or fix the dark pattern at this step, then re-measure the drop rate."
        ),
        "clarify_information": (
            "Clarify information/prices/fees at this step before customers decide."
        ),
        "review_step": "Review this step with its owner to confirm the cause.",
        "map_dark_pattern_step": (
            "Map the dark-pattern finding to the correct process step to measure impact."
        ),
    },
}

_MEASURES = {
    "vi": {
        "skipped_standard_step": (
            "Sau khi sửa, đo lại tỷ lệ đơn bỏ qua bước này, tỷ lệ hoàn tất đơn và "
            "doanh thu trên mỗi đơn trong cùng kỳ so sánh."
        ),
        "unexpected_step": (
            "Sau khi sửa, đo lại số và tỷ lệ đơn đi qua bước ngoài chuẩn này cùng "
            "tỷ lệ hoàn tất đơn."
        ),
        "backward_or_repeat": (
            "Sau khi sửa, đo lại số lần đi ngược/lặp bước này và thời gian hoàn tất đơn trung vị."
        ),
        "sla_breach": (
            "Sau khi sửa, đo lại thời gian chờ trung vị vào bước so với SLA và tỷ lệ đơn vượt SLA."
        ),
        "bottleneck": (
            "Sau khi sửa, đo lại thời gian chờ trung vị và tỷ trọng trong tổng "
            "thời gian chờ của chuyển đổi này, cùng tỷ lệ không tiếp tục sau "
            "bước."
        ),
        "dark_pattern_drop": (
            "Sau khi gỡ/sửa dark pattern và xác nhận hoặc bác bỏ phát hiện, đo "
            "lại tỷ lệ không tiếp tục sau bước, tỷ lệ chuyển đổi và doanh thu giữ "
            "lại."
        ),
        "dark_pattern_unmapped": (
            "Sau khi gắn phát hiện vào đúng bước, đo lại tỷ lệ không tiếp tục sau "
            "bước đó và số phát hiện chưa gắn được bước."
        ),
        "generic": (
            "Sau khi sửa, đo lại chỉ số bằng chứng của vấn đề này và tỷ lệ hoàn "
            "tất đơn trong cùng kỳ so sánh."
        ),
    },
    "en": {
        "skipped_standard_step": (
            "After the fix, re-measure the share of cases skipping this step, the "
            "case completion rate and revenue per case over a comparable period."
        ),
        "unexpected_step": (
            "After the fix, re-measure how many and what share of cases pass "
            "through this non-standard step, plus the case completion rate."
        ),
        "backward_or_repeat": (
            "After the fix, re-measure the number of backward/repeat transitions "
            "here and the median case completion time."
        ),
        "sla_breach": (
            "After the fix, re-measure the median wait into the step against the "
            "SLA and the share of cases breaching the SLA."
        ),
        "bottleneck": (
            "After the fix, re-measure this transition’s median wait and share of "
            "total waiting time, plus the drop rate after the step."
        ),
        "dark_pattern_drop": (
            "After removing/fixing the dark pattern and confirming or dismissing "
            "the finding, re-measure the drop rate after the step, conversion "
            "rate and retained revenue."
        ),
        "dark_pattern_unmapped": (
            "After mapping the finding to the correct step, re-measure the drop "
            "rate after that step and the number of unmapped findings."
        ),
        "generic": (
            "After the fix, re-measure this issue’s evidence metrics and the case "
            "completion rate over a comparable period."
        ),
    },
}

_EVIDENCE_LABELS = {
    "vi": {
        "affected_cases": "Số đơn bị ảnh hưởng",
        "denominator_cases": "Tổng số đơn xét",
        "affected_rate": "Tỷ lệ đơn bị ảnh hưởng",
        "event_count": "Số sự kiện",
        "transition_count": "Số lần chuyển đổi",
        "median_wait_seconds": "Chờ trung vị",
        "total_wait_seconds": "Tổng thời gian chờ",
        "share_of_total_wait": "Tỷ trọng trong tổng chờ",
        "sla_minutes": "SLA khai báo",
        "median_wait_minutes": "Chờ trung vị",
        "breach_cases": "Số đơn vượt SLA",
        "breach_rate": "Tỷ lệ vượt SLA",
        "cases_reached": "Đơn tới bước",
        "cases_dropped_after": "Số hồ sơ không tiếp tục sau bước",
        "drop_rate_after": "Tỷ lệ không tiếp tục sau bước",
        "revenue_at_risk_estimate": "Doanh thu có thể mất (ước tính)",
        "average_order_value": "Giá trị đơn trung bình",
        "finding_count": "Số phát hiện dark pattern",
    },
    "en": {
        "affected_cases": "Affected cases",
        "denominator_cases": "Cases considered",
        "affected_rate": "Share of cases affected",
        "event_count": "Events",
        "transition_count": "Transition count",
        "median_wait_seconds": "Median wait",
        "total_wait_seconds": "Total waiting time",
        "share_of_total_wait": "Share of total wait",
        "sla_minutes": "Declared SLA",
        "median_wait_minutes": "Median wait",
        "breach_cases": "Cases breaching SLA",
        "breach_rate": "SLA breach rate",
        "cases_reached": "Cases reaching step",
        "cases_dropped_after": "Cases not continuing after step",
        "drop_rate_after": "Rate not continuing after step",
        "revenue_at_risk_estimate": "Revenue at risk (estimate)",
        "average_order_value": "Average order value",
        "finding_count": "Dark-pattern findings",
    },
}

_IMPACT_LABELS = {
    "vi": {
        "estimated_saved_seconds": "Thời gian chờ có thể tiết kiệm",
        "estimated_cost_saved": "Chi phí có thể tiết kiệm",
        "estimated_recovered_cases": "Đơn có thể giữ lại",
        "estimated_recovered_revenue": "Doanh thu có thể giữ lại",
    },
    "en": {
        "estimated_saved_seconds": "Waiting time that could be saved",
        "estimated_cost_saved": "Cost that could be saved",
        "estimated_recovered_cases": "Cases that could be retained",
        "estimated_recovered_revenue": "Revenue that could be retained",
    },
}

_PRIORITY_LABELS = {
    "vi": {"critical": "Rất cao", "high": "Cao", "medium": "Trung bình", "low": "Thấp"},
    "en": {"critical": "Critical", "high": "High", "medium": "Medium", "low": "Low"},
}

_EVIDENCE_ORDER = [
    "affected_cases",
    "denominator_cases",
    "affected_rate",
    "cases_reached",
    "cases_dropped_after",
    "drop_rate_after",
    "event_count",
    "transition_count",
    "median_wait_seconds",
    "median_wait_minutes",
    "sla_minutes",
    "breach_cases",
    "breach_rate",
    "total_wait_seconds",
    "share_of_total_wait",
    "finding_count",
    "average_order_value",
    "revenue_at_risk_estimate",
]
_RATE_KEYS = {"affected_rate", "drop_rate_after", "breach_rate", "share_of_total_wait"}
_MONEY_KEYS = {"average_order_value", "revenue_at_risk_estimate"}


def activity_label(activity: object, language: str) -> str:
    text = str(activity or "—")
    return ACTIVITY_VI.get(text, text) if language == "vi" else text


def format_percent(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.1f}".rstrip("0").rstrip(".") + "%"


def format_money(value: float | int | None, language: str) -> str:
    if value is None:
        return "—"
    rounded = round(float(value))
    if language == "vi":
        return f"{rounded:,}".replace(",", ".") + " ₫"
    return f"{rounded:,} VND"


def format_duration(seconds: float | int | None, language: str) -> str:
    if seconds is None:
        return "—"
    total = round(abs(float(seconds)))
    units = (
        {"day": "ngày", "hour": "giờ", "minute": "phút", "second": "giây"}
        if language == "vi"
        else {"day": "d", "hour": "h", "minute": "min", "second": "s"}
    )
    if total < 60:
        return f"{total} {units['second']}"
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        return (
            f"{days} {units['day']} {hours} {units['hour']}" if hours else f"{days} {units['day']}"
        )
    if hours:
        return (
            f"{hours} {units['hour']} {minutes} {units['minute']}"
            if minutes
            else f"{hours} {units['hour']}"
        )
    return (
        f"{minutes} {units['minute']} {secs} {units['second']}"
        if secs
        else f"{minutes} {units['minute']}"
    )


def _issue_title(issue: dict, language: str) -> str:
    template = _ISSUE_TITLES[language].get(
        str(issue.get("type")), _ISSUE_TITLES[language]["generic"]
    )
    return (
        template.replace("{step}", activity_label(issue.get("activity"), language))
        .replace("{from}", activity_label(issue.get("from_activity"), language))
        .replace("{to}", activity_label(issue.get("to_activity"), language))
    )


def _evidence_rows(issue: dict, language: str) -> list[dict]:
    evidence = issue.get("evidence") if isinstance(issue.get("evidence"), dict) else {}
    rows: list[dict] = []
    for key in _EVIDENCE_ORDER:
        if key == "median_wait_minutes" and evidence.get("median_wait_seconds") is not None:
            continue
        value = evidence.get(key)
        if value is None or key not in _EVIDENCE_LABELS[language]:
            continue
        if key in _RATE_KEYS:
            formatted = format_percent(float(value))
        elif key in _MONEY_KEYS:
            formatted = format_money(float(value), language)
        elif key in {"median_wait_seconds", "total_wait_seconds"}:
            formatted = format_duration(float(value), language)
        elif key in {"median_wait_minutes", "sla_minutes"}:
            formatted = format_duration(float(value) * 60, language)
        else:
            formatted = str(round(float(value)))
        rows.append({"key": key, "label": _EVIDENCE_LABELS[language][key], "value": formatted})
    return rows


def _impact_rows(issue: dict, language: str) -> list[dict]:
    impact = (
        issue.get("predicted_impact") if isinstance(issue.get("predicted_impact"), dict) else {}
    )
    rows: list[dict] = []
    for key, label in _IMPACT_LABELS[language].items():
        value = impact.get(key)
        if value is None:
            continue
        if key == "estimated_saved_seconds":
            formatted = format_duration(float(value), language)
        elif key == "estimated_recovered_cases":
            formatted = f"{float(value):.1f}".rstrip("0").rstrip(".")
        else:
            formatted = format_money(float(value), language)
        rows.append({"key": key, "label": label, "value": formatted})
    return rows


def _presentation(
    status: str,
    comparison: dict | None,
    owners: dict[str, dict],
    language: str,
) -> dict:
    text = _TEXT[language]
    if status != "ready" or comparison is None:
        return {
            "conclusion": text[status],
            "status_text": text[status],
            "metrics": [],
            "issues": [],
        }
    summary = comparison.get("summary") or {}
    labels = _METRIC_LABELS[language]
    metrics = [
        {"key": "cases", "label": labels["cases"], "value": str(comparison.get("case_count", 0))},
        {
            "key": "events",
            "label": labels["events"],
            "value": str(comparison.get("event_count", 0)),
        },
        {
            "key": "standard_steps",
            "label": labels["standard_steps"],
            "value": str(summary.get("standard_step_count", 0)),
        },
        {
            "key": "actual_steps",
            "label": labels["actual_steps"],
            "value": str(summary.get("actual_step_count", 0)),
        },
        {
            "key": "skipped",
            "label": labels["skipped"],
            "value": (
                f"{summary.get('skipped_standard_cases', 0)} "
                f"({format_percent(summary.get('skipped_standard_rate'))})"
            ),
        },
        {
            "key": "unexpected",
            "label": labels["unexpected"],
            "value": str(summary.get("unexpected_step_count", 0)),
        },
        {
            "key": "backward_repeat",
            "label": labels["backward_repeat"],
            "value": (
                f"{summary.get('backward_transition_count', 0)} / "
                f"{summary.get('repeat_transition_count', 0)}"
            ),
        },
        {
            "key": "sla_breach",
            "label": labels["sla_breach"],
            "value": str(summary.get("sla_breach_step_count", 0)),
        },
        {
            "key": "issues",
            "label": labels["issues"],
            "value": str(summary.get("issue_count", 0)),
        },
    ]
    if comparison.get("average_order_value") is not None:
        metrics.append(
            {
                "key": "average_order_value",
                "label": labels["average_order_value"],
                "value": format_money(comparison["average_order_value"], language),
            }
        )

    issues: list[dict] = []
    for issue in comparison.get("issues") or []:
        owner_id = issue.get("owner_user_id")
        owner = owners.get(str(owner_id)) if owner_id else None
        evidence_rows = _evidence_rows(issue, language)
        impact_rows = _impact_rows(issue, language)
        impact = issue.get("predicted_impact") or {}
        rate = impact.get("scenario_reduction_rate")
        finding_count = int(issue.get("finding_count") or 0)
        issues.append(
            {
                "id": issue.get("id"),
                "type": issue.get("type"),
                "title": _issue_title(issue, language),
                "severity": issue.get("severity"),
                "priority_label": _PRIORITY_LABELS[language].get(
                    str(issue.get("priority_label")), str(issue.get("priority_label") or "—")
                ),
                "priority_score": issue.get("priority_score"),
                "evidence_rows": evidence_rows,
                "evidence_text": "; ".join(
                    f"{row['label']}: {row['value']}" for row in evidence_rows
                ),
                "causes": [
                    _CAUSES[language][code]
                    for code in issue.get("possible_causes") or []
                    if code in _CAUSES[language]
                ],
                "actions": [
                    _ACTIONS[language][code]
                    for code in issue.get("recommended_actions") or []
                    if code in _ACTIONS[language]
                ],
                "impact_rows": impact_rows,
                "impact_text": (
                    "; ".join(f"{row['label']}: {row['value']}" for row in impact_rows)
                    if impact_rows
                    else text["impact_none"]
                ),
                "impact_assumption": text["impact_assumption"].format(
                    rate=format_percent(float(rate)) if rate is not None else "20%"
                ),
                "owner_name": (
                    (owner or {}).get("name")
                    or (owner or {}).get("email")
                    or (text["owner_configured"] if owner_id else text["owner_unassigned"])
                ),
                "owner_email": (owner or {}).get("email"),
                "measure": _MEASURES[language].get(
                    str(issue.get("type")), _MEASURES[language]["generic"]
                ),
                "findings_text": (
                    text["findings"].format(
                        total=finding_count,
                        preliminary=int(issue.get("preliminary_finding_count") or 0),
                        confirmed=int(issue.get("confirmed_finding_count") or 0),
                    )
                    if finding_count
                    else None
                ),
            }
        )
    conclusion = text["top_issue"].format(title=issues[0]["title"]) if issues else text["no_issue"]
    return {
        "conclusion": conclusion,
        "status_text": conclusion,
        "metrics": metrics,
        "issues": issues,
    }


async def _owner_directory(
    db: AsyncSession, organization_id: uuid.UUID, comparison: dict | None
) -> dict[str, dict]:
    if not comparison:
        return {}
    owner_ids: set[uuid.UUID] = set()
    for row in [*(comparison.get("standard_steps") or []), *(comparison.get("issues") or [])]:
        raw = row.get("owner_user_id") if isinstance(row, dict) else None
        if not raw:
            continue
        try:
            owner_ids.add(uuid.UUID(str(raw)))
        except ValueError:
            continue
    if not owner_ids:
        return {}
    rows = (
        (
            await db.execute(
                select(User)
                .join(OrganizationMember, OrganizationMember.user_id == User.id)
                .where(
                    OrganizationMember.organization_id == organization_id,
                    User.id.in_(owner_ids),
                )
            )
        )
        .scalars()
        .all()
    )
    return {str(user.id): {"name": user.name, "email": user.email} for user in rows}


async def build_snapshot_section(
    db: AsyncSession,
    organization_id: uuid.UUID,
    website: Website | None,
    generated_at: datetime,
) -> dict | None:
    """Return the Premium section to store, or None when the plan
    does not have Premium activated at generation time."""
    if not await process_premium_service.premium_enabled(db, organization_id):
        return None

    comparison: dict | None = None
    if website is None:
        status = "needs_website"
    else:
        comparison = await process_premium_service.process_comparison(
            db, organization_id, website.id
        )
        has_standard = bool(comparison.get("has_standard_process"))
        has_events = bool(comparison.get("has_event_data"))
        if has_standard and has_events:
            status = "ready"
        elif not has_standard and not has_events:
            status = "missing_both"
        elif not has_standard:
            status = "missing_standard"
        else:
            status = "missing_events"

    owners = await _owner_directory(db, organization_id, comparison)
    return {
        "version": 1,
        "premium_enabled_at_generation": True,
        "status": status,
        "generated_at": generated_at.isoformat(),
        "website": (
            {"id": str(website.id), "name": website.name, "url": website.url}
            if website is not None
            else None
        ),
        "comparison": comparison,
        "owners": owners,
        "presentation": {
            language: _presentation(status, comparison, owners, language)
            for language in ("vi", "en")
        },
    }


def summary_values(section: dict | None) -> dict:
    if not section:
        return {}
    comparison = section.get("comparison") or {}
    summary = comparison.get("summary") or {}
    return {
        "premium_status": section.get("status"),
        "premium_issue_count": summary.get("issue_count"),
        "premium_case_count": comparison.get("case_count"),
        "premium_event_count": comparison.get("event_count"),
    }


def status_label(status: object, language: str) -> str:
    labels = {
        "vi": {
            "ready": "Đã so sánh quy trình chuẩn và thực tế",
            "needs_website": "Cần chọn một website",
            "missing_standard": "Thiếu quy trình chuẩn",
            "missing_events": "Thiếu dữ liệu sự kiện",
            "missing_both": "Thiếu quy trình chuẩn và dữ liệu sự kiện",
        },
        "en": {
            "ready": "Standard and actual processes compared",
            "needs_website": "A website must be selected",
            "missing_standard": "Standard process missing",
            "missing_events": "Event data missing",
            "missing_both": "Standard process and event data missing",
        },
    }
    lang = language if language in labels else "vi"
    return labels[lang].get(str(status), str(status or "—"))


def csv_rows(section: dict | None, audience: str, language: str) -> list[list[object]]:
    """Real Premium rows for the metric/value CSV exports.

    Management gets conclusion, key metrics and priority
    issues/solutions.  Staff additionally gets standard/actual steps,
    transitions, evidence, causes and re-measure plans.
    """
    if not isinstance(section, dict):
        return []
    lang = language if language in ("vi", "en") else "vi"
    presentation = (section.get("presentation") or {}).get(lang) or {}
    comparison = section.get("comparison") or {}
    owners = section.get("owners") or {}
    rows: list[list[object]] = [
        ["premium_status", status_label(section.get("status"), lang)],
        ["premium_conclusion", presentation.get("conclusion")],
    ]
    for metric in presentation.get("metrics") or []:
        rows.append([f"premium_metric_{metric.get('key')}", metric.get("value")])

    issues = presentation.get("issues") or []
    visible_issues = issues if audience == "staff" else issues[:5]
    for index, issue in enumerate(visible_issues, 1):
        prefix = f"premium_issue_{index}"
        rows.append([prefix, issue.get("title")])
        rows.append([f"{prefix}_priority", issue.get("priority_label")])
        rows.append([f"{prefix}_solution", " ".join(issue.get("actions") or [])])
        rows.append([f"{prefix}_predicted_impact", issue.get("impact_text")])
        rows.append([f"{prefix}_impact_assumption", issue.get("impact_assumption")])
        rows.append([f"{prefix}_owner", issue.get("owner_name")])
        if audience == "staff":
            rows.append([f"{prefix}_evidence", issue.get("evidence_text")])
            rows.append([f"{prefix}_possible_causes", " ".join(issue.get("causes") or [])])
            rows.append([f"{prefix}_measure", issue.get("measure")])
            if issue.get("findings_text"):
                rows.append([f"{prefix}_findings", issue["findings_text"]])

    if audience == "staff" and comparison:
        for step in comparison.get("standard_steps") or []:
            owner_id = step.get("owner_user_id")
            owner = owners.get(str(owner_id)) if owner_id else None
            owner_name = (
                (owner or {}).get("name")
                or (owner or {}).get("email")
                or (
                    _TEXT[lang]["owner_configured"] if owner_id else _TEXT[lang]["owner_unassigned"]
                )
            )
            sla = (
                format_duration(float(step["sla_minutes"]) * 60, lang)
                if step.get("sla_minutes") is not None
                else "—"
            )
            cost = (
                format_money(step["cost_per_case"], lang)
                if step.get("cost_per_case") is not None
                else "—"
            )
            rows.append(
                [
                    "premium_standard_step",
                    f"{activity_label(step.get('activity'), lang)} | SLA {sla} | "
                    f"{cost} | {owner_name}",
                ]
            )
        for step in comparison.get("actual_steps") or []:
            rows.append(
                [
                    "premium_actual_step",
                    f"{activity_label(step.get('activity'), lang)} | "
                    f"{step.get('cases_reached')} | "
                    f"{step.get('cases_dropped_after')} "
                    f"({format_percent(step.get('drop_rate_after'))}) | "
                    f"{format_duration(step.get('median_wait_into_seconds'), lang)}",
                ]
            )
        for transition in comparison.get("transitions") or []:
            rows.append(
                [
                    "premium_transition",
                    f"{activity_label(transition.get('from_activity'), lang)} -> "
                    f"{activity_label(transition.get('to_activity'), lang)} | "
                    f"{transition.get('count')} | "
                    f"{format_duration(transition.get('median_wait_seconds'), lang)} | "
                    f"{format_percent(transition.get('share_of_total_wait'))}",
                ]
            )
    return rows
