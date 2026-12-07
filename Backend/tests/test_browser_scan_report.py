"""Browser-scan report (batch #23).

Browser scans used to produce no report: only a DetectionRun
(source "browser") + findings + screenshot. With server audit
creation gone from the UI, the extension is the primary scan path,
so one scan needs a readable report of its own:

- GET .../websites/{website_id}/browser-scans/{run_id} — the run,
  the page URL, that run's findings grouped by category / severity
  / status, the stored HTML path (``run.html_path``) and the
  screenshot URL.
- POST /reports with ``report_type="dark_pattern_findings"`` and
  ``detection_run_id`` — a normal stored Report whose findings
  section holds ONLY that run's findings (counts from the run's
  real findings, nothing invented).

A website-wide findings report already included browser findings
(the filter joins through the run's website); this file also pins
that their ``audit_job_id`` is a real null, not the string "None".
"""

from __future__ import annotations

import uuid
from pathlib import Path

from tests.conftest import (
    authed_org,
    create_org,
    create_website,
    login,
    register_verified,
    unique_email,
)
from tests.test_browser_scans import FIXTURE, SMALL_HTML
from tests.test_risk import _setup

REPORTS = "/api/v1/organizations/{org_id}/reports"


def _scan_url(org_id: str, website_id: str) -> str:
    return f"/api/v1/organizations/{org_id}/websites/{website_id}/browser-scans"


