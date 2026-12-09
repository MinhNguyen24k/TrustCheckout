"""Risk Assessment API tests (Phase 9, Workflow 8).

The end-to-end fixture is real data from the earlier phases: a
Phase 6 audit whose auto-detection produced 10 findings (2 high,
6 medium, 2 low — all unreviewed, so equal 0.5 weights) over 4
scanned pages, 3 of them with findings, in all 4 categories; and
the Phase 8 10-case / 30-event CSV import (overall conversion 0.2,
overall fitness ≈ 0.7133). The exact component values that follow
from those inputs are asserted:

* S = (2·100 + 6·60 + 2·25) / 10 = 61.0
* V = 0.7·100·(3/4) + 0.3·100·(4/7) = 52.5 + 17.1429 = 69.6429
  (TRS-1.1: the category term divides by the 7 active Mathur
  categories, not the old 4)
* U = 100·mean(1 − 0.2, 1 − 0.7133) ≈ 54.335
* TRS is recomputed in the test from the returned components and
  weights, so the stored score must match the formula exactly.
"""

from __future__ import annotations

import pytest

from tests.conftest import (
    authed_org,
    create_website,
    login,
    register_verified,
    unique_email,
)
from tests.test_findings import _run_audit, _verified_website
from tests.test_journey import _import_csv
from tests.test_process_mining import _rows


def _setup(client, monkeypatch):
    _, org, owner_email = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    job = _run_audit(client, org["id"], website["id"], monkeypatch)
    dataset = _import_csv(client, org["id"], website["id"], _rows())
    return org, website, job, dataset, owner_email


def _compute_url(org_id, website_id):
    return f"/api/v1/organizations/{org_id}/websites/{website_id}/risk/compute"


def _list_url(org_id, website_id):
    return f"/api/v1/organizations/{org_id}/websites/{website_id}/risk"


def _compute(client, org_id, website_id, **json):
    return client.post(_compute_url(org_id, website_id), json=json)


def test_compute_end_to_end_exact_components_and_reproducible(client, monkeypatch):
    org, website, job, dataset, owner_email = _setup(client, monkeypatch)

    response = _compute(client, org["id"], website["id"])
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["formula_version"] == "TRS-1.1"
    assert body["status"] == "computed"
    assert body["dataset_id"] is None
    assert body["audit_job_id"] is None

    components = body["components"]
    assert components["severity"] == 61.0
    assert components["visibility"] == 69.6429
    assert components["user_control"] == pytest.approx(54.335, abs=0.01)
    assert components["evidence_confidence"] is not None
    assert 0 <= components["evidence_confidence"] <= 100

    # The stored score must equal the formula applied to the
    # returned components (weights renormalised over present ones).
    weights = components["weights_used"]
    expected = sum(components[name] * w for name, w in weights.items()) / sum(weights.values())
    assert body["score"] == pytest.approx(expected, abs=0.001)
    assert body["band"] == "high"
    # Batch 26.30: computer resolved to name/email, not just UUID.
    assert body["computed_by_email"] == owner_email
    assert body["computed_by_name"]

    inputs = body["inputs"]
    assert inputs["findings"]["total_findings"] == 10
    assert inputs["findings"]["counted_findings"] == 10
    assert inputs["findings"]["unreviewed"] == 10
    assert inputs["findings"]["pages_scanned"] == 4
    assert inputs["findings"]["pages_with_findings"] == 3
    assert inputs["findings"]["distinct_categories"] == 4
    assert inputs["journey"]["total_sessions"] == 10
    assert inputs["journey"]["overall_conversion"] == 0.2
    assert inputs["process_mining"]["total_cases"] == 10
    assert inputs["process_mining"]["overall_fitness"] == pytest.approx(0.7133, abs=0.001)
    assert inputs["process_mining"]["slowest_transition"] is not None
    assert inputs["process_mining"]["slowest_transition"]["from_activity"] == "Product Viewed"

    # Batch #25: the IMT profile rides on the stored snapshot
    # (``inputs.findings.imt`` — the HTTP response model has no
    # top-level ``imt`` field yet, so the profile is read from the
    # snapshot here), computed from the same 10 counted findings
    # (all unreviewed, so total review weight 5.0). The TRS
    # components and score above are unchanged by it. Hand-computed
    # from the re-mapped rules: scarcity 2 (SC-01, SC-03),
    # urgency 1 (UR-01), sneaking 4 (SN-01, SN-02, HC-01, HC-02),
    # forced_action 3 (PR-01–PR-03) — so quantity = 2.0 + 1.5 +
    # 1.0 + 0.5 = 5.0, quality = 2.0, relevance = 3.5, clarity = 3.5.
    imt = inputs["findings"]["imt"]
    assert imt is not None
    assert imt["source"] == "detection_rule_maxims"
    assert imt["unmapped_findings"] == 0
    assert imt["category_fallback_findings"] == 0
    assert imt["by_maxim"] == {
        "quality": 2.0,
        "quantity": 5.0,
        "relevance": 3.5,
        "clarity": 3.5,
    }
    assert imt["most_violated"] == ["quantity"]
    assert imt["dominant_category"] == "sneaking"
    assert imt["by_category"] == {
        "sneaking": 2.0,
        "forced_action": 1.5,
        "scarcity": 1.0,
        "urgency": 0.5,
    }
    assert sum(imt["by_category"].values()) == pytest.approx(5.0)

    # Re-computing with the same inputs gives the same score and a
    # second stored assessment; history is append-only.
    second = _compute(client, org["id"], website["id"])
    assert second.status_code == 201, second.text
    assert second.json()["score"] == body["score"]
    assert second.json()["id"] != body["id"]

    listing = client.get(_list_url(org["id"], website["id"]))
    assert listing.status_code == 200, listing.text
    assert listing.json()["total"] == 2
    assert listing.json()["items"][0]["id"] == second.json()["id"]

    latest = client.get(_list_url(org["id"], website["id"]) + "/latest")
    assert latest.status_code == 200, latest.text
    assert latest.json()["id"] == second.json()["id"]

    fetched = client.get(_list_url(org["id"], website["id"]) + f"/{body['id']}")
    assert fetched.status_code == 200, fetched.text
    assert fetched.json()["score"] == body["score"]
    assert fetched.json()["inputs"] == body["inputs"]
    assert fetched.json()["inputs"]["findings"]["imt"] == imt


