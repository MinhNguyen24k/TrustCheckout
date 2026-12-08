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
from xml.sax.saxutils import escape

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
        return f"{value:.4f}".rstrip("0").rstrip(".")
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


class _Builder:
    """Assembles the platypus story for one report."""

    def __init__(self, report: Report, language: str = "en") -> None:
        self.report = report
        # Batch #18: the executive summary renders in the org's
        # default language when it is Vietnamese AND the DejaVu font
        # is available; otherwise English (Helvetica has no
        # Vietnamese glyphs, so a VI text would render as boxes).
        self.language = language if language in ("vi", "en") else "en"
        self.content = report.content if isinstance(report.content, dict) else {}
        self.sections = (
            self.content.get("sections", {})
            if isinstance(self.content.get("sections"), dict)
            else {}
        )
        self.summary = report.summary if isinstance(report.summary, dict) else {}
        self.font_ok = _register_fonts()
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

    def data_table(self, header: list[str], rows: list[list[object]]) -> Table:
        """A headed table; ``rows`` already truncated to MAX_ROWS by
        the caller, which appends a cap note when it cut rows off."""
        data = [[Paragraph(escape(h), self.cell_head) for h in header]]
        for row in rows:
            data.append([Paragraph(escape(_short(v)), self.cell) for v in row])
        width = 170 * mm / max(len(header), 1)
        table = Table(data, colWidths=[width] * len(header), repeatRows=1)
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
        return Paragraph("No data", self.body)

    def cap_note(self, total: int) -> Paragraph:
        return Paragraph(
            f"Showing first {MAX_ROWS} of {total} rows — see the JSON or CSV "
            "export for the full table.",
            self.small,
        )

    # -- header ----------------------------------------------------------

    def header(self, story: list) -> None:
        report = self.report
        content = self.content
        org = content.get("organization", {}) if isinstance(content, dict) else {}
        website = content.get("website")
        period = content.get("period", {}) if isinstance(content, dict) else {}
        story.append(Paragraph(escape(report.title or "Report"), self.title_style))
        story.append(
            self.p(
                "TrustCheckout report — generated from the stored snapshot. "
                "No values in this document are invented; every number comes "
                "from the snapshot the JSON/CSV exports use.",
                self.small,
            )
        )
        rows: list[tuple[str, object]] = [
            ("Report type", content.get("label", report.report_type.value)),
            ("Organization", org.get("name", "—")),
            ("Website", website.get("name", "—") if isinstance(website, dict) else "Org-wide"),
            ("Website URL", website.get("url", "—") if isinstance(website, dict) else "—"),
            ("Generated at", content.get("generated_at", report.generated_at)),
            ("Period start", period.get("start")),
            ("Period end", period.get("end")),
            ("Methodology", content.get("methodology", "—")),
        ]
        story.append(self.kv_table(rows))
        limitations = content.get("limitations") or []
        if limitations:
            story.append(Paragraph("Limitations", self.h2))
            for item in limitations:
                story.append(self.p(f"• {_fmt(item)}", self.small))
        if not self.font_ok:
            story.append(
                self.p(
                    "Note: DejaVu Sans was not found on this server, so this PDF "
                    "uses Helvetica; non-ASCII characters may not render.",
                    self.small,
                )
            )

    # -- sections --------------------------------------------------------

    def executive_summary_section(self, story: list) -> None:
        """Batch #18: the plain-language executive summary, first in
        the Management Summary. Reports created before this batch have
        no ``executive_summary`` key — render nothing, no error."""
        section = self.sections.get("executive_summary")
        if not isinstance(section, dict):
            return
        lang = "vi" if (self.language == "vi" and self.font_ok) else "en"
        text = section.get("text_vi" if lang == "vi" else "text_en")
        if not text:
            return
        if not self.font_ok:
            # Helvetica (WinAnsi) has no arrow glyph; the EN text
            # uses "→" inside recommendation titles.
            text = str(text).replace("→", "->")
        story.append(
            Paragraph("Tóm tắt điều hành" if lang == "vi" else "Executive summary", self.h1)
        )
        for para in str(text).split("\n\n"):
            para = para.strip()
            if para:
                story.append(Paragraph(escape(para).replace("\n", "<br/>"), self.body))

    def summary_section(self, story: list) -> None:
        story.append(Paragraph("Summary", self.h1))
        if not self.summary:
            story.append(self.no_data())
            return
        story.append(self.kv_table([(str(k), v) for k, v in self.summary.items()]))

    def audit_section(self, story: list) -> None:
        audit = self.sections.get("audit") or {}
        story.append(Paragraph("Website Audit", self.h1))
        jobs = audit.get("jobs", []) if isinstance(audit, dict) else []
        if not jobs:
            story.append(self.no_data())
            return
        story.append(
            self.kv_table(
                [
                    ("Total jobs", audit.get("total_jobs")),
                    ("Pages collected", audit.get("pages_collected")),
                    ("Pages failed", audit.get("pages_failed")),
                    ("Evidence files", audit.get("evidence_files")),
                ]
            )
        )
        shown = jobs[:MAX_ROWS]
        story.append(
            self.data_table(
                ["Status", "Start URL", "Pages", "Failed", "Mode", "Created"],
                [
                    [
                        j.get("status"),
                        j.get("start_url"),
                        j.get("pages_collected"),
                        j.get("pages_failed"),
                        j.get("execution_mode"),
                        (j.get("created_at") or "")[:19],
                    ]
                    for j in shown
                ],
            )
        )
        if len(jobs) > MAX_ROWS:
            story.append(self.cap_note(len(jobs)))

    def findings_section(self, story: list) -> None:
        findings = self.sections.get("findings") or {}
        story.append(Paragraph("Dark Pattern Findings", self.h1))
        rows = findings.get("findings", []) if isinstance(findings, dict) else []
        if not rows:
            story.append(self.no_data())
            return
        story.append(
            self.kv_table(
                [
                    ("Total findings", findings.get("total")),
                    ("By category", findings.get("by_category")),
                    ("By severity", findings.get("by_severity")),
                    ("By status", findings.get("by_status")),
                ]
            )
        )
        shown = rows[:MAX_ROWS]
        story.append(
            self.data_table(
                ["Rule", "Category", "Severity", "Status", "Confidence", "Page URL"],
                [
                    [
                        f.get("rule_id"),
                        f.get("category"),
                        f.get("severity"),
                        f.get("status"),
                        f.get("confidence"),
                        f.get("page_url"),
                    ]
                    for f in shown
                ],
            )
        )
        if len(rows) > MAX_ROWS:
            story.append(self.cap_note(len(rows)))

    def journey_section(self, story: list) -> None:
        journey = self.sections.get("journey")
        story.append(Paragraph("Customer Journey", self.h1))
        if not journey:
            story.append(
                self.p("No data — this report is org-wide; the customer journey needs a website.")
            )
            return
        totals = journey.get("totals", {}) if isinstance(journey, dict) else {}
        story.append(
            self.kv_table(
                [
                    ("Total sessions", totals.get("total_sessions")),
                    ("Total events", totals.get("total_events")),
                    ("Total cases", totals.get("total_cases")),
                    ("Completed sessions", totals.get("completed_sessions")),
                    (
                        "Top abandonment step",
                        (journey.get("abandonment") or {}).get("top_abandonment_step"),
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
                ["Step", "Activity", "Sessions", "Conv. from prev.", "Overall conv.", "Drop-off"],
                [
                    [
                        s.get("step"),
                        s.get("activity"),
                        s.get("sessions_reached"),
                        s.get("conversion_from_previous"),
                        s.get("overall_conversion"),
                        s.get("dropoff_sessions"),
                    ]
                    for s in steps
                ],
            )
        )

    def mining_section(self, story: list) -> None:
        mining = self.sections.get("process_mining")
        story.append(Paragraph("Process Mining", self.h1))
        if not mining:
            story.append(
                self.p("No data — this report is org-wide; process mining needs a website.")
            )
            return
        totals = mining.get("totals", {}) if isinstance(mining, dict) else {}
        conformance = mining.get("conformance", {}) if isinstance(mining, dict) else {}
        bottlenecks = mining.get("bottlenecks", {}) if isinstance(mining, dict) else {}
        slowest = bottlenecks.get("slowest_transition") or {}
        story.append(
            self.kv_table(
                [
                    ("Total traces", totals.get("total_traces")),
                    ("Total events", totals.get("total_events")),
                    ("Total transitions", totals.get("total_transitions")),
                    ("Overall fitness", conformance.get("overall_fitness")),
                    ("Conforming cases", conformance.get("conforming_cases")),
                    ("Non-conforming cases", conformance.get("non_conforming_cases")),
                    (
                        "Slowest transition",
                        (
                            f"{slowest.get('from_activity')} → {slowest.get('to_activity')} "
                            f"(median {slowest.get('median_seconds')} s)"
                            if slowest
                            else None
                        ),
                    ),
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
                ["From", "To", "Count"],
                [[e.get("from_activity"), e.get("to_activity"), e.get("count")] for e in shown],
            )
        )
        if len(edges) > MAX_ROWS:
            story.append(self.cap_note(len(edges)))

    def risk_section(self, story: list) -> None:
        risk = self.sections.get("risk") or {}
        story.append(Paragraph("Risk Assessment", self.h1))
        assessments = risk.get("assessments", []) if isinstance(risk, dict) else []
        latest = risk.get("latest") if isinstance(risk, dict) else None
        if latest:
            components = latest.get("components", {}) if isinstance(latest, dict) else {}
            story.append(
                self.kv_table(
                    [
                        ("Latest score", latest.get("score")),
                        ("Latest band", latest.get("band")),
                        ("Formula", latest.get("formula_version")),
                        ("Severity (S)", components.get("severity")),
                        ("Visibility (V)", components.get("visibility")),
                        ("User control (U)", components.get("user_control")),
                        ("Evidence confidence (E)", components.get("evidence_confidence")),
                        ("Computed at", latest.get("computed_at")),
                    ]
                )
            )
        if not assessments:
            story.append(self.no_data())
            return
        story.append(
            self.data_table(
                ["Score", "Band", "Status", "Formula", "Computed at"],
                [
                    [
                        a.get("score"),
                        a.get("band"),
                        a.get("status"),
                        a.get("formula_version"),
                        (a.get("computed_at") or "")[:19],
                    ]
                    for a in assessments[:MAX_ROWS]
                ],
            )
        )
        if len(assessments) > MAX_ROWS:
            story.append(self.cap_note(len(assessments)))

    def recommendations_section(self, story: list) -> None:
        recs = self.sections.get("recommendations") or {}
        story.append(Paragraph("Recommendations", self.h1))
        items = recs.get("items", []) if isinstance(recs, dict) else []
        if not items:
            story.append(self.no_data())
            return
        story.append(
            self.kv_table(
                [
                    ("Total recommendations", recs.get("total")),
                    ("Open", recs.get("open")),
                    ("By status", recs.get("by_status")),
                    ("By priority", recs.get("by_priority")),
                ]
            )
        )
        shown = items[:MAX_ROWS]
        story.append(
            self.data_table(
                ["Title", "Source", "Status", "Priority", "BPS score"],
                [
                    [
                        r.get("title"),
                        r.get("source_type"),
                        r.get("status"),
                        r.get("priority"),
                        r.get("bps_score"),
                    ]
                    for r in shown
                ],
            )
        )
        if len(items) > MAX_ROWS:
            story.append(self.cap_note(len(items)))

    def risk_trend_section(self, story: list) -> None:
        trend = self.sections.get("risk_trend") or {}
        story.append(Paragraph("Risk Trend", self.h1))
        rows = trend.get("assessments", []) if isinstance(trend, dict) else []
        story.append(
            self.kv_table(
                [
                    ("First TRS score", trend.get("first_score")),
                    ("Latest TRS score", trend.get("latest_score")),
                    ("Change", trend.get("delta")),
                ]
            )
        )
        if not rows:
            story.append(self.no_data())
            return
        story.append(
            self.data_table(
                ["Score", "Band", "Computed at"],
                [
                    [r.get("score"), r.get("band"), (r.get("computed_at") or "")[:19]]
                    for r in rows[:MAX_ROWS]
                ],
            )
        )
        if len(rows) > MAX_ROWS:
            story.append(self.cap_note(len(rows)))

    def narrative_section(self, story: list) -> None:
        """Batch 26.12: the unified report's narrative — meaning,
        issues, causes and prioritised actions, in the org's
        language (same font rule as the executive summary). Reports
        without a ``narrative`` key render nothing, no error."""
        narrative = self.sections.get("narrative")
        if not isinstance(narrative, dict):
            return
        lang = "vi" if (self.language == "vi" and self.font_ok) else "en"
        ai_generated = narrative.get("ai_generated", {})
        is_ai = bool(ai_generated.get(lang)) if isinstance(ai_generated, dict) else False
        story.append(
            Paragraph("Nhận định tổng hợp" if lang == "vi" else "Unified narrative", self.h1)
        )
        if is_ai:
            story.append(self.p("Trả lời bởi AI" if lang == "vi" else "AI-generated"))
        meaning = narrative.get("meaning", {})
        text = meaning.get(lang) if isinstance(meaning, dict) else None
        if text:
            if not self.font_ok:
                text = str(text).replace("→", "->")
            for para in str(text).split("\n\n"):
                para = para.strip()
                if para:
                    story.append(Paragraph(escape(para).replace("\n", "<br/>"), self.body))
        issues = narrative.get("issues", {})
        items = issues.get(lang) if isinstance(issues, dict) else None
        if isinstance(items, list) and items:
            story.append(Paragraph("Vấn đề" if lang == "vi" else "Issues", self.h2))
            story.append(
                self.data_table(
                    [
                        "Severity" if lang == "en" else "Mức độ",
                        "Where" if lang == "en" else "Ở đâu",
                        "Issue" if lang == "en" else "Vấn đề",
                    ],
                    [
                        [
                            item.get("severity"),
                            item.get("where"),
                            item.get("text"),
                        ]
                        for item in items[:MAX_ROWS]
                        if isinstance(item, dict)
                    ],
                )
            )
            if len(items) > MAX_ROWS:
                story.append(self.cap_note(len(items)))
        causes = narrative.get("causes", {})
        cause_items = causes.get(lang) if isinstance(causes, dict) else None
        if isinstance(cause_items, list) and cause_items:
            story.append(Paragraph("Nguyên nhân" if lang == "vi" else "Causes", self.h2))
            for item in cause_items[:MAX_ROWS]:
                if isinstance(item, dict):
                    text = f"{item.get('evidence')}: {item.get('text')}"
                    if not self.font_ok:
                        text = text.replace("→", "->")
                    story.append(self.p(text))
            if len(cause_items) > MAX_ROWS:
                story.append(self.cap_note(len(cause_items)))
        actions = narrative.get("actions", [])
        if isinstance(actions, list) and actions:
            story.append(
                Paragraph("Đề xuất ưu tiên" if lang == "vi" else "Prioritised actions", self.h2)
            )
            rows = []
            for action in actions[:MAX_ROWS]:
                if not isinstance(action, dict):
                    continue
                title = action.get("title", {})
                impact = action.get("expected_impact", {})
                rows.append(
                    [
                        title.get(lang) if isinstance(title, dict) else None,
                        impact.get(lang) if isinstance(impact, dict) else None,
                        action.get("bps_score"),
                    ]
                )
            story.append(
                self.data_table(
                    [
                        "Title" if lang == "en" else "Tiêu đề",
                        "Expected impact" if lang == "en" else "Kết quả kỳ vọng",
                        "BPS",
                    ],
                    rows,
                )
            )
            if len(actions) > MAX_ROWS:
                story.append(self.cap_note(len(actions)))

    def progress_section(self, story: list) -> None:
        """Batch 26.12: the unified report's progress comparison
        with the previous unified report. No previous report prints
        the honest note instead of invented deltas."""
        progress = self.sections.get("progress")
        if not isinstance(progress, dict):
            return
        lang = "vi" if (self.language == "vi" and self.font_ok) else "en"
        story.append(Paragraph("Tiến triển" if lang == "vi" else "Progress", self.h1))
        if not progress.get("previous_report_id"):
            story.append(
                self.p(
                    "Chưa có báo cáo tổng hợp trước đó để so sánh."
                    if lang == "vi"
                    else "No previous unified report to compare with."
                )
            )
            return
        metrics = progress.get("metrics", {})
        if not isinstance(metrics, dict) or not metrics:
            story.append(self.no_data())
            return
        story.append(
            self.data_table(
                [
                    "Metric" if lang == "en" else "Chỉ số",
                    "Previous" if lang == "en" else "Trước đó",
                    "Current" if lang == "en" else "Hiện tại",
                    "Change" if lang == "en" else "Thay đổi",
                ],
                [
                    [key, value.get("previous"), value.get("current"), value.get("delta")]
                    for key, value in metrics.items()
                    if isinstance(value, dict)
                ],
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
            self.summary_section(story)
            self.executive_summary_section(story)
            self.audit_section(story)
            self.findings_section(story)
            self.journey_section(story)
            self.mining_section(story)
            self.risk_section(story)
            self.recommendations_section(story)
        elif report_type == ReportType.UNIFIED:
            self.summary_section(story)
            self.narrative_section(story)
            self.progress_section(story)
            self.audit_section(story)
            self.findings_section(story)
            self.journey_section(story)
            self.mining_section(story)
            self.risk_section(story)
            self.recommendations_section(story)
        else:  # improvement_progress
            self.summary_section(story)
            self.findings_section(story)
            self.recommendations_section(story)
            self.risk_trend_section(story)
        story.append(Spacer(1, 6 * mm))
        story.append(
            Paragraph(
                "Data source: stored TrustCheckout report snapshot — the same "
                "data as the JSON/CSV exports. Generated by TrustCheckout.",
                self.small,
            )
        )
        return story


def build_pdf(report: Report, language: str = "en") -> tuple[str, bytes]:
    """Return (filename, PDF bytes) for a stored report. ``language``
    is the org's default language ("vi" or "en"); the executive
    summary uses it when the DejaVu font is available, else English."""
    builder = _Builder(report, language=language)
    short_id = str(report.id)[:8]
    filename = f"report_{report.report_type.value}_{short_id}.pdf"
    buffer = io.BytesIO()
    title = report.title or "TrustCheckout Report"

    def footer(canvas, doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawString(
            20 * mm,
            12 * mm,
            f"TrustCheckout — {title[:60]}",
        )
        canvas.drawRightString(190 * mm, 12 * mm, f"Page {doc.page}")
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
