"""PDF export for stored reports.

Builds a real PDF from a stored report snapshot (``app.models.reports.Report``)
with reportlab platypus — the same real data the JSON/CSV exports use, never
invented numbers. One section per report type; a section with no data prints
"No data" instead of failing or fabricating content. No charts: only tables
and values that exist in the snapshot.

Fonts: reportlab's built-in Helvetica has no Vietnamese glyphs, so this module
registers DejaVu Sans (regular + bold) when the TTF files exist on the system
(they do on Debian/Ubuntu and in the Docker image — see ``Backend/Dockerfile``,
which installs ``fonts-dejavu-core``). When no DejaVu font is found it falls
back to Helvetica and documents that in the PDF footer note; ASCII content
is unaffected, non-ASCII text may render as missing glyphs in that case.
"""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.models.reports import Report, ReportType
from app.services import premium_report_service, report_assessment
from app.services.recommendation_service import FINDING_TITLE_VI

# Detail tables are capped so a report with thousands of rows stays a
# readable document; the full table is always in the JSON/CSV export.
MAX_ROWS = 100
MAX_CELL_CHARS = 120

_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
]
_FONT_BOLD_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
]

_FONT = "TC"
_FONT_BOLD = "TC-Bold"
_FONT_READY = False


def _register_fonts() -> bool:
    """Register DejaVu Sans if present; return False (Helvetica
    fallback) when it is not installed."""
    global _FONT_READY
    if _FONT_READY:
        return True
    regular = next((p for p in _FONT_CANDIDATES if _font_exists(p)), None)
    bold = next((p for p in _FONT_BOLD_CANDIDATES if _font_exists(p)), None)
    if regular is None:
        return False
    try:
        pdfmetrics.registerFont(TTFont(_FONT, regular))
        if bold is not None:
            pdfmetrics.registerFont(TTFont(_FONT_BOLD, bold))
        else:
            pdfmetrics.registerFont(TTFont(_FONT_BOLD, regular))
        _FONT_READY = True
        return True
    except Exception:
        return False


def _font_exists(path: str) -> bool:
    try:
        with open(path, "rb"):
            return True
    except OSError:
        return False


def _fmt(value: object) -> str:
    """Render a JSON value as plain text for the PDF."""
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, float):
        return f"{value:.2f}".rstrip("0").rstrip(".")
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _short(value: object, limit: int = MAX_CELL_CHARS) -> str:
    text = _fmt(value)
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def _esc(value: object) -> str:
    return escape(_fmt(value))