def test_compute_without_body_succeeds(client, monkeypatch):
    """Same pattern as recommendations generate: ComputeRiskRequest is
    all-optional, so a body-less POST must work exactly like {}."""
    org, website, job, dataset, _ = _setup(client, monkeypatch)

    response = client.post(_compute_url(org["id"], website["id"]))
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["formula_version"] == "TRS-1.1"
    assert body["status"] == "computed"
    assert body["score"] is not None
    assert body["dataset_id"] is None
    assert body["audit_job_id"] is None


def test_compute_scoped_to_audit_job_and_dataset(client, monkeypatch):
    org, website, job, dataset, _ = _setup(client, monkeypatch)
    response = _compute(
        client,
        org["id"],
        website["id"],
        audit_job_id=job["id"],
        dataset_id=dataset["id"],
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["audit_job_id"] == job["id"]
    assert body["dataset_id"] == dataset["id"]
    assert body["score"] is not None
    assert body["inputs"]["findings"]["audit_job_id"] == job["id"]


def test_empty_website_has_null_score_not_zero(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    response = _compute(client, org["id"], website["id"])
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["score"] is None
    assert body["band"] is None
    assert body["status"] == "insufficient_data"
    assert body["components"] == {
        "severity": None,
        "visibility": None,
        "user_control": None,
        "evidence_confidence": None,
        "weights_used": {},
    }
    latest = client.get(_list_url(org["id"], website["id"]) + "/latest")
    assert latest.status_code == 200, latest.text
    assert latest.json()["score"] is None


def test_viewer_can_read_but_not_compute_and_cross_org_is_404(client, monkeypatch):
    org, website, _, _, owner_email = _setup(client, monkeypatch)
    _compute(client, org["id"], website["id"])

    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": viewer_email, "role": "viewer"},
    )
    assert response.status_code == 201, response.text
    login(client, viewer_email)

    assert client.get(_list_url(org["id"], website["id"])).status_code == 200
    assert client.get(_list_url(org["id"], website["id"]) + "/latest").status_code == 200
    denied = _compute(client, org["id"], website["id"])
    assert denied.status_code == 403, denied.text

    # A user from another org sees 404, never the assessment.
    login(client, owner_email)
    _, other_org, _ = authed_org(client, unique_email("other"))
    assert client.get(_list_url(other_org["id"], website["id"])).status_code == 404
    assert _compute(client, other_org["id"], website["id"]).status_code == 404


def test_inverted_date_range_is_422_and_unknown_website_is_404(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    response = _compute(
        client,
        org["id"],
        website["id"],
        start="2026-11-03T00:00:00Z",
        end="2026-11-02T00:00:00Z",
    )
    assert response.status_code == 422, response.text
    assert (
        client.get(_list_url(org["id"], "00000000-0000-0000-0000-000000000000")).status_code == 404
    )


def test_latest_404_when_nothing_computed(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    assert client.get(_list_url(org["id"], website["id"]) + "/latest").status_code == 404
