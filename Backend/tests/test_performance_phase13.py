"""Performance checks (Phase 13, master prompt §13).

No load-test tool is run and no throughput number is invented:
each check times one real endpoint call against the real
10-finding / 10-case fixture and asserts a generous upper bound
(30 s — this VM is slow; the numbers below are the observed
values, recorded in ``docs/phase13/PERFORMANCE.md``). The point
of the bounds is regression detection (an endpoint that suddenly
takes minutes), not a performance claim. Timings are printed so
``pytest -s`` shows them, and the same fixture is used by the
E2E and security tests, so the numbers are comparable.
"""

from __future__ import annotations

import time

from tests.conftest import set_free_plan_process_mining_premium
from tests.test_risk import _setup

# Generous upper bound per single endpoint call on the fixture
# data, in seconds. The observed values on this VM are an order of
# magnitude below these; the bound only guards against a
# pathological regression (e.g. an N+1 query or an unbounded
# PM4Py replay).
MAX_SECONDS_PER_CALL = 30.0


def _timed(client, label, method, url, **kwargs):
    start = time.perf_counter()
    response = client.request(method, url, **kwargs)
    elapsed = time.perf_counter() - start
    print(f"\n[perf] {label}: {elapsed:.3f}s -> {response.status_code}")
    assert response.status_code in (200, 201), response.text
    assert elapsed < MAX_SECONDS_PER_CALL, (label, elapsed)
    return response, elapsed


def test_heavy_endpoints_on_fixture_data(client, tmp_path, monkeypatch):
    set_free_plan_process_mining_premium(tmp_path, False)  # existing views ungated (26.45)
    """Time the heaviest read/compute endpoints on the shared
    fixture (10 findings, 30 events, 10 cases)."""
    org, website, job, dataset, _ = _setup(client, monkeypatch)
    org_id, website_id = org["id"], website["id"]
    base = f"/api/v1/organizations/{org_id}/websites/{website_id}"
    timings: dict[str, float] = {}

    _, timings["journey_funnel"] = _timed(client, "journey funnel", "GET", f"{base}/journey/funnel")
    _, timings["journey_sessions"] = _timed(
        client, "journey sessions", "GET", f"{base}/journey/sessions"
    )
    _, timings["process_mining_dfg"] = _timed(
        client, "process-mining DFG", "GET", f"{base}/process-mining/dfg"
    )
    _, timings["process_mining_variants"] = _timed(
        client, "process-mining variants", "GET", f"{base}/process-mining/variants"
    )
    _, timings["process_mining_bottlenecks"] = _timed(
        client,
        "process-mining bottlenecks",
        "GET",
        f"{base}/process-mining/bottlenecks",
    )
    _, timings["process_mining_conformance"] = _timed(
        client,
        "process-mining conformance",
        "GET",
        f"{base}/process-mining/conformance",
    )
    _, timings["risk_compute"] = _timed(
        client, "risk compute", "POST", f"{base}/risk/compute", json={}
    )
    _, timings["recommendations_generate"] = _timed(
        client,
        "recommendations generate",
        "POST",
        f"{base}/recommendations/generate",
        json={},
    )

    report, timings["report_generate"] = _timed(
        client,
        "report generate (management summary)",
        "POST",
        f"/api/v1/organizations/{org_id}/reports",
        json={"report_type": "management_summary", "website_id": website_id},
    )
    report_id = report.json()["id"]
    _, timings["report_export_json"] = _timed(
        client,
        "report export JSON",
        "GET",
        f"/api/v1/organizations/{org_id}/reports/{report_id}/export",
    )
    _, timings["report_export_csv"] = _timed(
        client,
        "report export CSV",
        "GET",
        f"/api/v1/organizations/{org_id}/reports/{report_id}/export",
        params={"format": "csv"},
    )
    _, timings["overview"] = _timed(
        client, "overview", "GET", f"/api/v1/organizations/{org_id}/overview"
    )

    # Every heavy endpoint answered well inside the bound, and the
    # slowest one is named explicitly so a regression is visible.
    slowest = max(timings, key=timings.get)
    print(f"\n[perf] slowest: {slowest} ({timings[slowest]:.3f}s)")
    assert timings[slowest] < MAX_SECONDS_PER_CALL
