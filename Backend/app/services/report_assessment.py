"""Per-section verdicts for reports (batch 26.32).

Derived only from the stored snapshot: each evidence section gets a
good / watch / bad / no_data verdict, a severity, the concrete
problems found in that section and step-by-step fixes. Thresholds
are TrustCheckout's internal reading aids, stated as such — not
industry benchmarks. Old snapshots get the same verdicts computed
at render time, so no migration is needed.
"""

from __future__ import annotations

ACTIVITY_VI = {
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


def _num(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _act(name: object, lang: str) -> str:
    text = str(name or "—")
    return ACTIVITY_VI.get(text, text) if lang == "vi" else text


def _verdict(verdict: str, severity: str, vi: dict, en: dict) -> dict:
    return {"verdict": verdict, "severity": severity, "vi": vi, "en": en}


def _audit(section: dict, findings: dict | None = None) -> dict:
    jobs = section.get("jobs") or []
    # Batch 26.88: browser-extension / HTML scans are detection
    # runs, not full audit jobs. Saying "no page has been scanned"
    # while findings exist is wrong; the honest verdict is that
    # coverage is limited to the pages actually scanned.
    findings_total = int((findings or {}).get("total") or 0)
    if not jobs and findings_total:
        return _verdict(
            "watch",
            "medium",
            {
                "conclusion": "Chưa có kiểm toán toàn website trong báo cáo; "
                f"kết quả hiện dựa trên các lượt quét trang đã ghi nhận {findings_total} "
                "phát hiện, nên chưa bao phủ các trang chưa quét.",
                "problems": ["Chưa kiểm toán toàn bộ website."],
                "steps": [
                    "Quét thêm các trang bán hàng và thanh toán còn lại bằng tiện ích "
                    "trình duyệt hoặc dán/tải HTML.",
                    "Xác nhận hoặc bác bỏ từng phát hiện, rồi tạo lại báo cáo.",
                ],
            },
            {
                "conclusion": "No full-website audit is in this report; results rest "
                f"on page scans that recorded {findings_total} findings, so unscanned "
                "pages are not covered.",
                "problems": ["The whole website has not been audited."],
                "steps": [
                    "Scan the remaining sales and checkout pages with the browser "
                    "extension or paste/upload their HTML.",
                    "Confirm or dismiss each finding, then regenerate the report.",
                ],
            },
        )
    failed = int(section.get("pages_failed") or 0)
    pages = int(section.get("pages_collected") or 0)
    if not jobs:
        return _verdict(
            "no_data",
            "none",
            {
                "conclusion": "Chưa có lần kiểm toán nào trong báo cáo, nên chưa kết luận được "
                "website sạch hay có vấn đề.",
                "problems": ["Chưa quét trang nào."],
                "steps": [
                    "Chạy quét bằng tiện ích trình duyệt hoặc dán/tải HTML của trang thanh toán.",
                    "Xác nhận hoặc bác bỏ từng phát hiện, rồi tạo lại báo cáo.",
                ],
            },
            {
                "conclusion": "No audit run is in this report, so nothing can be concluded yet.",
                "problems": ["No page has been scanned."],
                "steps": [
                    "Scan with the browser extension or paste/upload the checkout page HTML.",
                    "Confirm or dismiss each finding, then regenerate the report.",
                ],
            },
        )
    if failed:
        return _verdict(
            "watch",
            "medium",
            {
                "conclusion": f"Đã quét {pages} trang nhưng {failed} trang lỗi — kết quả chưa "
                "bao phủ toàn bộ.",
                "problems": [f"{failed} trang không quét được."],
                "steps": [
                    "Mở lại các trang lỗi, kiểm tra đăng nhập/chặn bot/lỗi tải trang.",
                    "Quét lại các trang đó và tạo báo cáo mới.",
                ],
            },
            {
                "conclusion": (
                    f"{pages} pages scanned but {failed} failed — coverage is incomplete."
                ),
                "problems": [f"{failed} pages could not be scanned."],
                "steps": [
                    "Reopen the failed pages and check login, bot blocking or load errors.",
                    "Rescan them and regenerate the report.",
                ],
            },
        )
    return _verdict(
        "good",
        "low",
        {
            "conclusion": f"Đã quét {pages} trang, không trang nào lỗi.",
            "problems": [],
            "steps": ["Quét lại định kỳ và sau mỗi lần sửa trang thanh toán."],
        },
        {
            "conclusion": f"{pages} pages scanned with no failures.",
            "problems": [],
            "steps": ["Rescan regularly and after every checkout change."],
        },
    )


def _findings(section: dict) -> dict:
    total = int(section.get("total") or 0)
    by_status = section.get("by_status") or {}
    by_sev = section.get("by_severity") or {}
    confirmed = int(by_status.get("confirmed") or 0)
    unreviewed = int(by_status.get("unreviewed") or 0)
    high = int(by_sev.get("high") or 0) + int(by_sev.get("critical") or 0)
    if total == 0:
        return _verdict(
            "good",
            "low",
            {
                "conclusion": "Không ghi nhận mẫu dark pattern nào trong dữ liệu đã quét.",
                "problems": [],
                "steps": ["Tiếp tục quét các trang mới và trang thanh toán sau mỗi thay đổi."],
            },
            {
                "conclusion": "No dark pattern was recorded in the scanned data.",
                "problems": [],
                "steps": ["Keep scanning new pages and the checkout after each change."],
            },
        )
    if confirmed:
        sev = "high" if high else "medium"
        return _verdict(
            "bad",
            sev,
            {
                "conclusion": f"Có {confirmed} phát hiện đã xác nhận cần xử lý"
                + (f", trong đó {high} ở mức cao." if high else "."),
                "problems": [f"{confirmed} phát hiện đã xác nhận chưa được sửa."]
                + ([f"{unreviewed} phát hiện chưa xem xét."] if unreviewed else []),
                "steps": [
                    "Mở từng phát hiện đã xác nhận, xem trang và nội dung bị gắn cờ.",
                    "Sửa nội dung cho minh bạch (số liệu thật, bỏ ép buộc/gây hiểu lầm) "
                    "hoặc gỡ bỏ.",
                    "Quét lại trang để xác nhận phát hiện không còn xuất hiện.",
                ],
            },
            {
                "conclusion": f"{confirmed} confirmed findings need fixing"
                + (f", {high} of them high severity." if high else "."),
                "problems": [f"{confirmed} confirmed findings are not fixed yet."]
                + ([f"{unreviewed} findings are unreviewed."] if unreviewed else []),
                "steps": [
                    "Open each confirmed finding and check the flagged page and wording.",
                    "Make the wording transparent (real numbers, no pressure or misleading "
                    "claims) or remove it.",
                    "Rescan the page to confirm the finding is gone.",
                ],
            },
        )
    return _verdict(
        "watch",
        "medium" if unreviewed else "low",
        {
            "conclusion": f"Có {total} phát hiện nhưng chưa cái nào được xác nhận.",
            "problems": [f"{unreviewed} phát hiện chưa xem xét."] if unreviewed else [],
            "steps": [
                "Xem xét từng phát hiện: xác nhận nếu đúng, bác bỏ nếu báo sai.",
                "Tạo lại báo cáo sau khi xem xét để điểm rủi ro phản ánh đúng.",
            ],
        },
        {
            "conclusion": f"{total} findings recorded, none confirmed yet.",
            "problems": [f"{unreviewed} findings are unreviewed."] if unreviewed else [],
            "steps": [
                "Review each finding: confirm if real, dismiss if a false positive.",
                "Regenerate the report after reviewing so the risk score is accurate.",
            ],
        },
    )


def _journey(section: dict | None) -> dict:
    if not section:
        return _verdict(
            "no_data",
            "none",
            {
                "conclusion": "Chưa có dữ liệu hành trình (báo cáo toàn tổ chức hoặc chưa nhập "
                "sự kiện).",
                "problems": ["Không xác định được bước khách không tiếp tục."],
                "steps": [
                    "Chọn một website và nhập dữ liệu sự kiện (CSV) hoặc kết nối nguồn sự kiện.",
                    "Tạo lại báo cáo để xem phễu mua hàng.",
                ],
            },
            {
                "conclusion": "No journey data (org-wide report or no events imported).",
                "problems": ["Drop-off steps cannot be measured."],
                "steps": [
                    "Pick a website and import event data (CSV) or connect an event source.",
                    "Regenerate the report to see the purchase funnel.",
                ],
            },
        )
    totals = section.get("totals") or {}
    sessions = int(totals.get("total_sessions") or 0)
    completed = int(totals.get("completed_sessions") or 0)
    funnel = section.get("funnel") or []
    conv = _num(funnel[-1].get("overall_conversion")) if funnel else None
    if conv is None and sessions:
        conv = completed / sessions
    top = (section.get("abandonment") or {}).get("top_abandonment_step")
    if not sessions or conv is None:
        return _verdict(
            "no_data",
            "none",
            {
                "conclusion": "Chưa có phiên khách hàng nào trong dữ liệu.",
                "problems": ["Không đo được tỉ lệ hoàn tất đơn."],
                "steps": [
                    "Nhập dữ liệu sự kiện có các bước xem sản phẩm → hoàn tất đơn.",
                    "Tạo lại báo cáo.",
                ],
            },
            {
                "conclusion": "No customer sessions in the data yet.",
                "problems": ["Order completion cannot be measured."],
                "steps": [
                    "Import event data covering product view to order completion.",
                    "Regenerate the report.",
                ],
            },
        )
    pct = round(conv * 100, 1)
    verdict, sev = (
        ("good", "low") if conv >= 0.5 else ("watch", "medium") if conv >= 0.25 else ("bad", "high")
    )
    top_vi, top_en = _act(top, "vi"), _act(top, "en")
    return _verdict(
        verdict,
        sev,
        {
            "conclusion": f"{completed}/{sessions} phiên hoàn tất đơn ({pct}%)."
            + (f" Khách không tiếp tục nhiều nhất ở bước {top_vi}." if top else ""),
            "problems": [f"Bước khách không tiếp tục nhiều nhất: {top_vi}."] if top else [],
            "steps": (
                [
                    f"Kiểm tra bước {top_vi}: tốc độ tải, form, chi phí chưa rõ, lỗi thanh toán.",
                    "Sửa điểm vướng nhất ở bước đó trước, rồi đo lại phễu sau một kỳ dữ liệu mới.",
                ]
                if top
                else ["Duy trì trải nghiệm hiện tại và theo dõi phễu theo kỳ."]
            ),
        },
        {
            "conclusion": f"{completed}/{sessions} sessions completed an order ({pct}%)."
            + (f" Largest drop-off: {top_en}." if top else ""),
            "problems": [f"Largest drop-off step: {top_en}."] if top else [],
            "steps": (
                [
                    f"Inspect the {top_en} step: load speed, forms, unclear costs, payment errors.",
                    "Fix the worst friction there first, then re-measure the funnel on new data.",
                ]
                if top
                else ["Keep the current experience and track the funnel each period."]
            ),
        },
    )


def _mining(section: dict | None) -> dict:
    if not section:
        return _verdict(
            "no_data",
            "none",
            {
                "conclusion": "Chưa có dữ liệu khai phá quy trình.",
                "problems": ["Không biết khách có đi đúng luồng chuẩn hay không."],
                "steps": ["Nhập dữ liệu sự kiện cho một website rồi tạo lại báo cáo."],
            },
            {
                "conclusion": "No process-mining data yet.",
                "problems": ["Whether customers follow the standard flow is unknown."],
                "steps": ["Import event data for a website and regenerate the report."],
            },
        )
    conf = section.get("conformance") or {}
    fitness = _num(conf.get("overall_fitness"))
    conforming = int(conf.get("conforming_cases") or 0)
    non = int(conf.get("non_conforming_cases") or 0)
    slowest = ((section.get("bottlenecks") or {}).get("slowest_transition")) or {}
    if fitness is None or conforming + non == 0:
        return _verdict(
            "no_data",
            "none",
            {
                "conclusion": "Chưa đủ trường hợp để đánh giá quy trình.",
                "problems": ["Không có trường hợp nào để so với luồng chuẩn."],
                "steps": ["Nhập thêm dữ liệu sự kiện rồi tạo lại báo cáo."],
            },
            {
                "conclusion": "Not enough cases to assess the process.",
                "problems": ["No cases to compare with the standard flow."],
                "steps": ["Import more event data and regenerate the report."],
            },
        )
    pct = round(fitness * 100, 1)
    verdict, sev = (
        ("good", "low")
        if fitness >= 0.9
        else ("watch", "medium")
        if fitness >= 0.7
        else ("bad", "high")
    )
    slow_vi = slow_en = ""
    if slowest:
        mins = _num(slowest.get("median_seconds"))
        wait_vi = f" (chờ trung vị {round(mins / 60, 1)} phút)" if mins else ""
        wait_en = f" (median wait {round(mins / 60, 1)} min)" if mins else ""
        slow_vi = (
            f" Chuyển đổi chậm nhất: {_act(slowest.get('from_activity'), 'vi')} → "
            f"{_act(slowest.get('to_activity'), 'vi')}{wait_vi}."
        )
        slow_en = (
            f" Slowest transition: {_act(slowest.get('from_activity'), 'en')} → "
            f"{_act(slowest.get('to_activity'), 'en')}{wait_en}."
        )
    return _verdict(
        verdict,
        sev,
        {
            "conclusion": f"Độ phù hợp quy trình {pct}% — {conforming} trường hợp đúng luồng "
            f"chuẩn, {non} trường hợp lệch.{slow_vi}",
            "problems": [f"{non} trường hợp lệch luồng chuẩn."] if non else [],
            "steps": [
                "Xem các biến thể lệch phổ biến nhất trong bảng chi tiết để biết khách bỏ qua "
                "bước nào.",
                "Kiểm tra chuyển đổi chậm nhất: trang tải chậm, chờ xác nhận hay form dài.",
                "Sửa nguyên nhân chính rồi đo lại ở kỳ dữ liệu tiếp theo.",
            ],
        },
        {
            "conclusion": f"Process fitness {pct}% — {conforming} cases follow the standard "
            f"flow, {non} deviate.{slow_en}",
            "problems": [f"{non} cases deviate from the standard flow."] if non else [],
            "steps": [
                "Check the most common deviating variants in the detail table to see which "
                "step is skipped.",
                "Inspect the slowest transition: slow page, confirmation wait or long form.",
                "Fix the main cause and re-measure on the next data period.",
            ],
        },
    )


def _risk(section: dict) -> dict:
    latest = section.get("latest") or {}
    score = _num(latest.get("score"))
    band = str(latest.get("band") or "")
    if score is None:
        return _verdict(
            "no_data",
            "none",
            {
                "conclusion": "Chưa tính điểm rủi ro cho website này.",
                "problems": ["Chưa có điểm để đánh giá mức nghiêm trọng."],
                "steps": [
                    "Quét website, xác nhận phát hiện, rồi tính điểm rủi ro.",
                    "Tạo lại báo cáo.",
                ],
            },
            {
                "conclusion": "No risk score has been computed for this website.",
                "problems": ["No score to judge severity."],
                "steps": [
                    "Scan the website, confirm findings, then compute the risk score.",
                    "Regenerate the report.",
                ],
            },
        )
    band_vi = {"low": "thấp", "medium": "trung bình", "high": "cao", "critical": "rất cao"}.get(
        band, band
    )
    band_en = {"low": "low", "medium": "medium", "high": "high", "critical": "very high"}.get(
        band, band
    )
    verdict = "good" if band == "low" else "watch" if band == "medium" else "bad"
    sev = {"low": "low", "medium": "medium", "high": "high", "critical": "high"}.get(band, "medium")
    comps = latest.get("components") or {}
    worst = max(
        ((k, _num(v)) for k, v in comps.items() if _num(v) is not None),
        key=lambda kv: kv[1],
        default=None,
    )
    comp_vi = {
        "severity": "mức nghiêm trọng",
        "visibility": "mức hiển thị",
        "user_control": "quyền kiểm soát của người dùng",
        "evidence_confidence": "độ tin cậy bằng chứng",
    }
    comp_en = {
        "severity": "severity",
        "visibility": "visibility",
        "user_control": "user control",
        "evidence_confidence": "evidence confidence",
    }
    return _verdict(
        verdict,
        sev,
        {
            "conclusion": f"Điểm rủi ro {round(score, 1)}/100 — mức {band_vi}."
            + (
                f" Yếu tố cao nhất: {comp_vi.get(worst[0], worst[0])} ({round(worst[1], 1)})."
                if worst
                else ""
            ),
            "problems": [f"Rủi ro minh bạch ở mức {band_vi}."]
            if band in ("high", "critical")
            else [],
            "steps": [
                "Xử lý các phát hiện đã xác nhận trước (phần Phát hiện dark pattern).",
                "Cải thiện bước khách không tiếp tục nhiều nhất trong hành trình khách hàng.",
                "Quét lại và tính lại điểm để kiểm chứng mức giảm.",
            ],
        },
        {
            "conclusion": f"Risk score {round(score, 1)}/100 — {band_en}."
            + (
                f" Highest component: {comp_en.get(worst[0], worst[0])} ({round(worst[1], 1)})."
                if worst
                else ""
            ),
            "problems": [f"Transparency risk is {band_en}."]
            if band in ("high", "critical")
            else [],
            "steps": [
                "Fix confirmed findings first (Dark-pattern findings section).",
                "Improve the largest drop-off step in the customer journey.",
                "Rescan and recompute the score to verify the improvement.",
            ],
        },
    )


def _recommendations(section: dict) -> dict:
    total = int(section.get("total") or 0)
    open_count = int(section.get("open") or 0)
    by_priority = section.get("by_priority") or {}
    high = int(by_priority.get("high") or 0) + int(by_priority.get("critical") or 0)
    if total == 0:
        return _verdict(
            "no_data",
            "none",
            {
                "conclusion": "Chưa có khuyến nghị nào.",
                "problems": ["Chưa có việc cải thiện được đề xuất."],
                "steps": ["Quét website và nhập dữ liệu hành trình, rồi tạo khuyến nghị."],
            },
            {
                "conclusion": "No recommendations yet.",
                "problems": ["No improvement work has been proposed."],
                "steps": ["Scan the website, import journey data, then generate recommendations."],
            },
        )
    if open_count == 0:
        return _verdict(
            "good",
            "low",
            {
                "conclusion": f"Toàn bộ {total} khuyến nghị đã đóng.",
                "problems": [],
                "steps": ["Tạo khuyến nghị mới sau lần quét/dữ liệu kỳ tiếp theo."],
            },
            {
                "conclusion": f"All {total} recommendations are closed.",
                "problems": [],
                "steps": ["Generate new recommendations after the next scan/data period."],
            },
        )
    verdict, sev = ("bad", "high") if high else ("watch", "medium")
    return _verdict(
        verdict,
        sev,
        {
            "conclusion": f"Còn {open_count}/{total} khuyến nghị đang mở"
            + (f", {high} ở ưu tiên cao." if high else "."),
            "problems": [f"{open_count} khuyến nghị chưa hoàn thành."],
            "steps": [
                "Duyệt và giao việc theo thứ tự điểm BPS từ cao xuống thấp.",
                "Hoàn thành từng việc, quét/đo lại, rồi đóng khuyến nghị kèm bằng chứng.",
            ],
        },
        {
            "conclusion": f"{open_count}/{total} recommendations are still open"
            + (f", {high} high priority." if high else "."),
            "problems": [f"{open_count} recommendations are unfinished."],
            "steps": [
                "Approve and assign work in BPS order, highest first.",
                "Finish each item, rescan/re-measure, then close it with evidence.",
            ],
        },
    )


def _premium(section: dict) -> dict:
    """Verdict for the stored Premium snapshot (batch 26.63).

    Derived only from the snapshot presentation, never from the
    organization's current plan: an old Premium report keeps its
    verdict after downgrade and an old non-Premium report has no
    section, hence no verdict.
    """
    presentation = section.get("presentation") if isinstance(section, dict) else None
    presentation = presentation if isinstance(presentation, dict) else {}
    status = section.get("status") if isinstance(section, dict) else None

    def localized(lang: str) -> dict:
        data = presentation.get(lang) if isinstance(presentation.get(lang), dict) else {}
        issues = data.get("issues") if isinstance(data.get("issues"), list) else []
        problems = [str(issue.get("title")) for issue in issues[:3] if issue.get("title")]
        steps: list[str] = []
        for issue in issues[:3]:
            actions = issue.get("actions") if isinstance(issue.get("actions"), list) else []
            if actions:
                steps.append(str(actions[0]))
            if issue.get("measure"):
                steps.append(str(issue["measure"]))
        conclusion = str(data.get("conclusion") or "")
        if not conclusion:
            conclusion = (
                "Chưa đủ dữ liệu Cao cấp trong bản lưu này."
                if lang == "vi"
                else "Not enough Premium data in this snapshot."
            )
        if status != "ready" and not steps:
            steps = [
                (
                    "Tạo báo cáo cho một website cụ thể, khai báo quy trình chuẩn "
                    "và thu dữ liệu sự kiện thật, rồi tạo lại báo cáo."
                    if lang == "vi"
                    else "Generate a report for one website, declare the standard "
                    "process and collect real event data, then regenerate the report."
                )
            ]
        return {"conclusion": conclusion, "problems": problems, "steps": steps}

    issues = []
    vi_data = presentation.get("vi") if isinstance(presentation.get("vi"), dict) else {}
    if isinstance(vi_data.get("issues"), list):
        issues = vi_data["issues"]
    if status != "ready":
        verdict, severity = "no_data", "none"
    elif not issues:
        verdict, severity = "good", "low"
    elif any(issue.get("severity") in ("high", "critical") for issue in issues):
        verdict, severity = "bad", "high"
    else:
        verdict, severity = "watch", "medium"
    return _verdict(verdict, severity, localized("vi"), localized("en"))


def section_assessments(content: dict) -> dict:
    """Verdicts for every evidence section present in the snapshot."""
    sections = content.get("sections") if isinstance(content, dict) else {}
    if not isinstance(sections, dict):
        sections = {}
    out: dict[str, dict] = {}
    if "audit" in sections:
        out["audit"] = _audit(sections.get("audit") or {}, sections.get("findings") or {})
    if "findings" in sections:
        out["findings"] = _findings(sections.get("findings") or {})
    if "journey" in sections:
        out["journey"] = _journey(sections.get("journey"))
    if "process_mining" in sections:
        out["process_mining"] = _mining(sections.get("process_mining"))
    if "risk" in sections:
        out["risk"] = _risk(sections.get("risk") or {})
    if "recommendations" in sections:
        out["recommendations"] = _recommendations(sections.get("recommendations") or {})
    if "premium_process_comparison" in sections:
        out["premium_process_comparison"] = _premium(
            sections.get("premium_process_comparison") or {}
        )
    return out


def report_audience(report) -> str:
    """Stored audience; old reports (pre-26.32) default to staff."""
    content = report.content if isinstance(report.content, dict) else {}
    scope = report.scope if isinstance(report.scope, dict) else {}
    audience = content.get("audience") or scope.get("audience")
    return audience if audience in ("management", "staff") else "staff"