def _scan(client, org_id, website_id, url="https://shop.example.com/checkout", html=SMALL_HTML):
    response = client.post(
        _scan_url(org_id, website_id),
        json={"url": url, "html": html, "title": "Checkout"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _scan_detail_url(org_id, website_id, run_id):
    return f"/api/v1/organizations/{org_id}/websites/{website_id}/browser-scans/{run_id}"


def _generate(client, org_id, **json):
    return client.post(REPORTS.format(org_id=org_id), json=json)


# ---------------------------------------------------------------------------
# GET one browser scan
# ---------------------------------------------------------------------------


def test_get_browser_scan_returns_run_url_and_grouped_findings(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    created = _scan(client, org["id"], website["id"])
    run_id = created["run"]["id"]

    response = client.get(_scan_detail_url(org["id"], website["id"], run_id))
    assert response.status_code == 200, response.text
    body = response.json()

    run = body["run"]
    assert run["id"] == run_id
    assert run["source"] == "browser"
    assert run["audit_job_id"] is None
    assert run["status"] == "completed"
    assert run["pages_scanned"] == 1
    assert run["findings_created"] == 1
    assert run["rules_version"] == "7.0"
    assert run["html_path"] == f"browser-scans/{run_id}.html"
    assert run["screenshot_url"] is None
    assert run["started_at"] is not None
    assert run["finished_at"] is not None

    assert body["url"] == "https://shop.example.com/checkout"
    assert body["total_findings"] == 1
    assert body["by_category"] == {"scarcity": 1}
    assert body["by_severity"] == {"medium": 1}
    assert body["by_status"] == {"unreviewed": 1}
    assert len(body["findings"]) == 1
    assert body["findings"][0]["rule_id"] == "SC-01"
    assert body["findings"][0]["source"] == "browser"


def test_get_browser_scan_with_ten_findings_groups_all(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    html = Path(FIXTURE).read_text(encoding="utf-8")
    created = _scan(client, org["id"], website["id"], html=html)
    run_id = created["run"]["id"]

    response = client.get(_scan_detail_url(org["id"], website["id"], run_id))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total_findings"] == 10
    assert body["run"]["findings_created"] == 10
    assert body["by_category"] == {
        "scarcity": 2,
        "sneaking": 4,
        "urgency": 1,
        "forced_action": 3,
    }
    assert sum(body["by_severity"].values()) == 10
    assert body["by_status"] == {"unreviewed": 10}
    assert {f["rule_id"] for f in body["findings"]} == {
        "HC-01",
        "HC-02",
        "PR-01",
        "PR-02",
        "PR-03",
        "SC-01",
        "UR-01",
        "SC-03",
        "SN-01",
        "SN-02",
    }


def test_get_browser_scan_404s(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    created = _scan(client, org["id"], website["id"])
    run_id = created["run"]["id"]

    # Unknown run id.
    assert (
        client.get(_scan_detail_url(org["id"], website["id"], str(uuid.uuid4()))).status_code == 404
    )
    # The run under another website: a website of a second org
    # (Free allows only 1 website per org, so the second website
    # lives in another user's org) — the website lookup 404s.
    other_email = unique_email("other")
    register_verified(client, other_email)
    login(client, other_email)
    other_org = create_org(client, "Other Org")
    other_website = create_website(client, other_org["id"])["website"]
    assert client.get(_scan_detail_url(org["id"], other_website["id"], run_id)).status_code == 404
    # The same run under the other org's ids: the run belongs to
    # org A, so org B cannot read it.
    assert (
        client.get(_scan_detail_url(other_org["id"], other_website["id"], run_id)).status_code
        == 404
    )


def test_get_browser_scan_requires_auth_and_read_permission(client):
    client, org, owner_email = authed_org(client)
    website = create_website(client, org["id"])["website"]
    created = _scan(client, org["id"], website["id"])
    run_id = created["run"]["id"]

    client.cookies.clear()
    assert client.get(_scan_detail_url(org["id"], website["id"], run_id)).status_code == 401

    # A Viewer may read it (finding.read), like the findings list.
    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    login(client, owner_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": viewer_email, "role": "viewer"},
    )
    assert response.status_code == 201, response.text
    login(client, viewer_email)
    assert client.get(_scan_detail_url(org["id"], website["id"], run_id)).status_code == 200


def test_get_browser_scan_top_level_aliases_match_run(client):
    """Coordinator fix (batch #23): the Audits page reads
    pages_scanned / findings_created / html_path / screenshot_url
    and findings_by_* at the top level, not under run / by_*."""
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    created = _scan(client, org["id"], website["id"])
    run_id = created["run"]["id"]

    response = client.get(_scan_detail_url(org["id"], website["id"], run_id))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["pages_scanned"] == 1
    assert body["findings_created"] == 1
    assert body["html_path"] == f"browser-scans/{run_id}.html"
    assert body["screenshot_url"] is None
    assert body["findings_by_category"] == {"scarcity": 1}
    assert body["findings_by_severity"] == {"medium": 1}
    assert body["findings_by_status"] == {"unreviewed": 1}


# ---------------------------------------------------------------------------
# GET list of browser scans
# ---------------------------------------------------------------------------


def test_list_browser_scans_newest_first_with_url(client):
    """Coordinator fix (batch #23): the Audits page history list
    needs GET .../browser-scans — the detail endpoint alone cannot
    list scans."""
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    first = _scan(client, org["id"], website["id"], url="https://shop.example.com/checkout")
    second = _scan(client, org["id"], website["id"], url="https://shop.example.com/product")

    response = client.get(_scan_url(org["id"], website["id"]))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    assert [item["id"] for item in body["items"]] == [
        second["run"]["id"],
        first["run"]["id"],
    ]
    assert body["items"][0]["url"] == "https://shop.example.com/product"
    assert body["items"][1]["url"] == "https://shop.example.com/checkout"
    assert all(item["source"] == "browser" for item in body["items"])


def test_list_browser_scans_empty_and_scoped_to_website(client):
    client, org, owner_email = authed_org(client)
    website = create_website(client, org["id"])["website"]

    response = client.get(_scan_url(org["id"], website["id"]))
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 0
    assert response.json()["items"] == []

    # A scan on another website (another org, Free allows 1
    # website per org) must not leak into this website's list.
    other_email = unique_email("other")
    register_verified(client, other_email)
    login(client, other_email)
    other_org = create_org(client, "Other Org")
    other_website = create_website(client, other_org["id"])["website"]
    _scan(client, other_org["id"], other_website["id"])
    login(client, owner_email)
    response = client.get(_scan_url(org["id"], website["id"]))
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 0


# ---------------------------------------------------------------------------
# POST /reports scoped to one browser scan
# ---------------------------------------------------------------------------


def test_report_scoped_to_one_browser_scan(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    first = _scan(client, org["id"], website["id"])  # 1 finding (SC-01)
    # A second scan on the same website must NOT leak into the
    # first scan's report.
    _scan(
        client,
        org["id"],
        website["id"],
        url="https://shop.example.com/product",
        html=Path(FIXTURE).read_text(encoding="utf-8"),
    )

    response = _generate(
        client,
        org["id"],
        report_type="dark_pattern_findings",
        detection_run_id=first["run"]["id"],
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["report_type"] == "dark_pattern_findings"
    assert body["website_id"] == website["id"]
    assert body["scope"]["detection_run_id"] == first["run"]["id"]
    assert body["scope"]["audit_job_id"] is None

    findings = body["content"]["sections"]["findings"]
    assert findings["total"] == 1
    assert findings["by_category"] == {"scarcity": 1}
    assert findings["by_status"] == {"unreviewed": 1}
    assert [f["rule_id"] for f in findings["findings"]] == ["SC-01"]
    assert findings["findings"][0]["detection_run_id"] == first["run"]["id"]
    assert findings["findings"][0]["audit_job_id"] is None
    assert body["summary"]["total_findings"] == 1

    # The stored report is fetchable and keeps the same snapshot.
    fetched = client.get(f"{REPORTS.format(org_id=org['id'])}/{body['id']}")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["content"]["sections"]["findings"]["total"] == 1


def test_report_scoped_to_scan_derives_website_when_not_given(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    created = _scan(client, org["id"], website["id"])

    # No website_id at all: the website comes from the run.
    response = _generate(
        client,
        org["id"],
        report_type="dark_pattern_findings",
        detection_run_id=created["run"]["id"],
    )
    assert response.status_code == 201, response.text
    assert response.json()["website_id"] == website["id"]


def test_report_detection_run_id_rejected_for_other_types(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    created = _scan(client, org["id"], website["id"])

    response = _generate(
        client,
        org["id"],
        report_type="audit",
        website_id=website["id"],
        detection_run_id=created["run"]["id"],
    )
    assert response.status_code == 422, response.text


def test_report_detection_run_id_must_be_a_browser_run(client, monkeypatch):
    # _setup builds a real audit whose auto-detection produced an
    # audit run; scoping a report to it is a 422, not a silent
    # website-wide report.
    org, website, job, _, _ = _setup(client, monkeypatch)
    response = client.get(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}"
        f"/audits/{job['id']}/detection-runs"
    )
    assert response.status_code == 200, response.text
    audit_run_id = response.json()["items"][0]["id"]
    assert response.json()["items"][0]["source"] == "audit"

    response = _generate(
        client,
        org["id"],
        report_type="dark_pattern_findings",
        detection_run_id=audit_run_id,
    )
    assert response.status_code == 422, response.text


def test_report_detection_run_id_of_another_org_is_404(client):
    client, org_a, _ = authed_org(client)
    website_a = create_website(client, org_a["id"])["website"]
    created = _scan(client, org_a["id"], website_a["id"])

    other_email = unique_email("other")
    register_verified(client, other_email)
    login(client, other_email)
    org_b = create_org(client, "Other Org")
    website_b = create_website(client, org_b["id"])["website"]

    response = _generate(
        client,
        org_b["id"],
        report_type="dark_pattern_findings",
        website_id=website_b["id"],
        detection_run_id=created["run"]["id"],
    )
    assert response.status_code == 404, response.text


def test_website_wide_findings_report_includes_browser_findings(client):
    client, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    created = _scan(client, org["id"], website["id"])

    response = _generate(
        client,
        org["id"],
        report_type="dark_pattern_findings",
        website_id=website["id"],
    )
    assert response.status_code == 201, response.text
    body = response.json()
    findings = body["content"]["sections"]["findings"]
    assert findings["total"] == 1
    assert findings["findings"][0]["rule_id"] == "SC-01"
    # Browser findings carry a real null audit_job_id — never the
    # string "None".
    assert findings["findings"][0]["audit_job_id"] is None
    assert findings["findings"][0]["detection_run_id"] == created["run"]["id"]
    assert body["scope"]["detection_run_id"] is None
