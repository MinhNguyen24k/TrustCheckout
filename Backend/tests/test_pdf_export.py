"""PDF report export tests.

A generated PDF must be a valid PDF file whose extracted text contains
the real snapshot data — the report label, the organisation name and
real numbers (funnel conversion, TRS score) — and a report whose
sections are empty must render "No data" instead of failing. JSON and
CSV exports are re-checked here so the new format did not disturb them.
"""

from __future__ import annotations

import io

import pytest
from pypdf import PdfReader

from tests.conftest import authed_org, create_website
from tests.test_reports import _full_fixture, _generate, _generate_unified, _reports_url


def _pdf_text(pdf_bytes: bytes) -> str:
    reader = PdfReader(io.BytesIO(pdf_bytes))
    assert len(reader.pages) >= 1
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def _export(client, org_id, report_id, fmt="pdf"):
    response = client.get(_reports_url(org_id) + f"/{report_id}/export", params={"format": fmt})
    assert response.status_code == 200, response.text
    return response


def test_pdf_management_summary_contains_real_data(client, monkeypatch):
    org, website, risk, recs, _ = _full_fixture(client, monkeypatch)
    report = _generate(
        client, org["id"], report_type="management_summary", website_id=website["id"]
    ).json()
    pdf = _export(client, org["id"], report["id"])
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert "attachment" in pdf.headers["content-disposition"]
    assert pdf.headers["content-disposition"].endswith('.pdf"')
    assert pdf.content.startswith(b"%PDF")
    assert len(pdf.content) > 2000
    text = _pdf_text(pdf.content)
    assert "Management Summary" in text
    assert org["name"] in text
    assert website["name"] in text
    # Real numbers from the fixture snapshot, formatted for readers:
    # overall funnel conversion 20% (2 of 10 sessions completed) and
    # the TRS score to one decimal place.
    assert "20%" in text
    assert f"{risk['score']:.1f}".rstrip("0").rstrip(".") in text
    assert "trs_score" not in text
    assert "%%" not in text
    # JSON and CSV exports of the same report still work.
    assert _export(client, org["id"], report["id"], "json").json()["id"] == report["id"]
    assert _export(client, org["id"], report["id"], "csv").status_code == 200


@pytest.mark.parametrize(
    "report_type,needs_website",
    [
        ("audit", True),
        ("dark_pattern_findings", True),
        ("customer_journey", True),
        ("process_mining", True),
        ("risk_assessment", True),
        ("management_summary", True),
        ("improvement_progress", True),
        ("management_summary", False),
        ("improvement_progress", False),
    ],
)
def test_pdf_every_report_type(client, monkeypatch, report_type, needs_website):
    org, website, _, _, _ = _full_fixture(client, monkeypatch)
    kwargs: dict = {"report_type": report_type}
    if needs_website:
        kwargs["website_id"] = website["id"]
    report = _generate(client, org["id"], **kwargs).json()
    pdf = _export(client, org["id"], report["id"])
    assert pdf.content.startswith(b"%PDF"), report_type
    assert len(pdf.content) > 1000, report_type
    assert report["label"] in _pdf_text(pdf.content), report_type


def test_pdf_empty_sections_render_no_data(client, monkeypatch):
    """A fresh website with no audits, findings, events or risk
    assessments: the PDF must still generate and say there is no data
    instead of failing or inventing numbers."""
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    report = _generate(
        client, org["id"], report_type="risk_assessment", website_id=website["id"]
    ).json()
    assert report["summary"]["latest_score"] is None
    pdf = _export(client, org["id"], report["id"])
    assert pdf.content.startswith(b"%PDF")
    text = _pdf_text(pdf.content)
    assert "Chưa có dữ liệu" in text
    assert "Đánh giá rủi ro" in text


def test_pdf_unknown_format_still_422(client, monkeypatch):
    org, website, _, _, _ = _full_fixture(client, monkeypatch)
    report = _generate(client, org["id"], report_type="audit", website_id=website["id"]).json()
    response = client.get(
        _reports_url(org["id"]) + f"/{report['id']}/export", params={"format": "xml"}
    )
    assert response.status_code == 422, response.text


def test_pdf_management_summary_executive_summary_vi(client, monkeypatch):
    """Batch #18: the org default language is vi, so the PDF carries
    the Vietnamese executive summary at the top."""
    org, website, risk, recs, _ = _full_fixture(client, monkeypatch)
    report = _generate(
        client, org["id"], report_type="management_summary", website_id=website["id"]
    ).json()
    pdf = _export(client, org["id"], report["id"])
    text = _pdf_text(pdf.content)
    assert "Tóm tắt điều hành" in text
    assert "Điểm rủi ro tổng thể là" in text
    assert "Ưu tiên làm trước:" in text


def test_pdf_management_summary_executive_summary_en_when_org_language_en(client, monkeypatch):
    """Batch #18: with the org language set to en, the PDF executive
    summary is English instead."""
    org, website, _, _, _ = _full_fixture(client, monkeypatch)
    updated = client.patch(
        f"/api/v1/organizations/{org['id']}/settings",
        json={"default_language": "en"},
    )
    assert updated.status_code == 200, updated.text
    report = _generate(
        client, org["id"], report_type="management_summary", website_id=website["id"]
    ).json()
    pdf = _export(client, org["id"], report["id"])
    text = _pdf_text(pdf.content)
    assert "Executive summary" in text
    assert "The overall risk score is" in text
    assert "Do first:" in text


