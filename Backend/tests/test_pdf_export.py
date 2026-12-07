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
from tests.test_reports import _full_fixture, _generate, _reports_url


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
    # Real numbers from the fixture snapshot: overall funnel conversion
    # 0.2 (2 of 10 sessions completed) and the TRS score computed by
    # _full_fixture (risk computed before the findings were confirmed).
    assert "0.2" in text
    assert str(risk["score"]) in text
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
    assessments: the PDF must still generate and say "No data"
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
    assert "No data" in text
    assert "Risk Assessment" in text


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