# Batch 26.17: the PDF speaks one language end to end. Before this,
# a Vietnamese report opened with English metadata, methodology and
# raw summary keys, and only the narrative was Vietnamese — the
# "half-and-half" feel Alan flagged. Labels live here (not imported
# from report_service) so the exporter stays self-contained.
_LABELS: dict[str, dict[str, str]] = {
    "vi": {
        "snapshot_note": (
            "Bản lưu từ dữ liệu thật của TrustCheckout; "
            "số liệu không thay đổi khi dữ liệu sau đó thay đổi."
        ),
        "organization": "Tổ chức",
        "website": "Website",
        "org_wide": "Toàn tổ chức",
        "generated_at": "Tạo lúc",
        "period": "Kỳ dữ liệu",
        "core": "Kết luận cốt lõi",
        "ai": "Diễn giải bởi AI từ dữ liệu trong báo cáo",
        "rule_based": "Diễn giải tự động từ dữ liệu trong báo cáo",
        "actions": "Việc cần làm trước",
        "do": "Việc cần làm",
        "expected": "Kỳ vọng",
        "issues_causes": "Vấn đề và nguyên nhân",
        "severity": "Mức độ",
        "issue": "Vấn đề",
        "cause": "Nguyên nhân / bằng chứng",
        "key_metrics": "Chỉ số chính",
        "progress": "Tiến triển so với báo cáo trước",
        "evidence": "Bằng chứng chi tiết",
        "methodology": "Phương pháp và hạn chế",
        "no_data": "Chưa có dữ liệu.",
        "no_previous": "Chưa có báo cáo tổng hợp trước đó để so sánh.",
        "audit": "Kiểm toán website",
        "findings": "Phát hiện dark pattern",
        "journey": "Hành trình khách hàng",
        "mining": "Khai phá quy trình",
        "risk": "Đánh giá rủi ro",
        "recommendations": "Khuyến nghị",
        "risk_trend": "Xu hướng rủi ro",
        "executive": "Tóm tắt điều hành",
        "unified": "Báo cáo tổng hợp",
        "trs": "Điểm rủi ro TRS",
        "trs_band": "Mức rủi ro",
        "total_findings": "Phát hiện ghi nhận",
        "confirmed_findings": "Phát hiện đã xác nhận",
        "total_sessions": "Tổng phiên",
        "overall_conversion": "Tỉ lệ hoàn tất đơn",
        "top_abandonment": "Bước khách không tiếp tục nhiều nhất",
        "fitness": "Độ phù hợp quy trình",
        "total_recommendations": "Tổng khuyến nghị",
        "open_recommendations": "Khuyến nghị đang mở",
        "metric": "Chỉ số",
        "previous": "Trước đó",
        "current": "Hiện tại",
        "change": "Thay đổi",
        "total_jobs": "Tổng job kiểm toán",
        "pages_collected": "Trang đã quét",
        "pages_failed": "Trang lỗi",
        "evidence_files": "Tệp bằng chứng",
        "status": "Trạng thái",
        "start_url": "URL bắt đầu",
        "pages": "Trang",
        "failed": "Lỗi",
        "mode": "Chế độ",
        "created": "Tạo lúc",
        "by_category": "Theo nhóm",
        "by_severity": "Theo mức độ",
        "by_status": "Theo trạng thái",
        "rule": "Quy tắc",
        "category": "Nhóm",
        "confidence": "Độ tin cậy",
        "page_url": "URL trang",
        "completed_sessions": "Phiên hoàn thành",
        "total_events": "Tổng sự kiện",
        "total_cases": "Tổng case",
        "step": "Bước",
        "activity": "Hoạt động",
        "sessions": "Phiên",
        "conv_prev": "Chuyển đổi từ bước trước",
        "conv_overall": "Chuyển đổi tổng thể",
        "dropoff": "Không tiếp tục",
        "total_traces": "Tổng trace",
        "total_transitions": "Tổng chuyển đổi",
        "conforming": "Case đúng luồng chuẩn",
        "non_conforming": "Case lệch luồng chuẩn",
        "slowest": "Chuyển đổi chậm nhất",
        "from": "Từ",
        "to": "Đến",
        "count": "Số lần",
        "latest_score": "Điểm mới nhất",
        "latest_band": "Mức mới nhất",
        "formula": "Công thức",
        "computed_at": "Tính lúc",
        "score": "Điểm",
        "band": "Mức",
        "title": "Tiêu đề",
        "source": "Nguồn",
        "priority": "Ưu tiên",
        "open": "Đang mở",
        "first_score": "Điểm đầu tiên",
        "needs_website": "Phần này cần báo cáo cho một website cụ thể.",
        "data_source": "Nguồn dữ liệu: bản lưu TrustCheckout — cùng dữ liệu với bản xuất JSON/CSV.",
        "management": "Báo cáo quản lý",
        "staff": "Báo cáo nhân viên",
        "verdict": "Kết luận",
        "problems": "Vấn đề cần giải quyết",
        "steps": "Cách giải quyết từng bước",
        "good": "Tốt",
        "watch": "Cần chú ý",
        "bad": "Chưa tốt",
        "no_data_verdict": "Chưa đủ dữ liệu",
        "sequence": "Chuỗi hoạt động",
        "traces": "Số chuỗi",
        "percentage": "Tỷ lệ",
        "premium_title": "Cao cấp — Thực trạng hiện tại và Giải pháp",
        "premium_current": "Thực trạng hiện tại",
        "premium_solutions": "Giải pháp",
        "premium_conclusion": "Kết luận",
        "premium_priority_issues": "Vấn đề ưu tiên và giải pháp",
        "premium_solution": "Giải pháp",
        "premium_impact": "Tác động dự kiến theo kịch bản",
        "premium_owner": "Người phụ trách",
        "premium_standard": "Quy trình chuẩn",
        "premium_actual": "Quy trình thực tế",
        "premium_transitions": "Chuyển bước thực tế",
        "premium_evidence": "Bằng chứng",
        "premium_causes": "Nguyên nhân khả thi (giả thuyết)",
        "premium_measure": "Cách đo lại",
        "premium_sla": "SLA chờ",
        "premium_cost": "Chi phí mỗi hồ sơ",
        "premium_reached": "Hồ sơ tới bước",
        "premium_not_continue": "Không tiếp tục sau bước",
        "premium_rate_not_continue": "Tỷ lệ không tiếp tục",
        "premium_median_wait": "Chờ trung vị",
        "premium_share_wait": "Tỷ trọng tổng chờ",
        "premium_flags": "Đặc điểm",
        "premium_flag_standard": "Đúng chuẩn",
        "premium_flag_backward": "Đi ngược",
        "premium_flag_repeat": "Lặp bước",
        "premium_flag_outside": "Ngoài chuẩn",
        "premium_status": "Trạng thái phần Cao cấp",
        "premium_issue_count": "Vấn đề Cao cấp phát hiện",
        "premium_case_count": "Đơn/phiên gốc trong phần Cao cấp",
        "premium_event_count": "Sự kiện trong phần Cao cấp",
        "premium_status_ready": "Đã so sánh quy trình chuẩn và thực tế",
        "premium_status_needs_website": "Cần chọn một website",
        "premium_status_missing_standard": "Thiếu quy trình chuẩn",
        "premium_status_missing_events": "Thiếu dữ liệu sự kiện",
        "premium_status_missing_both": "Thiếu quy trình chuẩn và dữ liệu sự kiện",
    },
    "en": {
        "snapshot_note": (
            "Stored snapshot from real TrustCheckout data; "
            "values do not change when later data changes."
        ),
        "organization": "Organization",
        "website": "Website",
        "org_wide": "Org-wide",
        "generated_at": "Generated at",
        "period": "Data period",
        "core": "Core conclusion",
        "ai": "AI interpretation grounded in this report's data",
        "rule_based": "Automatic interpretation from this report's data",
        "actions": "Do first",
        "do": "Action",
        "expected": "Expected",
        "issues_causes": "Issues and causes",
        "severity": "Severity",
        "issue": "Issue",
        "cause": "Cause / evidence",
        "key_metrics": "Key metrics",
        "progress": "Progress vs previous report",
        "evidence": "Detailed evidence",
        "methodology": "Methodology and limitations",
        "no_data": "No data yet.",
        "no_previous": "No previous unified report to compare with.",
        "audit": "Website audit",
        "findings": "Dark-pattern findings",
        "journey": "Customer journey",
        "mining": "Process mining",
        "risk": "Risk assessment",
        "recommendations": "Recommendations",
        "risk_trend": "Risk trend",
        "executive": "Executive summary",
        "unified": "Unified Report",
        "trs": "TRS risk score",
        "trs_band": "Risk band",
        "total_findings": "Recorded findings",
        "confirmed_findings": "Confirmed findings",
        "total_sessions": "Total sessions",
        "overall_conversion": "Order completion rate",
        "top_abandonment": "Largest drop-off step",
        "fitness": "Process fitness",
        "total_recommendations": "Total recommendations",
        "open_recommendations": "Open recommendations",
        "metric": "Metric",
        "previous": "Previous",
        "current": "Current",
        "change": "Change",
        "total_jobs": "Audit jobs",
        "pages_collected": "Pages collected",
        "pages_failed": "Pages failed",
        "evidence_files": "Evidence files",
        "status": "Status",
        "start_url": "Start URL",
        "pages": "Pages",
        "failed": "Failed",
        "mode": "Mode",
        "created": "Created",
        "by_category": "By category",
        "by_severity": "By severity",
        "by_status": "By status",
        "rule": "Rule",
        "category": "Category",
        "confidence": "Confidence",
        "page_url": "Page URL",
        "completed_sessions": "Completed sessions",
        "total_events": "Total events",
        "total_cases": "Total cases",
        "step": "Step",
        "activity": "Activity",
        "sessions": "Sessions",
        "conv_prev": "Conv. from prev.",
        "conv_overall": "Overall conv.",
        "dropoff": "Drop-off",
        "total_traces": "Total traces",
        "total_transitions": "Total transitions",
        "conforming": "Conforming cases",
        "non_conforming": "Non-conforming cases",
        "slowest": "Slowest transition",
        "from": "From",
        "to": "To",
        "count": "Count",
        "latest_score": "Latest score",
        "latest_band": "Latest band",
        "formula": "Formula",
        "computed_at": "Computed at",
        "score": "Score",
        "band": "Band",
        "title": "Title",
        "source": "Source",
        "priority": "Priority",
        "open": "Open",
        "first_score": "First score",
        "needs_website": "This section needs a report for a specific website.",
        "data_source": "Data source: stored TrustCheckout snapshot — the same data as the"
        "JSON/CSV exports.",
        "management": "Management report",
        "staff": "Staff report",
        "verdict": "Verdict",
        "problems": "Problems to solve",
        "steps": "Step-by-step fixes",
        "good": "Good",
        "watch": "Watch",
        "bad": "Needs work",
        "no_data_verdict": "Not enough data",
        "sequence": "Activity sequence",
        "traces": "Traces",
        "percentage": "Percentage",
        "premium_title": "Premium — Current state and Solutions",
        "premium_current": "Current state",
        "premium_solutions": "Solutions",
        "premium_conclusion": "Conclusion",
        "premium_priority_issues": "Priority issues and solutions",
        "premium_solution": "Solution",
        "premium_impact": "Scenario-based predicted impact",
        "premium_owner": "Owner",
        "premium_standard": "Standard process",
        "premium_actual": "Actual process",
        "premium_transitions": "Actual transitions",
        "premium_evidence": "Evidence",
        "premium_causes": "Possible causes (hypotheses)",
        "premium_measure": "How to re-measure",
        "premium_sla": "Waiting SLA",
        "premium_cost": "Cost per case",
        "premium_reached": "Cases reaching step",
        "premium_not_continue": "Not continuing after step",
        "premium_rate_not_continue": "Rate not continuing",
        "premium_median_wait": "Median wait",
        "premium_share_wait": "Share of total wait",
        "premium_flags": "Characteristics",
        "premium_flag_standard": "Standard",
        "premium_flag_backward": "Backward",
        "premium_flag_repeat": "Repeat",
        "premium_flag_outside": "Outside standard",
        "premium_status": "Premium section status",
        "premium_issue_count": "Premium issues found",
        "premium_case_count": "Premium cases",
        "premium_event_count": "Premium events",
        "premium_status_ready": "Standard and actual processes compared",
        "premium_status_needs_website": "A website must be selected",
        "premium_status_missing_standard": "Standard process missing",
        "premium_status_missing_events": "Event data missing",
        "premium_status_missing_both": "Standard process and event data missing",
    },
}

