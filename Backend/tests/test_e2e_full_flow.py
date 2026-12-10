"""End-to-end validation (Phase 13, Workflows 1–11).

One test walks the complete business flow through the real API, in
the order the master prompt lists it, and asserts the real outputs
at every step — register → verify → login → organization → website
→ website verification → CSV import → audit → dark-pattern
detection → human review → journey funnel → process mining → risk
assessment → recommendations (+ lifecycle) → report → export →
settings → overview → activity log.

The audit step uses the Phase 6 fixture collector (a small site
whose pages contain one pattern per category) because a completed
audit against a real public site cannot run in this VM: public
hostnames resolve to CGNAT addresses the SSRF guard correctly
rejects, and the browser cannot tunnel out (see the Phase 5 caveat
in the README). The crawl, detection and review all run through the
real code paths — only the page source is a fixture. The same
limitation applies to the demo script in ``Backend/scripts/``.
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest

from tests.conftest import (
    authed_org,
    create_website,
    login,
    register,
    set_free_plan_process_mining_premium,
    unique_email,
    verify,
)
from tests.test_findings import _run_audit, _verified_website
from tests.test_journey import MAPPING
from tests.test_process_mining import _rows
from tests.test_recommendations import _confirm_findings

FIXTURES = Path(__file__).parent / "fixtures"


def _org_url(org_id):
    return f"/api/v1/organizations/{org_id}"


def test_demo_dataset_matches_the_test_fixture():
    """``demo_events.csv`` is the same 10-case / 30-event dataset the
    Phase 7/8 tests pin — the file and the fixture cannot drift."""
    with open(FIXTURES / "demo_events.csv", newline="") as handle:
        rows = list(csv.reader(handle))
    assert rows[0] == ["event_id", "session_id", "event_type", "timestamp", "page_url"]
    data = [tuple(row) for row in rows[1:]]
    expected = [(e, c, a, t, "https://shop.example.com/x") for e, c, a, t in _rows()]
    assert data == expected
    assert len(data) == 30


def test_full_business_flow_end_to_end(client, tmp_path, monkeypatch):
    set_free_plan_process_mining_premium(tmp_path, False)  # existing views ungated (26.45)
    # -- Workflow 1: register, verify, login, organization. ----------
    email = unique_email("e2e-owner")
    body = register(client, email)
    assert body["dev_verification_url"]
    verify(client, body["dev_verification_url"])
    login(client, email)
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200, me.text
    assert me.json()["email"] == email

    org_response = client.post("/api/v1/organizations", json={"name": "Acme Shop"})
    assert org_response.status_code == 201, org_response.text
    org = org_response.json()
    org_id = org["id"]

    # -- Workflow 2: website + ownership verification. --------------
    website_body = create_website(client, org_id, "https://shop.example.com")
    website = website_body["website"]
    assert website["status"] == "pending_verification"
    website_id = website["id"]
    # The verification fetch is mocked (as in test_findings): in
    # this VM the real fetch is blocked by the SSRF guard because
    # public hostnames resolve to CGNAT addresses.
    token = website_body["verification"]["token"]
    import app.services.website_verification as verifier

    async def fake_fetch(fetch_url: str) -> str:
        return (
            f'<html><head><meta name="trustcheckout-verification" content="{token}"></head></html>'
        )

    monkeypatch.setattr(verifier, "fetch_url_text", fake_fetch)
    verify_response = client.post(f"{_org_url(org_id)}/websites/{website_id}/verify")
    assert verify_response.status_code == 200, verify_response.text
    assert verify_response.json()["verified"] is True
    website = client.get(f"{_org_url(org_id)}/websites/{website_id}").json()
    assert website["status"] == "verified"

    # -- Workflow 5: CSV import (the labelled demo dataset). --------
    with open(FIXTURES / "demo_events.csv", "rb") as handle:
        upload = client.post(
            f"{_org_url(org_id)}/imports",
            data={"website_id": website_id},
            files={"file": ("demo_events.csv", handle.read(), "text/csv")},
        )
    assert upload.status_code == 201, upload.text
    import_id = upload.json()["import_job"]["id"]
    preview = client.post(
        f"{_org_url(org_id)}/imports/{import_id}/preview", json={"mapping": MAPPING}
    )
    assert preview.status_code == 200, preview.text
    quality = preview.json()["quality_report"]
    assert quality["total_rows"] == 30
    assert quality["valid_rows"] == 30
    assert quality["invalid_rows"] == 0
    assert quality["duplicate_rows"] == 0
    confirm = client.post(f"{_org_url(org_id)}/imports/{import_id}/confirm", json={})
    assert confirm.status_code == 201, confirm.text
    dataset = confirm.json()["dataset"]
    assert dataset["total_events"] == 30

    # -- Workflows 3 + 4: audit (fixture collector) + detection. ----
    job = _run_audit(client, org_id, website_id, monkeypatch)
    assert job["status"] == "completed"
    audit_id = job["id"]
    report = client.get(f"{_org_url(org_id)}/websites/{website_id}/audits/{audit_id}/report")
    assert report.status_code == 200, report.text
    summary = report.json()["summary"]
    assert summary["pages_collected"] == 4
    assert summary["findings"]["total"] == 10
    assert summary["findings"]["by_category"] == {
        "scarcity": 2,
        "urgency": 1,
        "sneaking": 4,
        "forced_action": 3,
        "misdirection": 0,
        "social_proof": 0,
        "obstruction": 0,
        "hidden_costs": 0,
        "preselection": 0,
    }

    # Human review: two findings confirmed, the rest stay unreviewed.
    confirmed = _confirm_findings(client, org_id, {"PR-01", "SC-01"})
    assert len(confirmed) == 2

    # -- Workflow 6: customer journey funnel. ------------------------
    funnel = client.get(f"{_org_url(org_id)}/websites/{website_id}/journey/funnel")
    assert funnel.status_code == 200, funnel.text
    funnel_body = funnel.json()
    assert funnel_body["totals"]["total_sessions"] == 10
    assert funnel_body["totals"]["total_events"] == 30
    assert [s["sessions_reached"] for s in funnel_body["funnel"]] == [10, 7, 5, 3, 2]
    assert funnel_body["totals"]["completed_sessions"] == 2
    assert funnel_body["funnel"][-1]["overall_conversion"] == 0.2
    assert funnel_body["abandonment"]["top_abandonment_step"] == "Added to Cart"

    # -- Workflow 7: process mining. ---------------------------------
    dfg = client.get(f"{_org_url(org_id)}/websites/{website_id}/process-mining/dfg")
    assert dfg.status_code == 200, dfg.text
    assert dfg.json()["totals"]["total_transitions"] == 20
    conformance = client.get(f"{_org_url(org_id)}/websites/{website_id}/process-mining/conformance")
    assert conformance.status_code == 200, conformance.text
    conformance_body = conformance.json()["conformance"]
    assert conformance_body["overall_fitness"] == pytest.approx(0.7133, abs=0.001)
    assert conformance_body["conforming_cases"] == 2
    bottlenecks = client.get(f"{_org_url(org_id)}/websites/{website_id}/process-mining/bottlenecks")
    assert bottlenecks.status_code == 200, bottlenecks.text
    slowest = bottlenecks.json()["bottlenecks"]["slowest_transition"]
    assert slowest["from_activity"] == "Product Viewed"
    assert slowest["to_activity"] == "Order Completed"
    assert slowest["median_seconds"] == 1200.0

    # -- Workflow 8: risk assessment (TRS-1.1). ----------------------
    risk_response = client.post(f"{_org_url(org_id)}/websites/{website_id}/risk/compute", json={})
    assert risk_response.status_code == 201, risk_response.text
    risk = risk_response.json()
    assert risk["formula_version"] == "TRS-1.1"
    assert risk["band"] == "high"
    # Two findings are now confirmed, so S is no longer the
    # all-unreviewed 61.0 — it must be recomputed from the returned
    # inputs, and the stored score must match the formula exactly.
    components = risk["components"]
    weights = components["weights_used"]
    expected = sum(components[name] * w for name, w in weights.items()) / sum(weights.values())
    assert risk["score"] == pytest.approx(expected, abs=0.001)
    assert risk["inputs"]["findings"]["total_findings"] == 10
    assert risk["inputs"]["findings"]["confirmed"] == 2
    assert risk["inputs"]["journey"]["overall_conversion"] == 0.2
    assert risk["inputs"]["process_mining"]["overall_fitness"] == pytest.approx(0.7133, abs=0.001)

    # -- Workflow 9: recommendations (BPS-1.0) + lifecycle. ----------
    gen = client.post(f"{_org_url(org_id)}/websites/{website_id}/recommendations/generate", json={})
    assert gen.status_code == 201, gen.text
    created = gen.json()["created"]
    assert len(created) == 7, gen.json()
    recs = client.get(f"{_org_url(org_id)}/websites/{website_id}/recommendations")
    assert recs.status_code == 200, recs.text
    assert recs.json()["total"] == 7
    top = recs.json()["items"][0]
    assert top["bps_score"] is not None
    assert top["priority"] in {"low", "medium", "high", "critical"}
    pr01 = next(item for item in created if item["evidence"].get("rule_id") == "PR-01")
    rec_url = f"{_org_url(org_id)}/websites/{website_id}/recommendations/{pr01['id']}"
    for next_status in ("pending_review", "approved", "in_progress", "completed"):
        moved = client.patch(rec_url + "/status", json={"status": next_status})
        assert moved.status_code == 200, moved.text
        assert moved.json()["status"] == next_status
    history = client.get(rec_url + "/history")
    assert history.status_code == 200, history.text
    # History is append-only and includes the creation entry
    # (Draft) plus one entry per transition.
    assert [h["to_status"] for h in history.json()["items"]] == [
        "draft",
        "pending_review",
        "approved",
        "in_progress",
        "completed",
    ]
    # (Re-generation is checked at the end, after the report, so
    # the report snapshot below still shows the 7 recommendations
    # generated in this flow.)

    # -- Workflow 10: management summary report + exports. -----------
    report_response = client.post(
        f"{_org_url(org_id)}/reports",
        json={"report_type": "management_summary", "website_id": website_id},
    )
    assert report_response.status_code == 201, report_response.text
    report_body = report_response.json()
    assert report_body["status"] == "generated"
    assert report_body["summary"]["total_findings"] == 10
    assert report_body["summary"]["confirmed_findings"] == 2
    assert report_body["summary"]["overall_conversion"] == 0.2
    assert report_body["summary"]["overall_fitness"] == pytest.approx(0.7133, abs=0.001)
    assert report_body["summary"]["total_recommendations"] == 7
    # One recommendation was Completed by the lifecycle above.
    assert report_body["summary"]["open_recommendations"] == 6
    assert report_body["summary"]["trs_score"] == risk["score"]
    report_id = report_body["id"]
    exported = client.get(f"{_org_url(org_id)}/reports/{report_id}/export")
    assert exported.status_code == 200, exported.text
    assert exported.json()["content"] == report_body["content"]
    csv_export = client.get(
        f"{_org_url(org_id)}/reports/{report_id}/export", params={"format": "csv"}
    )
    assert csv_export.status_code == 200, csv_export.text
    csv_rows = {r["metric"]: r["value"] for r in csv.DictReader(io.StringIO(csv_export.text))}
    assert csv_rows["total_findings"] == "10"
    assert csv_rows["total_recommendations"] == "7"
    assert csv_rows["trs_score"] == str(risk["score"])

    # -- Workflow 11: settings + overview + activity log. ------------
    settings = client.patch(
        f"{_org_url(org_id)}/settings",
        json={"timezone": "Asia/Ho_Chi_Minh", "default_language": "vi"},
    )
    assert settings.status_code == 200, settings.text
    assert settings.json()["timezone"] == "Asia/Ho_Chi_Minh"
    assert settings.json()["default_language"] == "vi"

    overview = client.get(f"{_org_url(org_id)}/overview")
    assert overview.status_code == 200, overview.text
    overview_body = overview.json()
    assert overview_body["websites"]["total"] == 1
    assert overview_body["websites"]["verified"] == 1
    modules = overview_body["modules"]
    assert modules["audits"]["count"] == 1
    assert modules["dark_patterns"]["count"] == 10
    assert modules["datasets"]["count"] == 1
    assert modules["customer_journey"]["count"] == 10
    assert modules["process_mining"]["count"] == 10
    assert modules["risk_assessments"]["count"] == 1
    assert modules["recommendations"]["count"] == 7
    assert modules["reports"]["count"] == 1
    assert all(m["status"] == "available" for m in modules.values())

    log = client.get(f"{_org_url(org_id)}/activity-log")
    assert log.status_code == 200, log.text
    actions = {item["action"] for item in log.json()["items"]}
    for expected_action in (
        "audit.created",
        "finding.reviewed",
        "risk.computed",
        "recommendation.status_changed",
        "report.generated",
        "settings.updated",
    ):
        assert expected_action in actions, actions

    # -- Re-generation (Phase 10 rule): a fresh recommendation is
    # created only for the source whose recommendation reached a
    # terminal state (Completed) — the other six sources still have
    # open ones and are skipped. This is not a duplicate.
    regen = client.post(
        f"{_org_url(org_id)}/websites/{website_id}/recommendations/generate", json={}
    )
    assert regen.status_code == 201, regen.text
    assert len(regen.json()["created"]) == 1
    assert regen.json()["created"][0]["evidence"].get("rule_id") == "PR-01"
    assert len(regen.json()["skipped"]) == 6

    # -- The flow ends where it must: logged out, everything is 401. --
    assert client.post("/api/v1/auth/logout").status_code == 200
    assert client.get(f"{_org_url(org_id)}/overview").status_code == 401
    assert client.get("/api/v1/auth/me").status_code == 401


def test_e2e_empty_website_flow_stays_honest(client, monkeypatch):
    """The same flow on a website with no data: every step returns
    an honest empty result, never a fabricated number."""
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)

    funnel = client.get(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/journey/funnel"
    )
    assert funnel.status_code == 200
    assert funnel.json()["totals"]["total_sessions"] == 0
    assert [s["sessions_reached"] for s in funnel.json()["funnel"]] == [0, 0, 0, 0, 0]
    assert funnel.json()["funnel"][-1]["overall_conversion"] is None

    risk = client.post(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/risk/compute",
        json={},
    )
    assert risk.status_code == 201, risk.text
    assert risk.json()["score"] is None
    assert risk.json()["status"] == "insufficient_data"

    gen = client.post(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/recommendations/generate",
        json={},
    )
    assert gen.status_code == 201, gen.text
    assert gen.json()["created"] == []

    report = client.post(
        f"/api/v1/organizations/{org['id']}/reports",
        json={"report_type": "management_summary", "website_id": website["id"]},
    )
    assert report.status_code == 201, report.text
    assert report.json()["summary"]["total_findings"] == 0
    assert report.json()["summary"]["trs_score"] is None