def test_pdf_management_summary_without_executive_summary_still_builds():
    """Batch #18: a report created before this batch has no
    ``executive_summary`` key — the PDF must still build (the section
    is skipped, no error)."""
    import uuid
    from datetime import UTC, datetime

    from app.models.reports import Report, ReportType
    from app.services import pdf_export

    report = Report(
        organization_id=uuid.uuid4(),
        report_type=ReportType.MANAGEMENT_SUMMARY,
        title="Management Summary",
        status="generated",
        content={
            "label": "Management Summary",
            "organization": {"name": "Old Org"},
            "sections": {},
        },
        summary={},
        scope={},
        generated_at=datetime.now(UTC),
    )
    _, pdf_bytes = pdf_export.build_pdf(report, language="vi")
    assert pdf_bytes.startswith(b"%PDF")
    text = _pdf_text(pdf_bytes)
    assert "Management Summary" in text
    assert "Tóm tắt điều hành" not in text


def test_pdf_unified_vietnamese_core_first(client, monkeypatch):
    """Batch 26.17: a Vietnamese unified PDF opens with the core
    conclusion and actions, then key metrics/evidence, with
    methodology and limitations at the end — no English metadata,
    raw summary keys or double percent signs."""
    org, website, _, _, _ = _full_fixture(client, monkeypatch)
    report = _generate_unified(client, org["id"], website["id"])
    pdf = _export(client, org["id"], report["id"])
    text = _pdf_text(pdf.content)
    assert "Báo cáo tổng hợp" in text
    assert "Kết luận cốt lõi" in text
    assert "Việc cần làm trước" in text
    assert "Chỉ số chính" in text
    assert "Phương pháp và hạn chế" in text
    assert text.index("Kết luận cốt lõi") < text.index("Chỉ số chính")
    assert text.index("Chỉ số chính") < text.index("Phương pháp và hạn chế")
    assert "Methodology" not in text
    assert "trs_score" not in text
    assert "%%" not in text
    assert "rises above" not in text
    assert "tăng lên trên" not in text


def test_pdf_premium_snapshot_management_and_staff(client, tmp_path):
    """Batch 26.63: PDF renders the stored Premium current state and
    solutions; staff PDF also has standard/actual/transition tables."""
    from tests.test_process_premium import (
        _base,
        _put_step_configs,
        _seed_events,
        _user_id,
    )
    from tests.test_process_premium import (
        _setup as premium_setup,
    )
    from tests.test_reports import _generate

    org, website, owner_email = premium_setup(client, tmp_path, premium_enabled=True)
    owner_id = _user_id(tmp_path, owner_email)
    _put_step_configs(
        client,
        _base(org, website),
        [
            {"activity": "Product Viewed", "sort_order": 0},
            {"activity": "Added to Cart", "sort_order": 1},
            {
                "activity": "Checkout Started",
                "sort_order": 2,
                "sla_minutes": 5,
                "cost_per_case": 100,
                "owner_user_id": owner_id,
            },
            {"activity": "Order Completed", "sort_order": 3},
        ],
    )
    _seed_events(
        tmp_path,
        org,
        website,
        [
            {"case_id": "c1", "activity": "Product Viewed", "minutes": 0},
            {"case_id": "c1", "activity": "Added to Cart", "minutes": 1},
            {"case_id": "c1", "activity": "Checkout Started", "minutes": 61},
            {
                "case_id": "c1",
                "activity": "Order Completed",
                "minutes": 62,
                "attributes": {"revenue": 200000},
            },
            {"case_id": "c2", "activity": "Product Viewed", "minutes": 100},
            {"case_id": "c2", "activity": "Checkout Started", "minutes": 110},
        ],
    )
    report = _generate(
        client,
        org["id"],
        report_type="unified",
        website_id=website["id"],
        audience="management",
    ).json()
    url = _reports_url(org["id"]) + f"/{report['id']}/export"

    management = client.get(url, params={"format": "pdf", "audience": "management"})
    assert management.status_code == 200, management.text
    management_text = _pdf_text(management.content)
    assert "Cao cấp — Thực trạng hiện tại và Giải pháp" in management_text
    assert "Thực trạng hiện tại" in management_text
    assert "Giải pháp" in management_text
    assert "Tác động dự kiến theo kịch bản" in management_text
    assert "premium_process_comparison" not in management_text
    assert "skipped_standard_step" not in management_text
    assert "rớt" not in management_text

    staff = client.get(url, params={"format": "pdf", "audience": "staff"})
    assert staff.status_code == 200, staff.text
    staff_text = _pdf_text(staff.content)
    assert "Quy trình chuẩn" in staff_text
    assert "Quy trình thực tế" in staff_text
    assert "Chuyển bước thực tế" in staff_text
    assert "Bằng chứng" in staff_text
    assert "Nguyên nhân khả thi" in staff_text
    assert "Cách đo lại" in staff_text
    assert owner_email.split("@")[0] in staff_text or "Người phụ trách" in staff_text