_ENUM_LABELS: dict[str, dict[str, dict[str, str]]] = {
    "vi": {
        "band": {"low": "Thấp", "medium": "Trung bình", "high": "Cao", "critical": "Rất cao"},
        "severity": {"low": "Thấp", "medium": "Trung bình", "high": "Cao"},
        "category": {
            "sneaking": "Lén lút",
            "urgency": "Gấp gáp",
            "scarcity": "Khan hiếm",
            "misdirection": "Đánh lạc hướng",
            "social_proof": "Bằng chứng xã hội",
            "forced_action": "Ép buộc hành động",
            "obstruction": "Cản trở",
            "hidden_costs": "Chi phí ẩn",
            "preselection": "Chọn trước",
        },
        "status": {
            "unreviewed": "Chưa xem xét",
            "confirmed": "Đã xác nhận",
            "dismissed": "Đã bác bỏ",
            "false_positive": "Báo sai",
            "generated": "Đã tạo",
            "computed": "Đã tính",
            "draft": "Chờ xử lý",
            "approved": "Đã duyệt",
            "in_progress": "Đang làm",
            "completed": "Hoàn thành",
            "rejected": "Đã từ chối",
            "cancelled": "Đã huỷ",
            "queued": "Đang chờ",
            "running": "Đang chạy",
            "failed": "Thất bại",
            "partial": "Một phần",
        },
        "priority": {"low": "Thấp", "medium": "Trung bình", "high": "Cao", "critical": "Rất cao"},
        "mode": {
            "browser": "Trình duyệt",
            "http": "HTTP",
            "playwright": "Trình duyệt tự động",
            "manual": "Thủ công",
        },
        "source": {
            "finding": "Phát hiện",
            "journey": "Hành trình",
            "bottleneck": "Điểm nghẽn",
            "risk": "Rủi ro",
        },
        "component": {
            "severity": "Mức nghiêm trọng",
            "visibility": "Mức hiển thị",
            "user_control": "Quyền kiểm soát của người dùng",
            "evidence_confidence": "Độ tin cậy bằng chứng",
        },
        "activity": {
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
        },
    },
    "en": {
        "band": {"low": "Low", "medium": "Medium", "high": "High", "critical": "Very high"},
        "severity": {"low": "Low", "medium": "Medium", "high": "High"},
        "category": {
            "sneaking": "Sneaking",
            "urgency": "Urgency",
            "scarcity": "Scarcity",
            "misdirection": "Misdirection",
            "social_proof": "Social proof",
            "forced_action": "Forced action",
            "obstruction": "Obstruction",
            "hidden_costs": "Hidden costs",
            "preselection": "Preselection",
        },
        "status": {
            "unreviewed": "Unreviewed",
            "confirmed": "Confirmed",
            "dismissed": "Dismissed",
            "false_positive": "False positive",
            "generated": "Generated",
            "computed": "Computed",
            "draft": "To do",
            "approved": "Approved",
            "in_progress": "In progress",
            "completed": "Completed",
            "rejected": "Rejected",
            "cancelled": "Cancelled",
            "queued": "Queued",
            "running": "Running",
            "failed": "Failed",
            "partial": "Partial",
        },
        "priority": {"low": "Low", "medium": "Medium", "high": "High", "critical": "Very high"},
        "source": {
            "finding": "Finding",
            "journey": "Journey",
            "bottleneck": "Bottleneck",
            "risk": "Risk",
        },
        "component": {
            "severity": "Severity",
            "visibility": "Visibility",
            "user_control": "User control",
            "evidence_confidence": "Evidence confidence",
        },
        "activity": {},
    },
}


