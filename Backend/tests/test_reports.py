"""Reports and Settings API tests (Phase 11, Workflows 10 + 11).

The end-to-end fixture is the Phase 9/10 one: a Phase 6 audit whose
auto-detection produced 10 findings (2 high, 6 medium, 2 low — one
per rule) over 4 scanned pages, and the Phase 8 10-case / 30-event
CSV import (funnel steps reached [10, 7, 5, 3, 2], overall
conversion 0.2, overall fitness ≈ 0.7133). A report must contain
exactly the numbers those inputs produce — nothing invented — and
its stored snapshot must not change when later data changes.
"""

from __future__ import annotations

import csv
import io
import json
import re

import pytest

from app.services.report_service import (
    CATEGORY_LABELS,
    IMT_VIOLATIONS_PUBLISHED,
    build_executive_summary,
)
from tests.conftest import authed_org, create_website, login, register_verified, unique_email
from tests.test_recommendations import _confirm_findings
from tests.test_risk import _setup


def _reports_url(org_id):
    return f"/api/v1/organizations/{org_id}/reports"


def _generate(client, org_id, **json):
    return client.post(_reports_url(org_id), json=json)


def _parse_csv(text):
    return list(csv.DictReader(io.StringIO(text)))


def _compute_risk(client, org_id, website_id):
    response = client.post(
        f"/api/v1/organizations/{org_id}/websites/{website_id}/risk/compute", json={}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _generate_recommendations(client, org_id, website_id):
    response = client.post(
        f"/api/v1/organizations/{org_id}/websites/{website_id}/recommendations/generate",
        json={},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _full_fixture(client, monkeypatch):
    """Fixture + risk computed + 2 findings confirmed + 7
    recommendations generated. Returns (org, website, risk, recs)."""
    org, website, job, dataset, owner_email = _setup(client, monkeypatch)
    risk = _compute_risk(client, org["id"], website["id"])
    _confirm_findings(client, org["id"], {"PR-01", "SC-01"})
    recs = _generate_recommendations(client, org["id"], website["id"])
    assert len(recs["created"]) == 7, recs
    return org, website, risk, recs, owner_email


def test_management_summary_end_to_end_exact_values(client, monkeypatch):
    org, website, risk, _, _ = _full_fixture(client, monkeypatch)

    response = _generate(
        client, org["id"], report_type="management_summary", website_id=website["id"]
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["report_type"] == "management_summary"
    assert body["status"] == "generated"
    assert body["website_id"] == website["id"]
    assert body["generated_by_id"] is not None
    assert body["generated_at"] is not None
    assert body["scope"] == {
        "dataset_id": None,
        "audit_job_id": None,
        # Batch #23: per-browser-scan scoping (None here — this
        # report is website-wide).
        "detection_run_id": None,
        "session_timeout_minutes": 30,
        "audience": "staff",
    }
    assert body["content"]["organization"]["id"] == org["id"]
    assert body["content"]["website"]["domain"] == "shop.example.com"
    assert body["content"]["methodology"]
    assert body["content"]["limitations"]

    # Risk: the latest stored assessment, exactly as computed.
    risk_section = body["content"]["sections"]["risk"]
    assert risk_section["count"] == 1
    assert risk_section["latest"]["id"] == risk["id"]
    assert risk_section["latest"]["score"] == risk["score"]
    assert risk_section["latest"]["band"] == risk["band"]
    assert body["summary"]["trs_score"] == risk["score"]
    assert body["summary"]["trs_band"] == risk["band"]

    # Findings: the 10 real findings, in the real categories.
    # Batch #25 (RULES_VERSION 7.0, Mathur 7): the countdown is
    # urgency, hidden costs are sneaking, preselection is
    # forced_action — so the old 4-category split is gone.
    findings = body["content"]["sections"]["findings"]
    assert findings["total"] == 10
    assert findings["by_category"] == {
        "scarcity": 2,
        "sneaking": 4,
        "urgency": 1,
        "forced_action": 3,
    }
    assert findings["by_severity"] == {"low": 2, "medium": 6, "high": 2}
    assert findings["by_status"] == {"unreviewed": 8, "confirmed": 2}
    assert body["summary"]["total_findings"] == 10
    assert body["summary"]["confirmed_findings"] == 2

    # Journey: the real funnel over the 30 imported events.
    journey = body["content"]["sections"]["journey"]
    assert journey["totals"]["total_sessions"] == 10
    assert journey["totals"]["total_events"] == 30
    assert [s["sessions_reached"] for s in journey["funnel"]] == [10, 7, 5, 3, 2]
    assert journey["funnel"][-1]["overall_conversion"] == 0.2
    assert body["summary"]["overall_conversion"] == 0.2
    assert body["summary"]["top_abandonment_step"] == "Added to Cart"

    # Process mining: the real conformance over the same events.
    mining = body["content"]["sections"]["process_mining"]
    assert mining["totals"]["total_traces"] == 10
    assert mining["conformance"]["overall_fitness"] == pytest.approx(0.7133, abs=0.001)
    assert body["summary"]["overall_fitness"] == pytest.approx(0.7133, abs=0.001)

    # Recommendations: the 7 generated, all still open (Draft).
    recs = body["content"]["sections"]["recommendations"]
    assert recs["total"] == 7
    assert recs["open"] == 7
    assert body["summary"]["total_recommendations"] == 7
    assert body["summary"]["open_recommendations"] == 7

    # The stored report is fetchable and its snapshot is identical.
    fetched = client.get(_reports_url(org["id"]) + f"/{body['id']}")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["content"] == body["content"]
    assert fetched.json()["summary"] == body["summary"]

    # JSON export returns the same snapshot.
    exported = client.get(_reports_url(org["id"]) + f"/{body['id']}/export")
    assert exported.status_code == 200, exported.text
    assert exported.json()["content"] == body["content"]

    # CSV export for a management summary is one row per key metric,
    # and the TRS row carries the real score.
    csv_response = client.get(
        _reports_url(org["id"]) + f"/{body['id']}/export", params={"format": "csv"}
    )
    assert csv_response.status_code == 200, csv_response.text
    assert "text/csv" in csv_response.headers["content-type"]
    rows = {row["metric"]: row["value"] for row in _parse_csv(csv_response.text)}
    assert rows["trs_score"] == str(risk["score"])
    assert rows["total_findings"] == "10"
    assert rows["total_recommendations"] == "7"


def test_each_report_type_and_csv_matches_json(client, monkeypatch):
    org, website, risk, _, _ = _full_fixture(client, monkeypatch)
    # A second risk assessment, so the risk report has history.
    second_risk = _compute_risk(client, org["id"], website["id"])
    assert second_risk["id"] != risk["id"]
    job_id = client.get(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/audits"
    ).json()["items"][0]["id"]

    cases = [
        ("audit", {"audit_job_id": job_id}, 1),
        ("dark_pattern_findings", {}, 10),
        ("customer_journey", {}, 5),
        ("process_mining", {}, 8),
        ("risk_assessment", {}, 2),
        ("improvement_progress", {}, 7),
    ]
    for report_type, extra, expected_csv_rows in cases:
        response = _generate(
            client, org["id"], report_type=report_type, website_id=website["id"], **extra
        )
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["status"] == "generated"

        csv_response = client.get(
            _reports_url(org["id"]) + f"/{body['id']}/export", params={"format": "csv"}
        )
        assert csv_response.status_code == 200, csv_response.text
        rows = _parse_csv(csv_response.text)
        assert len(rows) == expected_csv_rows, (report_type, rows)

        if report_type == "audit":
            assert rows[0]["audit_job_id"] == job_id
            assert rows[0]["status"] == "completed"
            assert body["summary"]["total_jobs"] == 1
        elif report_type == "dark_pattern_findings":
            rule_ids = {row["rule_id"] for row in rows}
            assert rule_ids == {
                f["rule_id"] for f in body["content"]["sections"]["findings"]["findings"]
            }
            assert {row["finding_id"] for row in rows} == {
                f["id"] for f in body["content"]["sections"]["findings"]["findings"]
            }
        elif report_type == "customer_journey":
            assert [int(row["sessions_reached"]) for row in rows] == [10, 7, 5, 3, 2]
            assert [row["activity"] for row in rows] == [
                s["activity"] for s in body["content"]["sections"]["journey"]["funnel"]
            ]
        elif report_type == "process_mining":
            edges = {(row["from_activity"], row["to_activity"]): int(row["count"]) for row in rows}
            json_edges = {
                (e["from_activity"], e["to_activity"]): e["count"]
                for e in body["content"]["sections"]["process_mining"]["dfg"]["edges"]
            }
            assert edges == json_edges
            assert edges[("Product Viewed", "Order Completed")] == 1
        elif report_type == "risk_assessment":
            assert {row["assessment_id"] for row in rows} == {risk["id"], second_risk["id"]}
            assert {float(row["score"]) for row in rows} == {
                risk["score"],
                second_risk["score"],
            }
            assert body["summary"]["assessments_count"] == 2
        elif report_type == "improvement_progress":
            assert {row["recommendation_id"] for row in rows} == {
                item["id"] for item in body["content"]["sections"]["recommendations"]["items"]
            }
            trend = body["content"]["sections"]["risk_trend"]
            assert trend["first_score"] == risk["score"]
            assert trend["latest_score"] == second_risk["score"]
            assert trend["delta"] == pytest.approx(second_risk["score"] - risk["score"])
            assert body["summary"]["total_recommendations"] == 7

    # List + filters: 6 reports, 1 per type above.
    listing = client.get(_reports_url(org["id"]))
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 6
    assert listing.json()["items"][0]["content"] is None  # list omits snapshots
    filtered = client.get(_reports_url(org["id"]), params={"report_type": "audit"})
    assert filtered.json()["total"] == 1
    filtered = client.get(_reports_url(org["id"]), params={"website_id": website["id"]})
    assert filtered.json()["total"] == 6


def test_report_snapshot_is_immutable(client, monkeypatch):
    org, website, _, _, _ = _setup(client, monkeypatch)
    first = _generate(
        client, org["id"], report_type="dark_pattern_findings", website_id=website["id"]
    ).json()
    assert first["content"]["sections"]["findings"]["by_status"] == {"unreviewed": 10}

    # A human confirms one finding afterwards.
    _confirm_findings(client, org["id"], {"PR-01"})

    # The old report still says what it said when generated.
    fetched = client.get(_reports_url(org["id"]) + f"/{first['id']}").json()
    assert fetched["content"] == first["content"]
    assert fetched["content"]["sections"]["findings"]["by_status"] == {"unreviewed": 10}

    # A new report reflects the new state.
    second = _generate(
        client, org["id"], report_type="dark_pattern_findings", website_id=website["id"]
    ).json()
    assert second["content"]["sections"]["findings"]["by_status"] == {
        "unreviewed": 9,
        "confirmed": 1,
    }
    assert second["id"] != first["id"]


def test_org_wide_reports_and_empty_website(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]

    # Management summary and improvement progress may be org-wide.
    for report_type in ("management_summary", "improvement_progress"):
        response = _generate(client, org["id"], report_type=report_type)
        assert response.status_code == 201, response.text
        assert response.json()["website_id"] is None

    # An empty website: no data anywhere, and the report says so
    # with nulls and zeros — never invented numbers.
    response = _generate(
        client, org["id"], report_type="management_summary", website_id=website["id"]
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["summary"]["trs_score"] is None
    assert body["summary"]["total_findings"] == 0
    assert body["summary"]["total_sessions"] == 0
    assert body["summary"]["top_abandonment_step"] is None
    assert body["summary"]["overall_conversion"] is None
    assert body["summary"]["overall_fitness"] is None
    assert body["summary"]["total_recommendations"] == 0
    assert body["content"]["sections"]["risk"]["latest"] is None
    assert body["content"]["sections"]["journey"]["totals"]["total_sessions"] == 0


def test_settings_defaults_update_and_validation(client):
    _, org, owner_email = authed_org(client)
    url = f"/api/v1/organizations/{org['id']}/settings"

    defaults = client.get(url)
    assert defaults.status_code == 200, defaults.text
    body = defaults.json()
    assert body == {
        "organization_id": org["id"],
        "timezone": "Asia/Ho_Chi_Minh",
        "session_timeout_minutes": 30,
        "default_language": "vi",
        "notifications": {
            "audit_completed": False,
            "risk_computed": False,
            "recommendation_approved": False,
        },
        "notifications_sent_by_email": {
            # Batch #14: all three notification types now send email
            # (to all org members, when SMTP is configured).
            "audit_completed": True,
            "risk_computed": True,
            "recommendation_approved": True,
        },
        "updated_at": None,
    }

    updated = client.patch(
        url,
        json={
            "timezone": "UTC",
            "session_timeout_minutes": 45,
            "default_language": "en",
            "notifications": {"audit_completed": True, "risk_computed": True},
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["timezone"] == "UTC"
    assert body["session_timeout_minutes"] == 45
    assert body["default_language"] == "en"
    assert body["notifications"]["audit_completed"] is True
    assert body["notifications"]["risk_computed"] is True
    assert body["notifications"]["recommendation_approved"] is False
    assert body["updated_at"] is not None

    # A second GET returns the stored values, not the defaults.
    assert client.get(url).json()["timezone"] == "UTC"

    # Partial update only changes what was supplied.
    partial = client.patch(url, json={"default_language": "vi"})
    assert partial.status_code == 200, partial.text
    assert partial.json()["default_language"] == "vi"
    assert partial.json()["timezone"] == "UTC"

    # Validation: unknown timezone, bad language, empty update.
    assert client.patch(url, json={"timezone": "Mars/Olympus"}).status_code == 422
    assert client.patch(url, json={"default_language": "fr"}).status_code == 422
    assert client.patch(url, json={}).status_code == 422
    assert client.patch(url, json={"session_timeout_minutes": 0}).status_code == 422

    # A Viewer may read settings but may not change them.
    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    assert (
        client.post(
            f"/api/v1/organizations/{org['id']}/members",
            json={"email": viewer_email, "role": "viewer"},
        ).status_code
        == 201
    )
    login(client, viewer_email)
    assert client.get(url).status_code == 200
    assert client.patch(url, json={"timezone": "UTC"}).status_code == 403
    login(client, owner_email)


def test_roles_endpoint_lists_real_permissions(client):
    _, org, _ = authed_org(client)
    response = client.get(f"/api/v1/organizations/{org['id']}/roles")
    assert response.status_code == 200, response.text
    roles = {item["role"]: item["permissions"] for item in response.json()["roles"]}
    # Batch #14: Analyst is deprecated and no longer assignable, so it
    # is not listed here (its permission map entry still exists for
    # any memberships created before the change).
    assert set(roles) == {"owner", "admin", "viewer"}
    assert "report.generate" in roles["owner"]
    assert "report.generate" not in roles["viewer"]
    assert "report.read" in roles["viewer"]
    assert "activity_log.read" in roles["viewer"]
    assert "org.members.manage" in roles["owner"]
    assert "org.members.manage" not in roles["viewer"]


def test_activity_log_records_key_actions_and_filters(client, monkeypatch):
    org, website, risk, recs, owner_email = _full_fixture(client, monkeypatch)
    url = f"/api/v1/organizations/{org['id']}/activity-log"

    # Move one recommendation through the lifecycle (logs a status change).
    rec = recs["created"][0]
    moved = client.patch(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/recommendations/"
        f"{rec['id']}/status",
        json={"status": "pending_review"},
    )
    assert moved.status_code == 200, moved.text

    # Generate a report and update settings (both log).
    report = _generate(
        client, org["id"], report_type="management_summary", website_id=website["id"]
    )
    assert report.status_code == 201, report.text
    settings = client.patch(
        f"/api/v1/organizations/{org['id']}/settings",
        json={"timezone": "Asia/Ho_Chi_Minh"},
    )
    assert settings.status_code == 200, settings.text

    listing = client.get(url)
    assert listing.status_code == 200, listing.text
    actions = [item["action"] for item in listing.json()["items"]]
    for expected in (
        "audit.created",
        "risk.computed",
        "finding.reviewed",
        "recommendation.status_changed",
        "report.generated",
        "settings.updated",
    ):
        assert expected in actions, actions
    # Every entry records who did it, what it acted on, and when.
    for item in listing.json()["items"]:
        assert item["actor_id"] is not None
        assert item["entity_type"]
        assert item["created_at"] is not None

    # Filters: only the risk computations, only the report generations.
    risk_only = client.get(url, params={"action": "risk.computed"}).json()
    assert risk_only["total"] == 1
    assert risk_only["items"][0]["entity_id"] == risk["id"]
    assert risk_only["items"][0]["detail"]["score"] == risk["score"]
    report_only = client.get(url, params={"action": "report.generated"}).json()
    assert report_only["total"] == 1
    assert report_only["items"][0]["entity_id"] == report.json()["id"]
    reviewed = client.get(url, params={"action": "finding.reviewed"}).json()
    assert reviewed["total"] == 2
    by_entity = client.get(url, params={"entity_type": "recommendation"}).json()
    assert by_entity["total"] == 1
    assert by_entity["items"][0]["detail"]["to_status"] == "pending_review"

    # A Viewer may read the log.
    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    assert (
        client.post(
            f"/api/v1/organizations/{org['id']}/members",
            json={"email": viewer_email, "role": "viewer"},
        ).status_code
        == 201
    )
    login(client, viewer_email)
    assert client.get(url).status_code == 200
    login(client, owner_email)


def test_viewer_read_only_and_cross_org_is_404(client, monkeypatch):
    org, website, _, _, owner_email = _full_fixture(client, monkeypatch)
    report = _generate(
        client, org["id"], report_type="management_summary", website_id=website["id"]
    ).json()

    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    assert (
        client.post(
            f"/api/v1/organizations/{org['id']}/members",
            json={"email": viewer_email, "role": "viewer"},
        ).status_code
        == 201
    )
    login(client, viewer_email)
    assert client.get(_reports_url(org["id"])).status_code == 200
    assert client.get(_reports_url(org["id"]) + f"/{report['id']}").status_code == 200
    assert client.get(_reports_url(org["id"]) + f"/{report['id']}/export").status_code == 200
    assert (
        _generate(client, org["id"], report_type="audit", website_id=website["id"]).status_code
        == 403
    )
    assert client.get(f"/api/v1/organizations/{org['id']}/activity-log").status_code == 200
    assert client.get(f"/api/v1/organizations/{org['id']}/roles").status_code == 200

    # Another org sees 404, never the report.
    login(client, owner_email)
    _, other_org, _ = authed_org(client, unique_email("other"))
    assert client.get(_reports_url(other_org["id"]) + f"/{report['id']}").status_code == 404
    assert (
        _generate(
            client, other_org["id"], report_type="audit", website_id=website["id"]
        ).status_code
        == 404
    )
    assert client.get(_reports_url(other_org["id"])).status_code == 200
    assert client.get(_reports_url(other_org["id"])).json()["total"] == 0
    assert client.get(f"/api/v1/organizations/{other_org['id']}/activity-log").json()["total"] == 0


def test_report_validation_errors(client, monkeypatch):
    org, website, _, _, _ = _setup(client, monkeypatch)
    # Single-source reports need a website.
    assert _generate(client, org["id"], report_type="audit").status_code == 422
    assert _generate(client, org["id"], report_type="risk_assessment").status_code == 422
    # Unknown website / report, inverted range, bad type.
    assert (
        _generate(
            client,
            org["id"],
            report_type="audit",
            website_id="00000000-0000-0000-0000-000000000000",
        ).status_code
        == 404
    )
    assert (
        _generate(
            client,
            org["id"],
            report_type="audit",
            website_id=website["id"],
            start="2026-11-03T00:00:00Z",
            end="2026-11-02T00:00:00Z",
        ).status_code
        == 422
    )
    assert (
        _generate(
            client, org["id"], report_type="not_a_report", website_id=website["id"]
        ).status_code
        == 422
    )
    assert (
        client.get(_reports_url(org["id"]) + "/00000000-0000-0000-0000-000000000000").status_code
        == 404
    )

    # Export: PDF is a real file now (see test_pdf_export.py for
    # content checks); anything else is 422.
    report = _generate(
        client, org["id"], report_type="management_summary", website_id=website["id"]
    ).json()
    pdf = client.get(_reports_url(org["id"]) + f"/{report['id']}/export", params={"format": "pdf"})
    assert pdf.status_code == 200, pdf.text
    assert pdf.headers["content-type"].startswith("application/pdf")
    assert pdf.content.startswith(b"%PDF")
    assert (
        client.get(
            _reports_url(org["id"]) + f"/{report['id']}/export", params={"format": "xml"}
        ).status_code
        == 422
    )


def test_overview_reports_module_is_now_available(client, monkeypatch):
    org, website, _, _, _ = _setup(client, monkeypatch)
    overview_url = f"/api/v1/organizations/{org['id']}/overview"
    assert client.get(overview_url).json()["modules"]["reports"] == {
        "status": "available",
        "phase": 11,
        "label": "Reports and Settings are available.",
        "count": 0,
    }
    _generate(client, org["id"], report_type="audit", website_id=website["id"])
    _generate(client, org["id"], report_type="management_summary", website_id=website["id"])
    assert client.get(overview_url).json()["modules"]["reports"]["count"] == 2


# -- Batch #18: executive summary -------------------------------------------


def _dismiss_all_findings(client, org_id):
    """Dismiss every finding so nothing is counted by TRS — reproduces
    Alan's demo state (the audit ran, 0 findings counted)."""
    listing = client.get(f"/api/v1/organizations/{org_id}/findings")
    assert listing.status_code == 200, listing.text
    for item in listing.json()["items"]:
        response = client.post(
            f"/api/v1/organizations/{org_id}/findings/{item['id']}/review",
            json={"status": "dismissed", "note": "Dismissed for the demo scenario."},
        )
        assert response.status_code == 200, response.text
    return len(listing.json()["items"])


def test_management_summary_executive_summary_demo_scenario(client, monkeypatch):
    """Batch #18: Alan's verified demo scenario — audit ran with no
    counted findings, TRS 16.9792 low, funnel [10,7,5,3,2], fitness
    0.7133, 5 recommendations. The executive summary must state
    exactly that, in both languages, with the top 3 by BPS."""
    org, website, job, dataset, _ = _setup(client, monkeypatch)
    assert _dismiss_all_findings(client, org["id"]) == 10
    risk = _compute_risk(client, org["id"], website["id"])
    assert risk["score"] == pytest.approx(16.9792, abs=0.001)
    assert risk["band"] == "low"
    recs = _generate_recommendations(client, org["id"], website["id"])
    assert len(recs["created"]) == 5, recs
    assert sorted((r["bps_score"] for r in recs["created"]), reverse=True) == pytest.approx(
        [31.0938, 29.0938, 26.5223, 26.4271, 14.0938], abs=0.001
    )

    response = _generate(
        client, org["id"], report_type="management_summary", website_id=website["id"]
    )
    assert response.status_code == 201, response.text
    executive = response.json()["content"]["sections"]["executive_summary"]
    facts = executive["facts"]
    assert facts["trs_score"] == pytest.approx(16.9792, abs=0.001)
    assert facts["trs_band"] == "low"
    assert facts["trs_driver"] == "user_control"
    assert facts["trs_driver_points"] == 17
    assert facts["counted_findings"] == 0
    assert facts["dismissed_findings"] == 10
    assert facts["overall_conversion"] == 0.2
    assert facts["top_abandonment_step"] == "Added to Cart"
    assert facts["top_abandonment_sessions"] == 3
    assert facts["top_abandonment_reached"] == 10
    assert facts["top_abandonment_rate"] == pytest.approx(0.3)
    assert facts["overall_fitness"] == pytest.approx(0.7133, abs=0.001)
    assert facts["slowest_transition"] == {
        "from_activity": "Product Viewed",
        "to_activity": "Order Completed",
        "median_seconds": 1200.0,
    }
    assert [a["bps_score"] for a in facts["top_actions"]] == pytest.approx(
        [31.0938, 29.0938, 26.5223], abs=0.001
    )
    # Short: three short paragraphs. Vietnamese tokenizes
    # multi-syllable words ("quyền kiểm soát của người dùng" is six
    # tokens for one concept), so the VI bound is looser than EN.
    assert len(executive["text_vi"].split()) <= 175
    assert len(executive["text_en"].split()) <= 150
    # Exact rendered text, Vietnamese.
    assert "Điểm rủi ro tổng thể là 17 trên 100 (mức thấp)" in executive["text_vi"]
    assert "quyền kiểm soát của người dùng" in executive["text_vi"]
    assert "Không còn phát hiện dark pattern nào cần xử lý" in executive["text_vi"]
    assert "Tỉ lệ chuyển đổi tổng thể là 20%" in executive["text_vi"]
    assert "%%" not in executive["text_vi"]
    assert "Thêm vào giỏ hàng" in executive["text_vi"]
    assert "3 trong 10 phiên" in executive["text_vi"]
    assert "0.7133" in executive["text_vi"]
    assert "20 phút" in executive["text_vi"]
    assert "Ưu tiên làm trước:" in executive["text_vi"]
    # Exact rendered text, English.
    assert "The overall risk score is 17 out of 100 (low risk)" in executive["text_en"]
    assert "user control" in executive["text_en"]
    assert "No dark-pattern findings need attention" in executive["text_en"]
    assert "Overall conversion is 20%" in executive["text_en"]
    assert "%%" not in executive["text_en"]
    assert "Added to Cart" in executive["text_en"]
    assert "3 of 10 sessions" in executive["text_en"]
    assert "Do first:" in executive["text_en"]
    # The top action's real title is in both texts.
    assert facts["top_actions"][0]["title_vi"] in executive["text_vi"]
    assert facts["top_actions"][0]["title_en"] in executive["text_en"]


def test_management_summary_executive_summary_full_fixture(client, monkeypatch):
    """Batch #18: the full fixture (10 findings, 2 confirmed, TRS
    high) — the summary names the counted findings and the driver."""
    org, website, risk, _, _ = _full_fixture(client, monkeypatch)
    response = _generate(
        client, org["id"], report_type="management_summary", website_id=website["id"]
    )
    assert response.status_code == 201, response.text
    executive = response.json()["content"]["sections"]["executive_summary"]
    facts = executive["facts"]
    assert facts["trs_score"] == risk["score"]
    assert facts["trs_band"] == risk["band"]
    # TRS-1.1: V fell 82.5 -> 69.6429 (category term now /7), so
    # severity (61.0 x 0.30 = 18.3 points) is now the biggest
    # contributor, ahead of visibility (69.6429 x 0.25 = 17.41).
    # Risk here is computed before the 2 confirmations, so the
    # all-unreviewed components apply (S 61.0, V 69.6429,
    # U 54.3333, E 78.5).
    assert facts["trs_driver"] == "severity"
    assert facts["trs_driver_points"] == 18
    assert "mức nghiêm trọng (đóng góp 18 điểm)" in executive["text_vi"]
    assert "severity (contributing 18 points)" in executive["text_en"]
    assert facts["counted_findings"] == 10
    assert facts["confirmed_findings"] == 2
    assert facts["high_severity_findings"] == 2
    # Batch #25 (RULES_VERSION 7.0): sneaking now leads at 4
    # (SN-01/SN-02 plus the two hidden-cost rules, which Mathur
    # counts as sneaking) — and sneaking is one of the two
    # categories with a published IMT mapping, so the summary
    # states all four violated principles.
    assert facts["top_category"] == "sneaking"
    assert facts["top_category_count"] == 4
    assert facts["top_category_imt_principles"] == [
        "quality",
        "quantity",
        "relevance",
        "clarity",
    ]
    assert facts["overall_conversion"] == 0.2
    assert facts["overall_fitness"] == pytest.approx(0.7133, abs=0.001)
    assert len(facts["top_actions"]) == 3
    bps = [a["bps_score"] for a in facts["top_actions"]]
    assert bps == sorted(bps, reverse=True)
    assert "Đã phát hiện 10 dark pattern cần xử lý" in executive["text_vi"]
    assert "2 đã được xác nhận" in executive["text_vi"]
    assert "Lén lút (4 phát hiện)" in executive["text_vi"]
    assert (
        "chất lượng thông tin, lượng thông tin, tính liên quan và tính rõ ràng"
        in (executive["text_vi"])
    )
    assert "10 dark patterns need attention" in executive["text_en"]
    assert "The most common category is Sneaking (4 findings)" in executive["text_en"]
    assert (
        "quality of information, quantity of information, relevance and clarity"
        in (executive["text_en"])
    )


def test_management_summary_executive_summary_empty_org_wide(client, monkeypatch):
    """Batch #18: no assessment, no findings, no journey, no
    recommendations, org-wide — the summary degrades honestly
    instead of inventing a number."""
    _, org, _ = authed_org(client)
    response = _generate(client, org["id"], report_type="management_summary")
    assert response.status_code == 201, response.text
    executive = response.json()["content"]["sections"]["executive_summary"]
    facts = executive["facts"]
    assert facts["trs_score"] is None
    assert facts["trs_band"] is None
    assert facts["counted_findings"] == 0
    assert facts["overall_conversion"] is None
    assert facts["overall_fitness"] is None
    assert facts["top_actions"] == []
    assert "Chưa có đánh giá rủi ro nào" in executive["text_vi"]
    assert "Chưa có phát hiện dark pattern nào" in executive["text_vi"]
    assert "toàn tổ chức" in executive["text_vi"]
    assert "Chưa có khuyến nghị nào" in executive["text_vi"]
    assert "No risk assessment has been computed yet" in executive["text_en"]
    assert "No dark-pattern findings have been recorded" in executive["text_en"]
    assert "No recommendations have been created yet" in executive["text_en"]


# -- Batch #25: Mathur 7 labels + IMT executive summary -------------------
# Pure-function tests on build_executive_summary: the detection
# group owns the engine/enum, so synthetic finding rows (not the
# DB fixture) are how the 7 new categories are exercised here —
# a row is just a stored snapshot row, and the summary must read
# every category string it carries, old or new.


def _row(category, status="confirmed", severity="medium"):
    return {"category": category, "status": status, "severity": severity}


def _summary_for(rows):
    return build_executive_summary(
        risk_latest=None,
        findings={
            "findings": rows,
            "by_status": {"confirmed": sum(1 for r in rows if r["status"] == "confirmed")},
        },
        journey=None,
        mining=None,
        website_scoped=True,
        top_actions=[],
    )


def test_category_labels_cover_mathur7_and_legacy():
    """Batch #25: one VI/EN label for each of Mathur's 7 types,
    plus the 2 deprecated ones kept for old findings."""
    assert set(CATEGORY_LABELS) == {
        "sneaking",
        "urgency",
        "misdirection",
        "social_proof",
        "scarcity",
        "forced_action",
        "obstruction",
        "hidden_costs",
        "preselection",
    }
    assert CATEGORY_LABELS["urgency"] == {"vi": "Gấp gáp", "en": "Urgency"}
    assert CATEGORY_LABELS["misdirection"] == {"vi": "Đánh lạc hướng", "en": "Misdirection"}
    assert CATEGORY_LABELS["social_proof"] == {
        "vi": "Bằng chứng xã hội",
        "en": "Social proof",
    }
    assert CATEGORY_LABELS["forced_action"] == {
        "vi": "Ép buộc hành động",
        "en": "Forced action",
    }
    assert CATEGORY_LABELS["obstruction"] == {"vi": "Cản trở", "en": "Obstruction"}
    assert CATEGORY_LABELS["scarcity"] == {"vi": "Khan hiếm", "en": "Scarcity"}
    assert CATEGORY_LABELS["sneaking"] == {"vi": "Lén lút", "en": "Sneaking"}
    assert CATEGORY_LABELS["hidden_costs"] == {"vi": "Chi phí ẩn", "en": "Hidden costs"}
    assert CATEGORY_LABELS["preselection"] == {"vi": "Chọn trước", "en": "Preselection"}
    for labels in CATEGORY_LABELS.values():
        assert set(labels) == {"vi", "en"}
        assert all(labels.values())


def test_imt_published_mapping_is_only_scarcity_and_sneaking():
    """Batch #25: the published mapping (Witte et al. 2025) covers
    exactly two categories — nothing else may be stated as fact."""
    assert IMT_VIOLATIONS_PUBLISHED == {
        "scarcity": ("quantity", "relevance"),
        "sneaking": ("quality", "quantity", "relevance", "clarity"),
    }


def test_executive_summary_counts_all_nine_categories():
    """Batch #25: by_category counting is category-agnostic — one
    synthetic row per category (7 new + 2 legacy) is counted, and
    the top category is the one with the most rows."""
    rows = [
        _row("scarcity"),
        _row("scarcity"),
        _row("scarcity"),
        _row("sneaking"),
        _row("urgency"),
        _row("misdirection"),
        _row("social_proof"),
        _row("forced_action"),
        _row("obstruction"),
        _row("hidden_costs"),
        _row("preselection"),
    ]
    summary = _summary_for(rows)
    facts = summary["facts"]
    assert facts["counted_findings"] == 11
    assert facts["confirmed_findings"] == 11
    assert facts["top_category"] == "scarcity"
    assert facts["top_category_count"] == 3


def test_executive_summary_imt_scarcity_quantity_relevance():
    """Batch #25: top category scarcity → the summary states the
    published IMT reading (quantity + relevance) in both languages,
    built only from the real counted rows."""
    rows = [_row("scarcity"), _row("scarcity"), _row("scarcity"), _row("urgency")]
    summary = _summary_for(rows)
    facts = summary["facts"]
    assert facts["top_category"] == "scarcity"
    assert facts["top_category_imt_principles"] == ["quantity", "relevance"]
    assert "Khan hiếm (3 phát hiện)" in summary["text_vi"]
    assert "lượng thông tin và tính liên quan" in summary["text_vi"]
    assert "Witte và cộng sự, 2025" in summary["text_vi"]
    assert "The most common category is Scarcity (3 findings)" in summary["text_en"]
    assert "quantity of information and relevance" in summary["text_en"]
    assert "Witte et al., 2025" in summary["text_en"]


def test_executive_summary_imt_sneaking_all_four_principles():
    """Batch #25: top category sneaking → all four IMT principles."""
    rows = [_row("sneaking"), _row("sneaking"), _row("scarcity")]
    summary = _summary_for(rows)
    facts = summary["facts"]
    assert facts["top_category"] == "sneaking"
    assert facts["top_category_imt_principles"] == [
        "quality",
        "quantity",
        "relevance",
        "clarity",
    ]
    assert "Lén lút (2 phát hiện)" in summary["text_vi"]
    assert (
        "chất lượng thông tin, lượng thông tin, tính liên quan và tính rõ ràng"
        in (summary["text_vi"])
    )
    assert (
        "quality of information, quantity of information, relevance and clarity"
        in (summary["text_en"])
    )


def test_executive_summary_no_imt_claim_for_unpublished_category():
    """Batch #25: a top category with no published IMT mapping
    (here urgency, also the legacy ones) is named with its label
    and count — but the summary must NOT state any IMT violation
    for it, proposed or otherwise."""
    rows = [_row("urgency")] * 4 + [_row("scarcity")]
    summary = _summary_for(rows)
    facts = summary["facts"]
    assert facts["top_category"] == "urgency"
    assert facts["top_category_imt_principles"] is None
    assert "Gấp gáp (4 phát hiện)" in summary["text_vi"]
    assert "vi phạm nguyên tắc" not in summary["text_vi"]
    assert "violates the" not in summary["text_en"]

    legacy = _summary_for([_row("hidden_costs")] * 2 + [_row("preselection")])
    assert legacy["facts"]["top_category"] == "hidden_costs"
    assert legacy["facts"]["top_category_imt_principles"] is None
    assert "Chi phí ẩn (2 phát hiện)" in legacy["text_vi"]
    assert "vi phạm nguyên tắc" not in legacy["text_vi"]


# ---------------------------------------------------------------------------
# Unified report (Batch 26.12)
# ---------------------------------------------------------------------------


def _generate_unified(client, org_id, website_id=None):
    payload = {"report_type": "unified"}
    if website_id is not None:
        payload["website_id"] = website_id
    response = _generate(client, org_id, **payload)
    assert response.status_code == 201, response.text
    return response.json()


def _evidence_allowed(sections):
    """Rule IDs, funnel steps and transitions the narrative may cite."""
    findings = sections.get("findings") or {}
    allowed = {row.get("rule_id") for row in findings.get("findings") or []}
    journey = sections.get("journey") or {}
    allowed |= {step.get("activity") for step in journey.get("funnel") or []}
    mining = sections.get("process_mining") or {}
    bottlenecks = mining.get("bottlenecks") or {}
    for tr in bottlenecks.get("transitions") or []:
        allowed.add(f"{tr.get('from_activity')} -> {tr.get('to_activity')}")
    return allowed


def test_unified_report_composes_all_sections(client, monkeypatch):
    """Batch 26.12: one unified report holds every evidence section
    plus the narrative (meaning / issues / causes / actions) and a
    progress section. No Gemini key in the test env, so the
    narrative is rule-based (ai_generated False in both languages)."""
    org, website, risk, _, owner_email = _full_fixture(client, monkeypatch)
    body = _generate_unified(client, org["id"], website["id"])
    assert body["report_type"] == "unified"
    assert body["label"] == "Unified Report"
    assert body["generated_by_name"] == "Test User"
    assert body["generated_by_email"] == owner_email
    assert body["website_id"] == website["id"]
    sections = body["content"]["sections"]
    assert set(sections) == {
        "audit",
        "findings",
        "journey",
        "process_mining",
        "risk",
        "recommendations",
        "narrative",
        "progress",
    }
    # Evidence sections carry the real fixture numbers.
    assert sections["findings"]["total"] == 10
    assert sections["risk"]["latest"]["score"] == risk["score"]
    assert sections["recommendations"]["total"] == 7
    assert body["summary"]["trs_score"] == risk["score"]
    assert body["summary"]["total_findings"] == 10
    assert body["summary"]["overall_conversion"] == 0.2
    # Narrative: rule-based, both languages, grounded in the data.
    narrative = sections["narrative"]
    assert narrative["ai_generated"] == {"vi": False, "en": False}
    assert narrative["meaning"]["vi"].startswith("Kết luận cốt lõi:")
    assert narrative["meaning"]["en"].startswith("Core conclusion:")
    assert "10" in narrative["meaning"]["vi"]  # counted findings
    assert "%%" not in narrative["meaning"]["vi"]
    assert "%%" not in narrative["meaning"]["en"]
    assert "Ưu tiên làm trước" not in narrative["meaning"]["vi"]
    issues = narrative["issues"]["vi"]
    assert issues
    assert all(set(item) == {"severity", "where", "text", "evidence"} for item in issues)
    assert all(item["severity"] in ("high", "medium", "low") for item in issues)
    assert all(item["text"] for item in issues)
    allowed = _evidence_allowed(sections)
    for lang_issues in (narrative["issues"]["vi"], narrative["issues"]["en"]):
        for item in lang_issues:
            for ev in item["evidence"]:
                assert ev in allowed or ev.startswith("TRS:"), ev
    for lang_causes in (narrative["causes"]["vi"], narrative["causes"]["en"]):
        assert lang_causes
        for item in lang_causes:
            assert set(item) == {"evidence", "text"}
            assert item["text"]
            for part in item["evidence"].split(", "):
                assert part in allowed or part.startswith("TRS:"), part
    actions = narrative["actions"]
    assert len(actions) == 3  # top 3 open recommendations by BPS
    for action in actions:
        assert set(action) == {
            "recommendation_id",
            "title",
            "action",
            "expected_impact",
            "bps_score",
        }
        assert action["bps_score"] is not None
        assert action["title"]["vi"] and action["title"]["en"]
        assert action["expected_impact"]["vi"] and action["expected_impact"]["en"]
        assert "tăng lên trên" not in action["expected_impact"]["vi"]
        assert "rises above" not in action["expected_impact"]["en"]
    # Progress: the first unified report has nothing to compare with.
    progress = sections["progress"]
    assert progress["previous_report_id"] is None
    assert progress["previous_generated_at"] is None
    assert progress["metrics"] == {}
    assert progress["note"] == "no_previous"


def test_unified_narrative_falls_back_when_gemini_raises(client, monkeypatch):
    """Batch 26.12: a Gemini failure never fails generation — the
    report still returns 201 with the rule-based narrative."""
    org, website, _, _, _ = _full_fixture(client, monkeypatch)

    async def _boom(*args, **kwargs):
        raise RuntimeError("Gemini is down")

    monkeypatch.setattr("app.services.report_service.gemini_client.generate_reply", _boom)
    body = _generate_unified(client, org["id"], website["id"])
    narrative = body["content"]["sections"]["narrative"]
    assert narrative["ai_generated"] == {"vi": False, "en": False}
    assert narrative["meaning"]["vi"]
    assert narrative["meaning"]["en"]


def test_unified_narrative_rejects_ungrounded_gemini_reply(client, monkeypatch):
    """Batch 26.12: a Gemini reply that invents a number (999
    findings) fails grounding validation — the report still
    generates with the rule-based narrative."""
    org, website, _, _, _ = _full_fixture(client, monkeypatch)

    async def _fake(*, system_prompt, context, message, lang, max_output_tokens=800):
        return json.dumps(
            {
                "meaning": "Có 999 phát hiện cần xử lý.",
                "issues": [],
                "causes": [],
                "actions": [],
            }
        )

    monkeypatch.setattr("app.services.report_service.gemini_client.generate_reply", _fake)
    body = _generate_unified(client, org["id"], website["id"])
    narrative = body["content"]["sections"]["narrative"]
    assert narrative["ai_generated"] == {"vi": False, "en": False}
    assert "999" not in narrative["meaning"]["vi"]


def test_unified_narrative_uses_gemini_when_available(client, monkeypatch):
    """Batch 26.12: a grounded Gemini reply replaces the narrative
    in the org's default language (vi) only; English stays
    rule-based and the AI label follows the vi text."""
    org, website, _, _, _ = _full_fixture(client, monkeypatch)

    async def _fake(*, system_prompt, context, message, lang, max_output_tokens=800):
        score = re.search(r"trs_score: ([\d.]+)", context).group(1)
        counted = re.search(r"counted_findings: (\d+)", context).group(1)
        rule_id = re.search(r"finding_rule_ids: ([^\n]+)", context).group(1).split(", ")[0]
        return json.dumps(
            {
                "meaning": (f"Điểm rủi ro là {score} trên 100, có {counted} phát hiện cần xử lý."),
                "issues": [
                    {
                        "severity": "medium",
                        "where": "Khan hiếm",
                        "text": f"Có {counted} phát hiện cần xử lý.",
                        "evidence": [rule_id],
                    }
                ],
                "causes": [
                    {
                        "evidence": rule_id,
                        "text": f"Nhóm phổ biến nhất gây ra {counted} phát hiện.",
                    }
                ],
                "actions": [],
            },
            ensure_ascii=False,
        )

    monkeypatch.setattr("app.services.report_service.gemini_client.generate_reply", _fake)
    body = _generate_unified(client, org["id"], website["id"])
    narrative = body["content"]["sections"]["narrative"]
    assert narrative["ai_generated"] == {"vi": True, "en": False}
    assert "Điểm rủi ro là" in narrative["meaning"]["vi"]
    assert narrative["meaning"]["en"]  # rule-based English stays
    assert narrative["issues"]["vi"][0]["where"] == "Khan hiếm"


def test_unified_progress_compares_with_previous(client, monkeypatch):
    """Batch 26.12: the second unified report compares its key
    numbers with the first one (same fixture data, so deltas are 0)."""
    org, website, risk, _, _ = _full_fixture(client, monkeypatch)
    first = _generate_unified(client, org["id"], website["id"])
    assert first["content"]["sections"]["progress"]["note"] == "no_previous"
    second = _generate_unified(client, org["id"], website["id"])
    progress = second["content"]["sections"]["progress"]
    assert progress["previous_report_id"] == first["id"]
    assert progress["note"] == "has_previous"
    assert progress["previous_generated_at"]
    metrics = progress["metrics"]
    assert set(metrics) == {
        "trs_score",
        "total_findings",
        "confirmed_findings",
        "overall_conversion",
        "overall_fitness",
    }
    assert metrics["trs_score"]["previous"] == risk["score"]
    assert metrics["trs_score"]["current"] == risk["score"]
    assert metrics["trs_score"]["delta"] == 0
    assert metrics["total_findings"] == {"previous": 10, "current": 10, "delta": 0}
    assert metrics["confirmed_findings"] == {"previous": 2, "current": 2, "delta": 0}
    assert metrics["overall_conversion"]["delta"] == 0
    assert metrics["overall_fitness"]["delta"] == pytest.approx(0)


def test_old_type_snapshots_still_list_and_open(client, monkeypatch):
    """Batch 26.12: old types still generate, list and open next to
    a unified report — only the UI stops offering them."""
    org, website, _, _, _ = _full_fixture(client, monkeypatch)
    audit = _generate(client, org["id"], report_type="audit", website_id=website["id"])
    assert audit.status_code == 201, audit.text
    summary = _generate(
        client, org["id"], report_type="management_summary", website_id=website["id"]
    )
    assert summary.status_code == 201, summary.text
    unified = _generate_unified(client, org["id"], website["id"])
    listing = client.get(_reports_url(org["id"]))
    assert listing.json()["total"] == 3
    for report_id in (audit.json()["id"], summary.json()["id"], unified["id"]):
        fetched = client.get(_reports_url(org["id"]) + f"/{report_id}")
        assert fetched.status_code == 200, fetched.text
    filtered = client.get(_reports_url(org["id"]), params={"report_type": "audit"})
    assert filtered.json()["total"] == 1
    filtered = client.get(_reports_url(org["id"]), params={"report_type": "unified"})
    assert filtered.json()["total"] == 1


def test_unified_pdf_and_csv_exports(client, monkeypatch):
    """Batch 26.12: the unified report exports to PDF (real
    reportlab output, narrative included) and CSV (key metrics +
    narrative rows) without crashing."""
    org, website, risk, _, _ = _full_fixture(client, monkeypatch)
    body = _generate_unified(client, org["id"], website["id"])
    pdf = client.get(_reports_url(org["id"]) + f"/{body['id']}/export", params={"format": "pdf"})
    assert pdf.status_code == 200, pdf.text
    assert "application/pdf" in pdf.headers["content-type"]
    assert pdf.content[:5] == b"%PDF-"
    assert len(pdf.content) > 1000
    csv_response = client.get(
        _reports_url(org["id"]) + f"/{body['id']}/export", params={"format": "csv"}
    )
    assert csv_response.status_code == 200, csv_response.text
    rows = {row["metric"]: row["value"] for row in _parse_csv(csv_response.text)}
    assert rows["trs_score"] == str(risk["score"])
    assert rows["total_findings"] == "10"
    assert "narrative_meaning" in rows
    assert rows["narrative_meaning"]


def test_unified_empty_org_wide(client):
    """Batch 26.12: an org with no data gets a unified report that
    says so — empty issues, no invented numbers, no previous."""
    _, org, _ = authed_org(client)
    body = _generate_unified(client, org["id"])
    assert body["website_id"] is None
    assert body["summary"]["trs_score"] is None
    assert body["summary"]["total_findings"] == 0
    narrative = body["content"]["sections"]["narrative"]
    assert narrative["ai_generated"] == {"vi": False, "en": False}
    assert "chưa đủ dữ liệu để chấm điểm rủi ro" in narrative["meaning"]["vi"]
    assert narrative["issues"]["vi"] == []
    assert narrative["issues"]["en"] == []
    assert narrative["causes"]["vi"] == []
    assert narrative["actions"] == []
    progress = body["content"]["sections"]["progress"]
    assert progress["note"] == "no_previous"
    assert progress["previous_report_id"] is None


def test_two_report_audiences_and_section_verdicts(client, monkeypatch):
    """Batch 26.32: management vs staff audience is stored, every
    section carries a bilingual verdict with problems and steps, and
    CSV/PDF exports honour the requested audience."""
    org, website, _, _, _ = _full_fixture(client, monkeypatch)
    response = _generate(
        client, org["id"], report_type="unified", website_id=website["id"], audience="management"
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["audience"] == "management"
    assert body["content"]["audience"] == "management"
    assessments = body["content"]["section_assessments"]
    assert set(assessments) == {
        "audit",
        "findings",
        "journey",
        "process_mining",
        "risk",
        "recommendations",
    }
    for verdict in assessments.values():
        assert verdict["verdict"] in ("good", "watch", "bad", "no_data")
        assert verdict["vi"]["conclusion"] and verdict["en"]["conclusion"]
        assert verdict["vi"]["steps"] and verdict["en"]["steps"]
    url = _reports_url(org["id"]) + f"/{body['id']}/export"
    mgmt = client.get(url, params={"format": "csv", "audience": "management"})
    staff = client.get(url, params={"format": "csv", "audience": "staff"})
    assert "assessment_risk" in mgmt.text
    assert "finding_detail" not in mgmt.text
    assert "finding_detail" in staff.text
    for aud in ("management", "staff"):
        pdf = client.get(url, params={"format": "pdf", "audience": aud})
        assert pdf.status_code == 200, pdf.text
        assert pdf.content[:5] == b"%PDF-"


def test_premium_report_snapshot_enabled_disabled_and_exports(client, tmp_path):
    """Batch 26.63: Premium section is stored only when activated at
    generation time; old snapshots never gain/lose it afterwards."""
    from tests.conftest import set_free_plan_process_mining_premium
    from tests.test_process_premium import (
        _base,
        _put_step_configs,
        _seed_events,
        _user_id,
    )
    from tests.test_process_premium import (
        _setup as premium_setup,
    )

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
            {"activity": "Payment Initiated", "sort_order": 3},
            {"activity": "Order Completed", "sort_order": 4},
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
            {"case_id": "c1", "activity": "Payment Initiated", "minutes": 62},
            {
                "case_id": "c1",
                "activity": "Order Completed",
                "minutes": 63,
                "attributes": {"revenue": 200000},
            },
            {"case_id": "c2", "activity": "Product Viewed", "minutes": 100},
            {"case_id": "c2", "activity": "Checkout Started", "minutes": 110},
            {"case_id": "c3", "activity": "Product Viewed", "minutes": 200},
            {"case_id": "c3", "activity": "Added to Cart", "minutes": 201},
            {"case_id": "c3", "activity": "Checkout Started", "minutes": 211},
        ],
    )

    response = _generate(
        client,
        org["id"],
        report_type="unified",
        website_id=website["id"],
        audience="management",
    )
    assert response.status_code == 201, response.text
    body = response.json()
    section = body["content"]["sections"]["premium_process_comparison"]
    assert section["premium_enabled_at_generation"] is True
    assert section["status"] == "ready"
    assert section["comparison"]["case_count"] == 3
    assert section["comparison"]["event_count"] == 10
    assert section["owners"][owner_id]["email"] == owner_email
    assert section["presentation"]["vi"]["conclusion"]
    assert section["presentation"]["en"]["conclusion"]
    assert section["presentation"]["vi"]["issues"]
    assert "không tiếp tục" in str(section["presentation"]["vi"])
    assert "rớt" not in str(section["presentation"]["vi"])
    assert body["summary"]["premium_status"] == "ready"
    assert body["summary"]["premium_issue_count"] == section["comparison"]["summary"]["issue_count"]
    assert "premium_process_comparison" in body["content"]["section_assessments"]

    url = _reports_url(org["id"]) + f"/{body['id']}/export"
    exported_json = client.get(url, params={"format": "json"})
    assert exported_json.status_code == 200, exported_json.text
    assert (
        exported_json.json()["content"]["sections"]["premium_process_comparison"]["status"]
        == "ready"
    )
    mgmt_csv = client.get(url, params={"format": "csv", "audience": "management"})
    staff_csv = client.get(url, params={"format": "csv", "audience": "staff"})
    assert "premium_conclusion" in mgmt_csv.text
    assert "premium_issue_1_solution" in mgmt_csv.text
    assert "premium_issue_1_predicted_impact" in mgmt_csv.text
    assert "premium_issue_1_owner" in mgmt_csv.text
    assert "premium_standard_step" not in mgmt_csv.text
    assert "premium_standard_step" in staff_csv.text
    assert "premium_actual_step" in staff_csv.text
    assert "premium_transition" in staff_csv.text
    assert "premium_issue_1_evidence" in staff_csv.text
    assert "premium_issue_1_possible_causes" in staff_csv.text
    assert "premium_issue_1_measure" in staff_csv.text
    for aud in ("management", "staff"):
        pdf = client.get(url, params={"format": "pdf", "audience": aud})
        assert pdf.status_code == 200, pdf.text
        assert pdf.content[:5] == b"%PDF-"

    # Management summary uses the same stored Premium section.
    summary_report = _generate(
        client,
        org["id"],
        report_type="management_summary",
        website_id=website["id"],
        audience="management",
    )
    assert summary_report.status_code == 201, summary_report.text
    assert (
        summary_report.json()["content"]["sections"]["premium_process_comparison"]["status"]
        == "ready"
    )

    # Downgrade: the old report keeps its snapshot; a new report has
    # no Premium section, summary values or CSV rows at all.
    set_free_plan_process_mining_premium(tmp_path, False)
    fetched_old = client.get(_reports_url(org["id"]) + f"/{body['id']}")
    assert (
        fetched_old.json()["content"]["sections"]["premium_process_comparison"]["status"] == "ready"
    )
    disabled = _generate(
        client,
        org["id"],
        report_type="unified",
        website_id=website["id"],
        audience="staff",
    )
    assert disabled.status_code == 201, disabled.text
    disabled_body = disabled.json()
    assert "premium_process_comparison" not in disabled_body["content"]["sections"]
    assert not any(key.startswith("premium_") for key in disabled_body["summary"])
    disabled_url = _reports_url(org["id"]) + f"/{disabled_body['id']}/export"
    disabled_csv = client.get(disabled_url, params={"format": "csv", "audience": "staff"})
    assert "premium_" not in disabled_csv.text
    disabled_json = client.get(disabled_url, params={"format": "json"})
    assert "premium_process_comparison" not in disabled_json.json()["content"]["sections"]
    disabled_pdf = client.get(disabled_url, params={"format": "pdf", "audience": "staff"})
    assert disabled_pdf.status_code == 200, disabled_pdf.text
    assert disabled_pdf.content[:5] == b"%PDF-"

    # Upgrade again: the report created while disabled does not gain
    # a Premium section retroactively.
    set_free_plan_process_mining_premium(tmp_path, True)
    fetched_disabled = client.get(_reports_url(org["id"]) + f"/{disabled_body['id']}")
    assert "premium_process_comparison" not in fetched_disabled.json()["content"]["sections"]


def test_premium_report_missing_inputs_and_org_wide(client, tmp_path):
    """Batch 26.63: missing standard/events and org-wide reports say
    what is missing instead of inventing a comparison."""
    from tests.test_process_premium import (
        _base,
        _put_step_configs,
        _seed_events,
    )
    from tests.test_process_premium import (
        _setup as premium_setup,
    )

    org, website, _ = premium_setup(client, tmp_path, premium_enabled=True)

    missing_both = _generate_unified(client, org["id"], website["id"])
    section = missing_both["content"]["sections"]["premium_process_comparison"]
    assert section["status"] == "missing_both"
    assert section["comparison"]["issues"] == []
    assert "Chưa có quy trình chuẩn" in section["presentation"]["vi"]["conclusion"]
    assert "No standard process" in section["presentation"]["en"]["conclusion"]

    _put_step_configs(
        client,
        _base(org, website),
        [{"activity": "Product Viewed", "sort_order": 0}],
    )
    missing_events = _generate_unified(client, org["id"], website["id"])
    section = missing_events["content"]["sections"]["premium_process_comparison"]
    assert section["status"] == "missing_events"
    assert section["comparison"]["issues"] == []

    _put_step_configs(client, _base(org, website), [])
    _seed_events(
        tmp_path,
        org,
        website,
        [{"case_id": "c1", "activity": "Product Viewed", "minutes": 0}],
    )
    missing_standard = _generate_unified(client, org["id"], website["id"])
    section = missing_standard["content"]["sections"]["premium_process_comparison"]
    assert section["status"] == "missing_standard"
    assert section["comparison"]["issues"] == []

    org_wide = _generate_unified(client, org["id"])
    section = org_wide["content"]["sections"]["premium_process_comparison"]
    assert section["status"] == "needs_website"
    assert section["comparison"] is None
    assert "không ghép dữ liệu" in section["presentation"]["vi"]["conclusion"]
    assert "not merged" in section["presentation"]["en"]["conclusion"]


def test_delete_report_owner_only_and_logged(client):
    """Batch 26.87: Owner deletes a stored report; it is gone from
    list/detail afterwards and the deletion is activity-logged."""
    _client, org, _email = authed_org(client)
    created = _generate(client, org["id"], report_type="unified")
    assert created.status_code == 201, created.text
    report_id = created.json()["id"]

    response = client.delete(f"{_reports_url(org['id'])}/{report_id}")
    assert response.status_code == 204, response.text
    assert client.get(f"{_reports_url(org['id'])}/{report_id}").status_code == 404
    listed = client.get(_reports_url(org["id"]))
    assert listed.status_code == 200
    assert all(item["id"] != report_id for item in listed.json()["items"])
    # Deleting again is a clean 404, not a 500.
    assert client.delete(f"{_reports_url(org['id'])}/{report_id}").status_code == 404

    log = client.get(f"/api/v1/organizations/{org['id']}/activity-log")
    assert log.status_code == 200, log.text
    actions = [item["action"] for item in log.json()["items"]]
    assert "report.deleted" in actions
    # Batch 26.93: the deletion entry carries a readable summary,
    # so the Settings page never falls back to raw detail JSON.
    deleted = next(i for i in log.json()["items"] if i["action"] == "report.deleted")
    assert deleted["summary"]["vi"].startswith("Đã xóa báo cáo tổng hợp")
    assert deleted["summary"]["en"].startswith("Deleted unified report")