class _Builder:
    """Assembles the platypus story for one report."""

    def __init__(
        self,
        report: Report,
        language: str = "en",
        timezone: str = "Asia/Ho_Chi_Minh",
        audience: str | None = None,
    ) -> None:
        self.report = report
        self.audience = (
            audience
            if audience in ("management", "staff")
            else report_assessment.report_audience(report)
        )
        self.assessments = report_assessment.section_assessments(
            report.content if isinstance(report.content, dict) else {}
        )
        # Batch #18: the executive summary renders in the org's
        # default language when it is Vietnamese AND the DejaVu font
        # is available; otherwise English (Helvetica has no
        # Vietnamese glyphs, so a VI text would render as boxes).
        # Batch 26.17: the whole PDF follows that one language.
        self.language = language if language in ("vi", "en") else "en"
        self.timezone = timezone or "Asia/Ho_Chi_Minh"
        self.content = report.content if isinstance(report.content, dict) else {}
        self.sections = (
            self.content.get("sections", {})
            if isinstance(self.content.get("sections"), dict)
            else {}
        )
        self.summary = report.summary if isinstance(report.summary, dict) else {}
        self.font_ok = _register_fonts()
        self.lang = "vi" if (self.language == "vi" and self.font_ok) else "en"
        self.font = _FONT if self.font_ok else "Helvetica"
        self.font_bold = _FONT_BOLD if self.font_ok else "Helvetica-Bold"
        self.title_style = ParagraphStyle(
            "title", fontName=self.font_bold, fontSize=18, leading=22, spaceAfter=4 * mm
        )
        self.h1 = ParagraphStyle(
            "h1",
            fontName=self.font_bold,
            fontSize=13,
            leading=16,
            spaceBefore=6 * mm,
            spaceAfter=2 * mm,
        )
        self.h2 = ParagraphStyle(
            "h2",
            fontName=self.font_bold,
            fontSize=11,
            leading=14,
            spaceBefore=4 * mm,
            spaceAfter=2 * mm,
        )
        self.body = ParagraphStyle(
            "body", fontName=self.font, fontSize=9.5, leading=13, spaceAfter=2 * mm
        )
        self.small = ParagraphStyle(
            "small", fontName=self.font, fontSize=8.5, leading=11, spaceAfter=2 * mm
        )
        self.cell = ParagraphStyle("cell", fontName=self.font, fontSize=8.5, leading=11)
        self.cell_bold = ParagraphStyle(
            "cellbold", fontName=self.font_bold, fontSize=8.5, leading=11
        )
        self.cell_head = ParagraphStyle(
            "cellhead",
            fontName=self.font_bold,
            fontSize=8.5,
            leading=11,
            textColor=colors.white,
        )

    # -- primitives ------------------------------------------------------

    def p(self, text: str, style: ParagraphStyle | None = None) -> Paragraph:
        return Paragraph(escape(text), style or self.body)

    def t(self, key: str) -> str:
        return _LABELS[self.lang].get(key, key)

    def enum(self, group: str, value: object) -> str:
        if value is None:
            return "—"
        text = str(value)
        return _ENUM_LABELS[self.lang].get(group, {}).get(text, text)

    def activity(self, value: object) -> str:
        return self.enum("activity", value)

    def fmt_score(self, value: object) -> str:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return f"{float(value):.1f}".rstrip("0").rstrip(".")
        return _fmt(value)

    def fmt_pct(self, value: object) -> str:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return f"{float(value) * 100:.1f}".rstrip("0").rstrip(".") + "%"
        return _fmt(value)

    def fmt_counts(self, group: str, value: object) -> str:
        if isinstance(value, dict) and value:
            return " · ".join(
                f"{self.enum(group, key)}: {_fmt(count)}" for key, count in value.items()
            )
        return "—"

    def fmt_date(self, value: object) -> str:
        if value is None:
            return "—"
        parsed: datetime | None = None
        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, str) and value:
            try:
                parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                return value[:19].replace("T", " ")
        if parsed is None:
            return _fmt(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        try:
            parsed = parsed.astimezone(ZoneInfo(self.timezone))
        except (ZoneInfoNotFoundError, ValueError):
            parsed = parsed.astimezone(UTC)
        return parsed.strftime("%d/%m/%Y %H:%M")

    def short_url(self, value: object) -> str:
        text = _fmt(value)
        if text == "—":
            return text
        text = text.split("?", 1)[0].split("#", 1)[0]
        return text if len(text) <= 90 else text[:89] + "…"

    def kv_table(self, rows: list[tuple[str, object]]) -> Table:
        data = [
            [Paragraph(escape(k), self.cell_bold), Paragraph(escape(_fmt(v)), self.cell)]
            for k, v in rows
        ]
        table = Table(data, colWidths=[55 * mm, 115 * mm])
        table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#f1f5f9")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        return table

    def data_table(
        self,
        header: list[str],
        rows: list[list[object]],
        col_widths: list[float] | None = None,
    ) -> Table:
        """A headed table; ``rows`` already truncated to MAX_ROWS by
        the caller, which appends a cap note when it cut rows off."""
        data = [[Paragraph(escape(h), self.cell_head) for h in header]]
        for row in rows:
            data.append([Paragraph(escape(_short(v)), self.cell) for v in row])
        widths = col_widths or [170 * mm / max(len(header), 1)] * len(header)
        table = Table(data, colWidths=widths, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f766e")),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    (
                        "ROWBACKGROUNDS",
                        (0, 1),
                        (-1, -1),
                        [colors.white, colors.HexColor("#f8fafc")],
                    ),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ]
            )
        )
        return table

    def no_data(self) -> Paragraph:
        return Paragraph(escape(self.t("no_data")), self.body)

    def cap_note(self, total: int) -> Paragraph:
        text = (
            f"Hiển thị {MAX_ROWS} dòng đầu trong tổng số {total} — xem đủ trong bản xuất JSON/CSV."
            if self.lang == "vi"
            else (
                f"Showing first {MAX_ROWS} of {total} rows — "
                "see the JSON or CSV export for the full table."
            )
        )
        return Paragraph(escape(text), self.small)

    # -- header ----------------------------------------------------------

    def display_title(self) -> str:
        if self.report.report_type == ReportType.UNIFIED:
            website = self.content.get("website")
            scope = (
                website.get("name")
                if isinstance(website, dict) and website.get("name")
                else self.t("org_wide")
            )
            return f"{self.t(self.audience)} — {scope}"
        return self.report.title or "TrustCheckout Report"

    def header(self, story: list) -> None:
        report = self.report
        content = self.content
        org = content.get("organization", {}) if isinstance(content, dict) else {}
        website = content.get("website")
        period = content.get("period", {}) if isinstance(content, dict) else {}
        title = self.display_title()
        story.append(Paragraph(escape(title), self.title_style))
        story.append(self.p(self.t("snapshot_note"), self.small))
        website_text = self.t("org_wide")
        if isinstance(website, dict):
            website_text = " — ".join(
                str(part) for part in (website.get("name"), website.get("url")) if part
            )
        rows: list[tuple[str, object]] = [
            (self.t("organization"), org.get("name", "—")),
            (self.t("website"), website_text),
            (
                self.t("generated_at"),
                self.fmt_date(content.get("generated_at", report.generated_at)),
            ),
        ]
        if period.get("start") or period.get("end"):
            rows.append(
                (
                    self.t("period"),
                    f"{self.fmt_date(period.get('start'))} → {self.fmt_date(period.get('end'))}",
                )
            )
        story.append(self.kv_table(rows))
        if not self.font_ok:
            story.append(
                self.p(
                    "Note: DejaVu Sans was not found on this server, so this PDF "
                    "uses Helvetica; non-ASCII characters may not render.",
                    self.small,
                )
            )

    def methodology_section(self, story: list) -> None:
        """Methodology and limitations belong at the end, after the
        conclusion and evidence — not as the opening of the report."""
        story.append(Paragraph(escape(self.t("methodology")), self.h1))
        if self.report.report_type in (ReportType.UNIFIED, ReportType.MANAGEMENT_SUMMARY):
            if self.lang == "vi":
                story.append(
                    self.p(
                        "Báo cáo tổng hợp dữ liệu kiểm toán, phát hiện dark pattern, "
                        "hành trình khách hàng, process mining, rủi ro và khuyến nghị "
                        "trong cùng một bản lưu. Phần kết luận chỉ dùng số liệu trong "
                        "snapshot; khi Gemini viết, mọi con số và mã quy tắc đều được "
                        "kiểm tra với bằng chứng, không đạt thì dùng bản diễn giải tự động."
                    )
                )
                limitations = [
                    (
                        "Mỗi phần bằng chứng có giới hạn riêng; số liệu chỉ phản ánh "
                        "dữ liệu đã ghi nhận tại thời điểm tạo báo cáo."
                    ),
                    (
                        "Diễn giải có thể bỏ sót ngữ cảnh ngoài dữ liệu; "
                        "cần đối chiếu với bảng bằng chứng chi tiết."
                    ),
                    (
                        "Tiến triển so với báo cáo trước có thể thay đổi vì dữ liệu mới, "
                        "không chỉ vì khuyến nghị đã thực hiện."
                    ),
                ]
            else:
                story.append(
                    self.p(
                        "This report aggregates audit, dark-pattern findings, customer "
                        "journey, process mining, risk and recommendations in one stored "
                        "snapshot. The conclusion uses only snapshot data; when Gemini "
                        "writes it, every number and rule ID is checked against the "
                        "evidence, otherwise the automatic interpretation is used."
                    )
                )
                limitations = [
                    (
                        "Each evidence section has its own limits; values reflect only "
                        "data recorded when the report was generated."
                    ),
                    (
                        "Interpretation can miss context outside the data; "
                        "check it against the detailed evidence tables."
                    ),
                    (
                        "Progress versus the previous report can move because of new data, "
                        "not only completed recommendations."
                    ),
                ]
            if premium_report_service.SECTION_KEY in self.sections:
                limitations.append(
                    "Phần Cao cấp là bản lưu tại thời điểm tạo báo cáo; nguyên nhân "
                    "là giả thuyết và tác động dự kiến là kịch bản cải thiện 20%, "
                    "không phải cam kết kết quả."
                    if self.lang == "vi"
                    else "The Premium section is the snapshot stored at generation "
                    "time; causes are hypotheses and predicted impact is a 20% "
                    "improvement scenario, not a guaranteed result."
                )
            for item in limitations:
                story.append(self.p(f"• {item}", self.small))
            return
        if self.lang == "vi":
            vi_methodology = {
                ReportType.AUDIT: (
                    "Quét trang bằng Playwright: trang chủ và các liên kết cùng tên miền, "
                    "lưu ảnh chụp HTML làm bằng chứng."
                ),
                ReportType.DARK_PATTERN_FINDINGS: (
                    "Phát hiện bằng bộ quy tắc trên ảnh chụp HTML đã lưu."
                ),
                ReportType.CUSTOMER_JOURNEY: (
                    "Phễu thanh toán có thứ tự trên sự kiện đã nhập và kiểm chứng; "
                    "phiên được tách theo khoảng nghỉ của tổ chức."
                ),
                ReportType.PROCESS_MINING: (
                    "Phân tích luồng, biến thể và độ phù hợp quy trình trên sự kiện đã nhập."
                ),
                ReportType.RISK_ASSESSMENT: (
                    "Điểm rủi ro minh bạch TRS-1.1, tính từ mức nghiêm trọng, mức hiển thị, "
                    "quyền kiểm soát của người dùng và độ tin cậy bằng chứng."
                ),
                ReportType.IMPROVEMENT_PROGRESS: (
                    "Tiến triển từ trạng thái khuyến nghị và lịch sử điểm rủi ro đã lưu."
                ),
            }
            vi_limitations = {
                ReportType.AUDIT: [
                    "Kiểm toán chỉ gồm các trang quét tới được trong giới hạn đã đặt.",
                    "Job lỗi hoặc hoàn thành một phần chỉ cho số liệu một phần.",
                ],
                ReportType.DARK_PATTERN_FINDINGS: [
                    "Phát hiện là tín hiệu theo quy tắc, không phải phán quyết pháp lý.",
                    "Phát hiện chưa xem xét cần người kiểm tra trước khi kết luận.",
                ],
                ReportType.CUSTOMER_JOURNEY: [
                    "Phiên chỉ được tính cho một bước khi đã qua các bước trước trong cùng phiên.",
                    "Tỉ lệ không xác định khi mẫu số bằng 0.",
                ],
                ReportType.PROCESS_MINING: [
                    "Lệch luồng chuẩn là khác biệt so với mô hình, không tự động là lỗi.",
                ],
                ReportType.RISK_ASSESSMENT: [
                    "Điểm TRS-1.0 cũ không được tính lại và không so trực tiếp với TRS-1.1.",
                    "Không có điểm nghĩa là thiếu dữ liệu đầu vào, không phải website đã an toàn.",
                ],
                ReportType.IMPROVEMENT_PROGRESS: [
                    "Không khẳng định kết quả cho khuyến nghị còn đang thực hiện.",
                    "Điểm rủi ro có thể đổi vì dữ liệu mới, không chỉ vì khuyến nghị.",
                ],
            }
            methodology = vi_methodology.get(self.report.report_type)
            if methodology:
                story.append(self.p(methodology))
            for item in vi_limitations.get(self.report.report_type, []):
                story.append(self.p(f"• {item}", self.small))
            return
        methodology = self.content.get("methodology")
        if methodology:
            story.append(self.p(str(methodology)))
        for item in self.content.get("limitations") or []:
            story.append(self.p(f"• {_fmt(item)}", self.small))

    # -- sections --------------------------------------------------------

    def executive_summary_section(self, story: list) -> None:
        """Batch #18: the plain-language executive summary, first in
        the Management Summary. Reports created before this batch have
        no ``executive_summary`` key — render nothing, no error."""
        section = self.sections.get("executive_summary")
        if not isinstance(section, dict):
            return
        lang = self.lang
        text = section.get("text_vi" if lang == "vi" else "text_en")
        if not text:
            return
        if not self.font_ok:
            # Helvetica (WinAnsi) has no arrow glyph; the EN text
            # uses "→" inside recommendation titles.
            text = str(text).replace("→", "->")
        story.append(Paragraph(escape(self.t("executive")), self.h1))
        for para in str(text).split("\n\n"):
            para = para.strip()
            if para:
                story.append(Paragraph(escape(para).replace("\n", "<br/>"), self.body))

    def summary_section(self, story: list) -> None:
        story.append(Paragraph(escape(self.t("key_metrics")), self.h1))
        if not self.summary:
            story.append(self.no_data())
            return
        order = [
            "trs_score",
            "trs_band",
            "total_findings",
            "confirmed_findings",
            "total_sessions",
            "overall_conversion",
            "top_abandonment_step",
            "overall_fitness",
            "total_recommendations",
            "open_recommendations",
            "premium_status",
            "premium_issue_count",
            "premium_case_count",
            "premium_event_count",
        ]
        keys = [key for key in order if key in self.summary]
        keys += [key for key in self.summary if key not in keys]
        rows: list[tuple[str, object]] = []
        for key in keys:
            value = self.summary.get(key)
            if key == "trs_score":
                rendered = self.fmt_score(value)
            elif key == "trs_band":
                rendered = self.enum("band", value)
            elif key in ("overall_conversion", "overall_fitness"):
                rendered = self.fmt_pct(value)
            elif key == "top_abandonment_step":
                rendered = self.activity(value)
            elif key == "premium_status":
                rendered = self.t(f"premium_status_{value}") if value else "—"
            else:
                rendered = _fmt(value)
            label = _LABELS[self.lang].get(key, key.replace("_", " ").title())
            rows.append((label, rendered))
        story.append(self.kv_table(rows))

    def assessment_block(self, story: list, name: str) -> None:
        verdict = self.assessments.get(name)
        if not verdict:
            return
        text = verdict.get(self.lang) or {}
        label = self.t(
            "no_data_verdict"
            if verdict.get("verdict") == "no_data"
            else str(verdict.get("verdict"))
        )
        sev = (
            self.enum("severity", verdict.get("severity"))
            if verdict.get("severity") not in (None, "none")
            else "—"
        )
        story.append(
            self.p(
                f"{self.t('verdict')}: {label} — {self.t('severity')}: {sev}. "
                f"{text.get('conclusion', '')}"
            )
        )
        if text.get("problems"):
            story.append(self.p(f"{self.t('problems')}: " + "; ".join(text["problems"])))
        for i, step in enumerate(text.get("steps") or [], 1):
            story.append(self.p(f"{self.t('steps')} {i}: {step}"))

    def premium_section(self, story: list) -> None:
        """Batch 26.63: render only the Premium snapshot stored at
        generation time. Absent section (Premium was not activated,
        or an old report) renders nothing."""
        section = self.sections.get(premium_report_service.SECTION_KEY)
        if not isinstance(section, dict):
            return
        presentation = (section.get("presentation") or {}).get(self.lang) or {}
        comparison = section.get("comparison") or {}
        owners = section.get("owners") or {}
        story.append(Paragraph(escape(self.t("premium_title")), self.h1))
        story.append(Paragraph(escape(self.t("premium_current")), self.h2))
        if presentation.get("conclusion"):
            story.append(self.p(f"{self.t('premium_conclusion')}: {presentation['conclusion']}"))
        metrics = presentation.get("metrics") or []
        if metrics:
            story.append(
                self.kv_table(
                    [(str(metric.get("label")), metric.get("value")) for metric in metrics]
                )
            )
        if section.get("status") != "ready":
            return

        issues = presentation.get("issues") or []
        if self.audience == "management":
            story.append(Paragraph(escape(self.t("premium_solutions")), self.h2))
            if not issues:
                story.append(self.p(self.t("no_data")))
                return
            for index, issue in enumerate(issues[:5], 1):
                story.append(
                    Paragraph(
                        f"<b>{index}. {escape(_fmt(issue.get('title')))}</b> — "
                        f"{escape(self.t('priority'))}: "
                        f"{escape(_fmt(issue.get('priority_label')))}",
                        self.body,
                    )
                )
                if issue.get("actions"):
                    story.append(
                        self.p(
                            f"{self.t('premium_solution')}: "
                            + " ".join(str(action) for action in issue["actions"])
                        )
                    )
                story.append(
                    self.p(
                        f"{self.t('premium_impact')}: {_fmt(issue.get('impact_text'))}. "
                        f"{_fmt(issue.get('impact_assumption'))}"
                    )
                )
                story.append(self.p(f"{self.t('premium_owner')}: {_fmt(issue.get('owner_name'))}"))
            return

        # Staff: standard/actual tables and transitions are the
        # text-diagram equivalent of the web flowchart, followed by
        # full issue evidence, causes, solutions and re-measure plans.
        standard_steps = comparison.get("standard_steps") or []
        story.append(Paragraph(escape(self.t("premium_standard")), self.h2))
        if standard_steps:
            flow = " → ".join(
                premium_report_service.activity_label(step.get("activity"), self.lang)
                for step in standard_steps
            )
            story.append(self.p(flow))
            rows = []
            for step in standard_steps[:MAX_ROWS]:
                owner_id = step.get("owner_user_id")
                owner = owners.get(str(owner_id)) if owner_id else None
                owner_name = (
                    (owner or {}).get("name")
                    or (owner or {}).get("email")
                    or (
                        "Đã cấu hình trong quy trình chuẩn"
                        if owner_id and self.lang == "vi"
                        else "Configured in the standard process"
                        if owner_id
                        else "Chưa phân công"
                        if self.lang == "vi"
                        else "Unassigned"
                    )
                )
                rows.append(
                    [
                        premium_report_service.activity_label(step.get("activity"), self.lang),
                        premium_report_service.format_duration(
                            float(step["sla_minutes"]) * 60, self.lang
                        )
                        if step.get("sla_minutes") is not None
                        else "—",
                        premium_report_service.format_money(step.get("cost_per_case"), self.lang),
                        owner_name,
                    ]
                )
            story.append(
                self.data_table(
                    [
                        self.t("activity"),
                        self.t("premium_sla"),
                        self.t("premium_cost"),
                        self.t("premium_owner"),
                    ],
                    rows,
                    col_widths=[55 * mm, 35 * mm, 40 * mm, 40 * mm],
                )
            )
            if len(standard_steps) > MAX_ROWS:
                story.append(self.cap_note(len(standard_steps)))
        else:
            story.append(self.no_data())

        actual_steps = comparison.get("actual_steps") or []
        story.append(Paragraph(escape(self.t("premium_actual")), self.h2))
        if actual_steps:
            story.append(
                self.data_table(
                    [
                        self.t("activity"),
                        self.t("premium_reached"),
                        self.t("premium_not_continue"),
                        self.t("premium_rate_not_continue"),
                        self.t("premium_median_wait"),
                    ],
                    [
                        [
                            premium_report_service.activity_label(step.get("activity"), self.lang),
                            step.get("cases_reached"),
                            step.get("cases_dropped_after"),
                            premium_report_service.format_percent(step.get("drop_rate_after")),
                            premium_report_service.format_duration(
                                step.get("median_wait_into_seconds"), self.lang
                            ),
                        ]
                        for step in actual_steps[:MAX_ROWS]
                    ],
                    col_widths=[50 * mm, 30 * mm, 35 * mm, 30 * mm, 25 * mm],
                )
            )
            if len(actual_steps) > MAX_ROWS:
                story.append(self.cap_note(len(actual_steps)))
        else:
            story.append(self.no_data())

        transitions = comparison.get("transitions") or []
        story.append(Paragraph(escape(self.t("premium_transitions")), self.h2))
        if transitions:
            rows = []
            for transition in transitions[:MAX_ROWS]:
                flags = []
                if transition.get("is_standard_transition"):
                    flags.append(self.t("premium_flag_standard"))
                if transition.get("is_backward"):
                    flags.append(self.t("premium_flag_backward"))
                if transition.get("is_repeat"):
                    flags.append(self.t("premium_flag_repeat"))
                if not flags:
                    flags.append(self.t("premium_flag_outside"))
                rows.append(
                    [
                        premium_report_service.activity_label(
                            transition.get("from_activity"), self.lang
                        ),
                        premium_report_service.activity_label(
                            transition.get("to_activity"), self.lang
                        ),
                        transition.get("count"),
                        premium_report_service.format_duration(
                            transition.get("median_wait_seconds"), self.lang
                        ),
                        premium_report_service.format_percent(
                            transition.get("share_of_total_wait")
                        ),
                        ", ".join(flags),
                    ]
                )
            story.append(
                self.data_table(
                    [
                        self.t("from"),
                        self.t("to"),
                        self.t("count"),
                        self.t("premium_median_wait"),
                        self.t("premium_share_wait"),
                        self.t("premium_flags"),
                    ],
                    rows,
                    col_widths=[38 * mm, 38 * mm, 18 * mm, 28 * mm, 24 * mm, 24 * mm],
                )
            )
            if len(transitions) > MAX_ROWS:
                story.append(self.cap_note(len(transitions)))
        else:
            story.append(self.no_data())

        story.append(Paragraph(escape(self.t("premium_solutions")), self.h2))
        if not issues:
            story.append(self.p(self.t("no_data")))
            return
        for index, issue in enumerate(issues[:MAX_ROWS], 1):
            story.append(
                Paragraph(
                    f"<b>{index}. {escape(_fmt(issue.get('title')))}</b> — "
                    f"{escape(self.t('priority'))}: {escape(_fmt(issue.get('priority_label')))}",
                    self.body,
                )
            )
            if issue.get("evidence_text"):
                story.append(self.p(f"{self.t('premium_evidence')}: {issue['evidence_text']}"))
            if issue.get("findings_text"):
                story.append(self.p(str(issue["findings_text"])))
            if issue.get("causes"):
                story.append(
                    self.p(
                        f"{self.t('premium_causes')}: "
                        + " ".join(str(cause) for cause in issue["causes"])
                    )
                )
            if issue.get("actions"):
                story.append(
                    self.p(
                        f"{self.t('premium_solution')}: "
                        + " ".join(str(action) for action in issue["actions"])
                    )
                )
            story.append(
                self.p(
                    f"{self.t('premium_impact')}: {_fmt(issue.get('impact_text'))}. "
                    f"{_fmt(issue.get('impact_assumption'))}"
                )
            )
            story.append(self.p(f"{self.t('premium_owner')}: {_fmt(issue.get('owner_name'))}"))
            if issue.get("measure"):
                story.append(self.p(f"{self.t('premium_measure')}: {issue['measure']}"))
        if len(issues) > MAX_ROWS:
            story.append(self.cap_note(len(issues)))

    def audit_section(self, story: list) -> None:
        audit = self.sections.get("audit") or {}
        story.append(Paragraph(escape(self.t("audit")), self.h2))
        jobs = audit.get("jobs", []) if isinstance(audit, dict) else []
        if not jobs:
            story.append(self.no_data())
            return
        story.append(
            self.kv_table(
                [
                    (self.t("total_jobs"), audit.get("total_jobs")),
                    (self.t("pages_collected"), audit.get("pages_collected")),
                    (self.t("pages_failed"), audit.get("pages_failed")),
                    (self.t("evidence_files"), audit.get("evidence_files")),
                ]
            )
        )
        shown = jobs[:MAX_ROWS]
        story.append(
            self.data_table(
                [
                    self.t("status"),
                    self.t("start_url"),
                    self.t("pages"),
                    self.t("failed"),
                    self.t("mode"),
                    self.t("created"),
                ],
                [
                    [
                        self.enum("status", j.get("status")),
                        self.short_url(j.get("start_url")),
                        j.get("pages_collected"),
                        j.get("pages_failed"),
                        self.enum("mode", j.get("execution_mode")),
                        self.fmt_date(j.get("created_at")),
                    ]
                    for j in shown
                ],
                col_widths=[28 * mm, 58 * mm, 18 * mm, 18 * mm, 22 * mm, 26 * mm],
            )
        )
        if len(jobs) > MAX_ROWS:
            story.append(self.cap_note(len(jobs)))

    def findings_section(self, story: list) -> None:
        findings = self.sections.get("findings") or {}
        story.append(Paragraph(escape(self.t("findings")), self.h2))
        rows = findings.get("findings", []) if isinstance(findings, dict) else []
        if not rows:
            story.append(self.no_data())
            return
        story.append(
            self.kv_table(
                [
                    (self.t("total_findings"), findings.get("total")),
                    (
                        self.t("by_category"),
                        self.fmt_counts("category", findings.get("by_category")),
                    ),
                    (
                        self.t("by_severity"),
                        self.fmt_counts("severity", findings.get("by_severity")),
                    ),
                    (self.t("by_status"), self.fmt_counts("status", findings.get("by_status"))),
                ]
            )
        )
        shown = rows[:MAX_ROWS]
        story.append(
            self.data_table(
                [
                    self.t("rule"),
                    self.t("category"),
                    self.t("severity"),
                    self.t("status"),
                    self.t("confidence"),
                    self.t("page_url"),
                ],
                [
                    [
                        f.get("rule_id"),
                        self.enum("category", f.get("category")),
                        self.enum("severity", f.get("severity")),
                        self.enum("status", f.get("status")),
                        f.get("confidence"),
                        self.short_url(f.get("page_url")),
                    ]
                    for f in shown
                ],
                col_widths=[20 * mm, 28 * mm, 24 * mm, 28 * mm, 22 * mm, 48 * mm],
            )
        )
        if len(rows) > MAX_ROWS:
            story.append(self.cap_note(len(rows)))

    def journey_section(self, story: list) -> None:
        journey = self.sections.get("journey")
        story.append(Paragraph(escape(self.t("journey")), self.h2))
        if not journey:
            story.append(self.p(self.t("needs_website")))
            return
        totals = journey.get("totals", {}) if isinstance(journey, dict) else {}
        story.append(
            self.kv_table(
                [
                    (self.t("total_sessions"), totals.get("total_sessions")),
                    (self.t("total_events"), totals.get("total_events")),
                    (self.t("total_cases"), totals.get("total_cases")),
                    (self.t("completed_sessions"), totals.get("completed_sessions")),
                    (
                        self.t("top_abandonment"),
                        self.activity(
                            (journey.get("abandonment") or {}).get("top_abandonment_step")
                        ),
                    ),
                ]
            )
        )
        steps = journey.get("funnel", []) or []
        if not steps:
            story.append(self.no_data())
            return
        story.append(
            self.data_table(
                [
                    self.t("step"),
                    self.t("activity"),
                    self.t("sessions"),
                    self.t("conv_prev"),
                    self.t("conv_overall"),
                    self.t("dropoff"),
                ],
                [
                    [
                        s.get("step"),
                        self.activity(s.get("activity")),
                        s.get("sessions_reached"),
                        self.fmt_pct(s.get("conversion_from_previous")),
                        self.fmt_pct(s.get("overall_conversion")),
                        s.get("dropoff_sessions"),
                    ]
                    for s in steps
                ],
                col_widths=[16 * mm, 48 * mm, 24 * mm, 34 * mm, 30 * mm, 18 * mm],
            )
        )

    def mining_section(self, story: list) -> None:
        mining = self.sections.get("process_mining")
        story.append(Paragraph(escape(self.t("mining")), self.h2))
        if not mining:
            story.append(self.p(self.t("needs_website")))
            return
        totals = mining.get("totals", {}) if isinstance(mining, dict) else {}
        conformance = mining.get("conformance", {}) if isinstance(mining, dict) else {}
        bottlenecks = mining.get("bottlenecks", {}) if isinstance(mining, dict) else {}
        slowest = bottlenecks.get("slowest_transition") or {}
        slowest_text = None
        if slowest:
            seconds = slowest.get("median_seconds")
            wait = (
                f"{float(seconds) / 60:.1f}".rstrip("0").rstrip(".")
                + (" phút" if self.lang == "vi" else " min")
                if isinstance(seconds, (int, float))
                else _fmt(seconds)
            )
            slowest_text = (
                f"{self.activity(slowest.get('from_activity'))} → "
                f"{self.activity(slowest.get('to_activity'))} "
                f"({'chờ trung vị' if self.lang == 'vi' else 'median wait'} {wait})"
            )
        story.append(
            self.kv_table(
                [
                    (self.t("total_traces"), totals.get("total_traces")),
                    (self.t("total_events"), totals.get("total_events")),
                    (self.t("total_transitions"), totals.get("total_transitions")),
                    (self.t("fitness"), self.fmt_pct(conformance.get("overall_fitness"))),
                    (self.t("conforming"), conformance.get("conforming_cases")),
                    (self.t("non_conforming"), conformance.get("non_conforming_cases")),
                    (self.t("slowest"), slowest_text),
                ]
            )
        )
        edges = (mining.get("dfg") or {}).get("edges", []) or []
        if not edges:
            story.append(self.no_data())
            return
        shown = edges[:MAX_ROWS]
        story.append(
            self.data_table(
                [self.t("from"), self.t("to"), self.t("count")],
                [
                    [
                        self.activity(e.get("from_activity")),
                        self.activity(e.get("to_activity")),
                        e.get("count"),
                    ]
                    for e in shown
                ],
                col_widths=[70 * mm, 70 * mm, 30 * mm],
            )
        )
        if len(edges) > MAX_ROWS:
            story.append(self.cap_note(len(edges)))

    def mining_variants(self, story: list) -> None:
        mining = self.sections.get("process_mining") or {}
        variants = mining.get("variants", []) if isinstance(mining, dict) else []
        if variants:
            story.append(
                self.data_table(
                    [self.t("sequence"), self.t("traces"), self.t("percentage")],
                    [
                        [
                            " → ".join(self.activity(a) for a in v.get("activities", [])),
                            v.get("trace_count"),
                            self.fmt_pct(v.get("percentage")),
                        ]
                        for v in variants[:MAX_ROWS]
                    ],
                    col_widths=[110 * mm, 30 * mm, 30 * mm],
                )
            )

    def risk_section(self, story: list) -> None:
        risk = self.sections.get("risk") or {}
        story.append(Paragraph(escape(self.t("risk")), self.h2))
        assessments = risk.get("assessments", []) if isinstance(risk, dict) else []
        latest = risk.get("latest") if isinstance(risk, dict) else None
        if latest:
            components = latest.get("components", {}) if isinstance(latest, dict) else {}
            story.append(
                self.kv_table(
                    [
                        (self.t("latest_score"), self.fmt_score(latest.get("score"))),
                        (self.t("latest_band"), self.enum("band", latest.get("band"))),
                        (self.t("formula"), latest.get("formula_version")),
                        (
                            self.enum("component", "severity"),
                            self.fmt_score(components.get("severity")),
                        ),
                        (
                            self.enum("component", "visibility"),
                            self.fmt_score(components.get("visibility")),
                        ),
                        (
                            self.enum("component", "user_control"),
                            self.fmt_score(components.get("user_control")),
                        ),
                        (
                            self.enum("component", "evidence_confidence"),
                            self.fmt_score(components.get("evidence_confidence")),
                        ),
                        (self.t("computed_at"), self.fmt_date(latest.get("computed_at"))),
                    ]
                )
            )
        if not assessments:
            story.append(self.no_data())
            return
        story.append(
            self.data_table(
                [
                    self.t("score"),
                    self.t("band"),
                    self.t("status"),
                    self.t("formula"),
                    self.t("computed_at"),
                ],
                [
                    [
                        self.fmt_score(a.get("score")),
                        self.enum("band", a.get("band")),
                        self.enum("status", a.get("status")),
                        a.get("formula_version"),
                        self.fmt_date(a.get("computed_at")),
                    ]
                    for a in assessments[:MAX_ROWS]
                ],
                col_widths=[28 * mm, 32 * mm, 34 * mm, 34 * mm, 42 * mm],
            )
        )
        if len(assessments) > MAX_ROWS:
            story.append(self.cap_note(len(assessments)))

    def recommendations_section(self, story: list) -> None:
        recs = self.sections.get("recommendations") or {}
        story.append(Paragraph(escape(self.t("recommendations")), self.h2))
        items = recs.get("items", []) if isinstance(recs, dict) else []
        if not items:
            story.append(self.no_data())
            return
        story.append(
            self.kv_table(
                [
                    (self.t("total_recommendations"), recs.get("total")),
                    (self.t("open"), recs.get("open")),
                    (self.t("by_status"), self.fmt_counts("status", recs.get("by_status"))),
                    (self.t("by_priority"), self.fmt_counts("priority", recs.get("by_priority"))),
                ]
            )
        )
        shown = items[:MAX_ROWS]
        story.append(
            self.data_table(
                [self.t("title"), self.t("source"), self.t("status"), self.t("priority"), "BPS"],
                [
                    [
                        FINDING_TITLE_VI.get(str(r.get("title")), r.get("title"))
                        if self.lang == "vi"
                        else r.get("title"),
                        self.enum("source", r.get("source_type")),
                        self.enum("status", r.get("status")),
                        self.enum("priority", r.get("priority")),
                        self.fmt_score(r.get("bps_score")),
                    ]
                    for r in shown
                ],
                col_widths=[72 * mm, 28 * mm, 28 * mm, 24 * mm, 18 * mm],
            )
        )
        if len(items) > MAX_ROWS:
            story.append(self.cap_note(len(items)))

    def risk_trend_section(self, story: list) -> None:
        trend = self.sections.get("risk_trend") or {}
        story.append(Paragraph(escape(self.t("risk_trend")), self.h2))
        rows = trend.get("assessments", []) if isinstance(trend, dict) else []
        story.append(
            self.kv_table(
                [
                    (self.t("first_score"), self.fmt_score(trend.get("first_score"))),
                    (self.t("latest_score"), self.fmt_score(trend.get("latest_score"))),
                    (self.t("change"), self.fmt_score(trend.get("delta"))),
                ]
            )
        )
        if not rows:
            story.append(self.no_data())
            return
        story.append(
            self.data_table(
                [self.t("score"), self.t("band"), self.t("computed_at")],
                [
                    [
                        self.fmt_score(r.get("score")),
                        self.enum("band", r.get("band")),
                        self.fmt_date(r.get("computed_at")),
                    ]
                    for r in rows[:MAX_ROWS]
                ],
                col_widths=[45 * mm, 45 * mm, 80 * mm],
            )
        )
        if len(rows) > MAX_ROWS:
            story.append(self.cap_note(len(rows)))

    def _evidence_label(self, evidence: object) -> str:
        text = _fmt(evidence)
        if text.startswith("TRS:"):
            return f"TRS — {self.enum('component', text[4:])}"
        if " -> " in text:
            left, right = text.split(" -> ", 1)
            return f"{self.activity(left)} → {self.activity(right)}"
        return self.activity(text)

    def narrative_section(self, story: list) -> None:
        """Batch 26.17: core conclusion first, then the actions,
        then issues with their causes in one table. The old layout
        opened with metadata/methodology/raw summary and repeated
        the same facts as meaning, issues, causes and actions."""
        narrative = self.sections.get("narrative")
        if not isinstance(narrative, dict):
            return
        lang = self.lang
        ai_generated = narrative.get("ai_generated", {})
        is_ai = bool(ai_generated.get(lang)) if isinstance(ai_generated, dict) else False
        story.append(Paragraph(escape(self.t("core")), self.h1))
        story.append(self.p(self.t("ai") if is_ai else self.t("rule_based"), self.small))
        meaning = narrative.get("meaning", {})
        text = meaning.get(lang) if isinstance(meaning, dict) else None
        if text:
            text = str(text).replace("%%", "%")
            if not self.font_ok:
                text = text.replace("→", "->")
            for para in text.split("\n\n"):
                para = para.strip()
                # Old snapshots repeat the action titles at the end
                # of the meaning; the detailed actions follow below.
                if para.startswith(("Ưu tiên làm trước", "Do first")):
                    continue
                if para:
                    story.append(Paragraph(escape(para).replace("\n", "<br/>"), self.body))

        actions = narrative.get("actions", [])
        if isinstance(actions, list) and actions:
            story.append(Paragraph(escape(self.t("actions")), self.h2))
            for index, action in enumerate(actions[:MAX_ROWS], 1):
                if not isinstance(action, dict):
                    continue
                title = action.get("title", {})
                detail = action.get("action", {})
                impact = action.get("expected_impact", {})
                title_text = title.get(lang) if isinstance(title, dict) else None
                detail_text = detail.get(lang) if isinstance(detail, dict) else None
                impact_text = impact.get(lang) if isinstance(impact, dict) else None
                if impact_text:
                    impact_text = (
                        str(impact_text)
                        .split(" Overall conversion rises above ")[0]
                        .split(" Tỉ lệ chuyển đổi chung tăng lên trên ")[0]
                    )
                bps = self.fmt_score(action.get("bps_score"))
                story.append(
                    Paragraph(
                        f"<b>{index}. {escape(_fmt(title_text))}</b> (BPS {escape(bps)})",
                        self.body,
                    )
                )
                if detail_text:
                    story.append(self.p(f"{self.t('do')}: {detail_text}"))
                if impact_text:
                    story.append(self.p(f"{self.t('expected')}: {impact_text}"))
            if len(actions) > MAX_ROWS:
                story.append(self.cap_note(len(actions)))

        issues = narrative.get("issues", {})
        items = issues.get(lang) if isinstance(issues, dict) else None
        causes = narrative.get("causes", {})
        cause_items = causes.get(lang) if isinstance(causes, dict) else None
        cause_list = (
            [item for item in cause_items if isinstance(item, dict)]
            if isinstance(cause_items, list)
            else []
        )
        if isinstance(items, list) and items:
            story.append(Paragraph(escape(self.t("issues_causes")), self.h2))
            rows = []
            used_causes: set[int] = set()
            for item in items[:MAX_ROWS]:
                if not isinstance(item, dict):
                    continue
                evidence = item.get("evidence") or []
                evidence_texts = (
                    [str(value) for value in evidence] if isinstance(evidence, list) else []
                )
                matched = None
                for cause_index, cause in enumerate(cause_list):
                    if cause_index in used_causes:
                        continue
                    cause_evidence = str(cause.get("evidence") or "")
                    if any(
                        value and (value in cause_evidence or cause_evidence in value)
                        for value in evidence_texts
                    ):
                        matched = cause
                        used_causes.add(cause_index)
                        break
                if matched is None and len(used_causes) < len(cause_list):
                    # Rule-based issues/causes are generated in the
                    # same signal order; use the next unmatched cause.
                    for cause_index, cause in enumerate(cause_list):
                        if cause_index not in used_causes:
                            matched = cause
                            used_causes.add(cause_index)
                            break
                cause_text = "—"
                if matched is not None:
                    cause_text = (
                        f"{self._evidence_label(matched.get('evidence'))}: "
                        f"{_fmt(matched.get('text'))}"
                    )
                where = _fmt(item.get("where"))
                issue_text = _fmt(item.get("text")).replace("%%", "%")
                rows.append(
                    [
                        self.enum("severity", item.get("severity")),
                        f"{where}: {issue_text}" if where != "—" else issue_text,
                        cause_text,
                    ]
                )
            story.append(
                self.data_table(
                    [self.t("severity"), self.t("issue"), self.t("cause")],
                    rows,
                    col_widths=[26 * mm, 72 * mm, 72 * mm],
                )
            )
            if len(items) > MAX_ROWS:
                story.append(self.cap_note(len(items)))

    def progress_section(self, story: list) -> None:
        """Progress versus the previous unified report, with the
        same labels and formatting as the key metrics."""
        progress = self.sections.get("progress")
        if not isinstance(progress, dict):
            return
        story.append(Paragraph(escape(self.t("progress")), self.h1))
        if not progress.get("previous_report_id"):
            story.append(self.p(self.t("no_previous")))
            return
        metrics = progress.get("metrics", {})
        if not isinstance(metrics, dict) or not metrics:
            story.append(self.no_data())
            return

        def render(key: str, value: object) -> str:
            if key in ("overall_conversion", "overall_fitness"):
                return self.fmt_pct(value)
            if key == "trs_score":
                return self.fmt_score(value)
            return _fmt(value)

        story.append(
            self.data_table(
                [self.t("metric"), self.t("previous"), self.t("current"), self.t("change")],
                [
                    [
                        _LABELS[self.lang].get(key, key.replace("_", " ").title()),
                        render(key, value.get("previous")),
                        render(key, value.get("current")),
                        render(key, value.get("delta")),
                    ]
                    for key, value in metrics.items()
                    if isinstance(value, dict)
                ],
                col_widths=[62 * mm, 36 * mm, 36 * mm, 36 * mm],
            )
        )

    # -- build -----------------------------------------------------------

    def build(self) -> list:
        story: list = []
        self.header(story)
        report_type = self.report.report_type
        if report_type == ReportType.AUDIT:
            self.summary_section(story)
            self.audit_section(story)
        elif report_type == ReportType.DARK_PATTERN_FINDINGS:
            self.summary_section(story)
            self.findings_section(story)
        elif report_type == ReportType.CUSTOMER_JOURNEY:
            self.summary_section(story)
            self.journey_section(story)
        elif report_type == ReportType.PROCESS_MINING:
            self.summary_section(story)
            self.mining_section(story)
        elif report_type == ReportType.RISK_ASSESSMENT:
            self.summary_section(story)
            self.risk_section(story)
        elif report_type == ReportType.MANAGEMENT_SUMMARY:
            self.executive_summary_section(story)
            self.summary_section(story)
            self.premium_section(story)
            story.append(Paragraph(escape(self.t("evidence")), self.h1))
            self.audit_section(story)
            self.findings_section(story)
            self.journey_section(story)
            self.mining_section(story)
            self.risk_section(story)
            self.recommendations_section(story)
        elif report_type == ReportType.UNIFIED:
            self.narrative_section(story)
            self.summary_section(story)
            self.progress_section(story)
            self.premium_section(story)
            if self.audience == "management":
                for name in (
                    "audit",
                    "findings",
                    "journey",
                    "process_mining",
                    "risk",
                    "recommendations",
                ):
                    self.assessment_block(story, name)
            else:
                story.append(Paragraph(escape(self.t("evidence")), self.h1))
                self.audit_section(story)
                self.assessment_block(story, "audit")
                self.findings_section(story)
                self.assessment_block(story, "findings")
                self.journey_section(story)
                self.assessment_block(story, "journey")
                self.mining_section(story)
                self.mining_variants(story)
                self.assessment_block(story, "process_mining")
                self.risk_section(story)
                self.assessment_block(story, "risk")
                self.recommendations_section(story)
                self.assessment_block(story, "recommendations")
        else:  # improvement_progress
            self.summary_section(story)
            self.findings_section(story)
            self.recommendations_section(story)
            self.risk_trend_section(story)
        self.methodology_section(story)
        story.append(Spacer(1, 6 * mm))
        story.append(Paragraph(escape(self.t("data_source")), self.small))
        return story


def build_pdf(
    report: Report,
    language: str = "en",
    timezone: str = "Asia/Ho_Chi_Minh",
    audience: str | None = None,
) -> tuple[str, bytes]:
    """Return (filename, PDF bytes) for a stored report. ``language``
    is the org's default language ("vi" or "en"); the whole PDF uses
    it when the DejaVu font is available, else English. Dates render
    in the org's timezone."""
    builder = _Builder(report, language=language, timezone=timezone, audience=audience)
    short_id = str(report.id)[:8]
    filename = f"report_{report.report_type.value}_{builder.audience}_{short_id}.pdf"
    buffer = io.BytesIO()
    title = builder.display_title()

    def footer(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawString(
            20 * mm,
            12 * mm,
            f"TrustCheckout — {title[:60]}",
        )
        page_label = "Trang" if builder.lang == "vi" else "Page"
        canvas.drawRightString(190 * mm, 12 * mm, f"{page_label} {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=18 * mm,
        bottomMargin=18 * mm,
        title=title,
        author="TrustCheckout",
    )
    doc.build(builder.build(), onFirstPage=footer, onLaterPages=footer)
    return filename, buffer.getvalue()
