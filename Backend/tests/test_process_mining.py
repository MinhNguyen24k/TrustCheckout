"""Process Mining API tests (Phase 8, Workflow 7).

The DFG, variants, bottlenecks and conformance are computed from a
real CSV import (upload → preview → confirm, Phase 4) and the exact
counts, times and fitness values are asserted — no demo numbers.
The 10-case fixture: 2 perfect funnels, 1 funnel missing Order
Completed, 1 jump straight to Order Completed, 1 out-of-order case,
2 product-only cases, 1 funnel missing the last two steps, 1 case
ending at Added to Cart, and 1 case ending in Payment Failed.
"""

from __future__ import annotations

import pytest

from tests.conftest import (
    authed_org,
    create_website,
    login,
    register_verified,
    set_free_plan_process_mining_premium,
    unique_email,
)
from tests.test_journey import _import_csv

PLAN = {
    "c01": [
        ("Product Viewed", "10:00"),
        ("Added to Cart", "10:02"),
        ("Checkout Started", "10:05"),
        ("Payment Initiated", "10:07"),
        ("Order Completed", "10:10"),
    ],
    "c02": [
        ("Product Viewed", "11:00"),
        ("Added to Cart", "11:01"),
        ("Checkout Started", "11:03"),
        ("Payment Initiated", "11:04"),
    ],
    "c03": [("Product Viewed", "12:00"), ("Order Completed", "12:20")],
    "c04": [
        ("Product Viewed", "13:00"),
        ("Checkout Started", "13:03"),
        ("Added to Cart", "13:04"),
    ],
    "c05": [("Product Viewed", "14:00")],
    "c06": [
        ("Product Viewed", "15:00"),
        ("Added to Cart", "15:02"),
        ("Checkout Started", "15:05"),
        ("Payment Initiated", "15:07"),
        ("Order Completed", "15:08"),
    ],
    "c07": [
        ("Product Viewed", "16:00"),
        ("Added to Cart", "16:01"),
        ("Checkout Started", "16:03"),
    ],
    "c08": [("Product Viewed", "17:00"), ("Added to Cart", "17:04")],
    "c09": [("Product Viewed", "18:00")],
    "c10": [
        ("Product Viewed", "19:00"),
        ("Added to Cart", "19:03"),
        ("Checkout Started", "19:04"),
        ("Payment Failed", "19:05"),
    ],
}


def _rows() -> list[tuple[str, str, str, str]]:
    rows: list[tuple[str, str, str, str]] = []
    for case, steps in PLAN.items():
        for i, (activity, hm) in enumerate(steps):
            rows.append((f"{case}-{i}", case, activity, f"2026-11-02T{hm}:00Z"))
    return rows


def _setup(client, tmp_path, premium_enabled=False):
    # Batch 26.45: the existing mining views are NOT gated by the
    # premium switch, so the exact-count tests run with premium
    # off (Free) unless stated.
    set_free_plan_process_mining_premium(tmp_path, premium_enabled)
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    dataset = _import_csv(client, org["id"], website["id"], _rows())
    return org, website, dataset


def _get(client, org_id, website_id, section, **params):
    return client.get(
        f"/api/v1/organizations/{org_id}/websites/{website_id}/process-mining/{section}",
        params=params,
    )


def test_dfg_exact_edges_and_totals(client, tmp_path):
    org, website, _ = _setup(client, tmp_path)
    response = _get(client, org["id"], website["id"], "dfg")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["totals"] == {
        "total_events": 30,
        "total_cases": 10,
        "total_traces": 10,
        "total_transitions": 20,
    }
    edges = {(e["from_activity"], e["to_activity"]): e["count"] for e in body["dfg"]["edges"]}
    assert edges == {
        ("Product Viewed", "Added to Cart"): 6,
        ("Added to Cart", "Checkout Started"): 5,
        ("Checkout Started", "Payment Initiated"): 3,
        ("Payment Initiated", "Order Completed"): 2,
        ("Product Viewed", "Order Completed"): 1,
        ("Product Viewed", "Checkout Started"): 1,
        ("Checkout Started", "Added to Cart"): 1,
        ("Checkout Started", "Payment Failed"): 1,
    }
    assert body["dfg"]["start_activities"] == [{"activity": "Product Viewed", "traces": 10}]
    end = {e["activity"]: e["traces"] for e in body["dfg"]["end_activities"]}
    assert end == {
        "Order Completed": 3,
        "Added to Cart": 2,
        "Product Viewed": 2,
        "Payment Initiated": 1,
        "Checkout Started": 1,
        "Payment Failed": 1,
    }
    activities = {a["activity"]: a for a in body["dfg"]["activities"]}
    assert activities["Product Viewed"]["events"] == 10
    assert activities["Added to Cart"]["traces"] == 7
    assert activities["Payment Failed"] == {
        "activity": "Payment Failed",
        "events": 1,
        "traces": 1,
        "start_traces": 0,
        "end_traces": 1,
    }
    assert body["method"]["engine"].startswith("PM4Py ")


def test_summary_contains_all_sections_from_one_response(client, tmp_path):
    """Batch 26.47: page loads one summary instead of six section
    endpoints that each recomputed the full mining result."""
    org, website, _ = _setup(client, tmp_path)
    response = _get(client, org["id"], website["id"], "summary")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["totals"]["total_events"] == 30
    for section in ("dfg", "variants", "bottlenecks", "conformance", "case_times", "insights"):
        assert section in body
    dfg = _get(client, org["id"], website["id"], "dfg").json()
    assert body["dfg"] == dfg["dfg"]
    assert body["totals"] == dfg["totals"]


def test_variants_exact_sequences_and_counts(client, tmp_path):
    org, website, _ = _setup(client, tmp_path)
    body = _get(client, org["id"], website["id"], "variants").json()
    variants = {tuple(v["activities"]): v for v in body["variants"]}
    assert len(variants) == 8
    full = (
        "Product Viewed",
        "Added to Cart",
        "Checkout Started",
        "Payment Initiated",
        "Order Completed",
    )
    assert variants[full]["trace_count"] == 2
    assert variants[full]["trace_keys"] == ["c01", "c06"]
    assert variants[full]["percentage"] == pytest.approx(0.2)
    assert variants[("Product Viewed",)]["trace_count"] == 2
    assert variants[("Product Viewed",)]["trace_keys"] == ["c05", "c09"]
    assert variants[("Product Viewed", "Order Completed")]["trace_keys"] == ["c03"]
    assert variants[("Product Viewed", "Added to Cart", "Checkout Started", "Payment Failed")][
        "trace_keys"
    ] == ["c10"]
    assert sum(v["trace_count"] for v in body["variants"]) == 10


def test_bottlenecks_slowest_first_with_exact_medians(client, tmp_path):
    org, website, _ = _setup(client, tmp_path)
    body = _get(client, org["id"], website["id"], "bottlenecks").json()
    ranked = [(t["from_activity"], t["to_activity"]) for t in body["bottlenecks"]["transitions"]]
    assert ranked == [
        ("Product Viewed", "Order Completed"),
        ("Product Viewed", "Checkout Started"),
        ("Added to Cart", "Checkout Started"),
        ("Product Viewed", "Added to Cart"),
        ("Payment Initiated", "Order Completed"),
        ("Checkout Started", "Payment Initiated"),
        ("Checkout Started", "Added to Cart"),
        ("Checkout Started", "Payment Failed"),
    ]
    slowest = body["bottlenecks"]["slowest_transition"]
    assert slowest["from_activity"] == "Product Viewed"
    assert slowest["to_activity"] == "Order Completed"
    assert slowest["median_seconds"] == 1200.0
    pv_ac = next(
        t
        for t in body["bottlenecks"]["transitions"]
        if (t["from_activity"], t["to_activity"]) == ("Product Viewed", "Added to Cart")
    )
    assert pv_ac["count"] == 6
    assert pv_ac["median_seconds"] == 120.0
    assert pv_ac["mean_seconds"] == pytest.approx(130.0)
    assert pv_ac["min_seconds"] == 60.0
    assert pv_ac["max_seconds"] == 240.0
    assert body["bottlenecks"]["total_transitions"] == 20


def test_conformance_overall_and_per_case_fitness(client, tmp_path):
    org, website, _ = _setup(client, tmp_path)
    body = _get(client, org["id"], website["id"], "conformance").json()
    conformance = body["conformance"]
    assert conformance["reference_model"]["steps"] == [
        "Product Viewed",
        "Added to Cart",
        "Checkout Started",
        "Payment Initiated",
        "Order Completed",
    ]
    assert conformance["total_cases"] == 10
    assert conformance["conforming_cases"] == 2
    assert conformance["non_conforming_cases"] == 8
    # Mean of the per-case token-replay fitness values.
    assert conformance["overall_fitness"] == pytest.approx(0.7133333333333334)
    by_case = {c["case_id"]: c for c in conformance["cases"]}
    expected_fitness = {
        "c01": 1.0,
        "c02": 0.8,
        "c03": 2 / 3,
        "c04": 0.5,
        "c05": 0.5,
        "c06": 1.0,
        "c07": 0.75,
        "c08": 2 / 3,
        "c09": 0.5,
        "c10": 0.75,
    }
    for case_id, fitness in expected_fitness.items():
        assert by_case[case_id]["fitness"] == pytest.approx(fitness), case_id
    assert by_case["c01"]["deviations"] == []
    assert by_case["c06"]["deviations"] == []
    assert [c["case_id"] for c in conformance["non_conforming"]] == [
        "c02",
        "c03",
        "c04",
        "c05",
        "c07",
        "c08",
        "c09",
        "c10",
    ]
    c04_types = {(d["type"], d["activity"]) for d in by_case["c04"]["deviations"]}
    assert ("out_of_order", "Checkout Started") in c04_types
    c10_types = {(d["type"], d["activity"]) for d in by_case["c10"]["deviations"]}
    assert ("unexpected_activity", "Payment Failed") in c10_types
    assert ("missing_step", "Payment Initiated") in c10_types


def test_dataset_scoped_endpoints_match_website_scoped(client, tmp_path):
    org, website, dataset = _setup(client, tmp_path)
    for section in ("dfg", "variants", "bottlenecks", "conformance", "case-times"):
        response = client.get(
            f"/api/v1/organizations/{org['id']}/datasets/{dataset['id']}/process-mining/{section}"
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["dataset_id"] == dataset["id"]
        assert body["website_id"] == website["id"]
        assert body["totals"]["total_events"] == 30
    dfg = client.get(
        f"/api/v1/organizations/{org['id']}/datasets/{dataset['id']}/process-mining/dfg"
    ).json()
    assert (
        dfg["dfg"]["edges"] == _get(client, org["id"], website["id"], "dfg").json()["dfg"]["edges"]
    )


def test_empty_website_returns_empty_mining_not_fabricated(client, tmp_path):
    set_free_plan_process_mining_premium(tmp_path, False)
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    dfg = _get(client, org["id"], website["id"], "dfg").json()
    assert dfg["totals"] == {
        "total_events": 0,
        "total_cases": 0,
        "total_traces": 0,
        "total_transitions": 0,
    }
    assert dfg["dfg"] == {
        "activities": [],
        "edges": [],
        "start_activities": [],
        "end_activities": [],
    }
    conformance = _get(client, org["id"], website["id"], "conformance").json()["conformance"]
    assert conformance["overall_fitness"] is None
    assert conformance["total_cases"] == 0
    variants = _get(client, org["id"], website["id"], "variants").json()
    assert variants["variants"] == []
    bottlenecks = _get(client, org["id"], website["id"], "bottlenecks").json()
    assert bottlenecks["bottlenecks"]["transitions"] == []
    assert bottlenecks["bottlenecks"]["slowest_transition"] is None


def test_date_range_filter_and_inverted_range(client, tmp_path):
    org, website, _ = _setup(client, tmp_path)
    # Only the 10:00–11:59 window: c01 (5 events) + c02 (4 events).
    body = _get(
        client,
        org["id"],
        website["id"],
        "dfg",
        start="2026-11-02T10:00:00Z",
        end="2026-11-02T11:59:59Z",
    ).json()
    assert body["totals"]["total_events"] == 9
    assert body["totals"]["total_cases"] == 2
    bad = _get(
        client,
        org["id"],
        website["id"],
        "dfg",
        start="2026-11-03T00:00:00Z",
        end="2026-11-02T00:00:00Z",
    )
    assert bad.status_code == 422


def test_session_timeout_split_changes_traces(client, tmp_path):
    org, website, _ = _setup(client, tmp_path)
    # A 1-minute timeout splits a case whenever the gap *exceeds* 60s;
    # gaps of exactly 60s stay in the same trace (Phase 7 rule), so
    # the 10 cases become 23 traces with 7 transitions between them.
    body = _get(client, org["id"], website["id"], "dfg", session_timeout_minutes=1).json()
    assert body["totals"]["total_events"] == 30
    assert body["totals"]["total_traces"] == 23
    assert body["totals"]["total_transitions"] == 7
    assert body["scope"]["session_timeout_minutes"] == 1


def test_process_mining_requires_auth_viewer_can_read_and_cross_org_is_404(client, tmp_path):
    org, website, _ = _setup(client, tmp_path)
    assert _get(client, org["id"], website["id"], "dfg").status_code == 200
    # Viewer of the same org can read.
    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    add = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": viewer_email, "role": "viewer"},
    )
    assert add.status_code == 201, add.text
    login(client, viewer_email)
    assert _get(client, org["id"], website["id"], "dfg").status_code == 200
    assert _get(client, org["id"], website["id"], "conformance").status_code == 200
    # Another org's mining is 404, never a leak.
    _, other_org, _ = authed_org(client, unique_email("other"))
    response = client.get(
        f"/api/v1/organizations/{other_org['id']}/websites/{website['id']}/process-mining/dfg"
    )
    assert response.status_code == 404
    # Unauthenticated.
    client.cookies.clear()
    assert _get(client, org["id"], website["id"], "dfg").status_code == 401


def test_overview_process_mining_count_is_distinct_cases(client, tmp_path):
    org, website, _ = _setup(client, tmp_path)
    response = client.get(f"/api/v1/organizations/{org['id']}/overview")
    assert response.status_code == 200, response.text
    assert response.json()["modules"]["process_mining"] == {
        "status": "available",
        "phase": 8,
        "label": "Process Mining is available.",
        "count": 10,
    }


def test_conformance_skipped_steps_exact_counts(client, tmp_path):
    org, website, _ = _setup(client, tmp_path)
    conformance = _get(client, org["id"], website["id"], "conformance").json()["conformance"]
    # Missing-step counts over the 10 fixture cases, computed by hand
    # from PLAN: Product Viewed is in every case; Added to Cart is
    # missing in c03/c05/c09; Checkout Started in c03/c05/c08/c09;
    # Payment Initiated in c03/c04/c05/c07/c08/c09/c10; Order
    # Completed in c02/c04/c05/c07/c08/c09/c10 (c03 jumps straight
    # to it, so it counts as present).
    assert conformance["skipped_steps"] == [
        {"activity": "Product Viewed", "cases": 0, "share": 0.0},
        {"activity": "Added to Cart", "cases": 3, "share": 0.3},
        {"activity": "Checkout Started", "cases": 4, "share": 0.4},
        {"activity": "Payment Initiated", "cases": 7, "share": 0.7},
        {"activity": "Order Completed", "cases": 7, "share": 0.7},
    ]
    # No activity repeats in the fixture, so the repeat aggregate is
    # empty — repeats are covered by the dedicated test below.
    assert conformance["repeat_summary"] == []


def test_repeat_summary_aggregates_extra_occurrences(client, tmp_path):
    org, website, _ = _setup(client, tmp_path)
    rows = [
        ("d01-0", "d01", "Product Viewed", "2026-11-03T10:00:00Z"),
        ("d01-1", "d01", "Added to Cart", "2026-11-03T10:01:00Z"),
        ("d01-2", "d01", "Product Viewed", "2026-11-03T10:02:00Z"),
        ("d01-3", "d01", "Added to Cart", "2026-11-03T10:03:00Z"),
        ("d01-4", "d01", "Checkout Started", "2026-11-03T10:04:00Z"),
        ("d01-5", "d01", "Payment Initiated", "2026-11-03T10:05:00Z"),
        ("d01-6", "d01", "Order Completed", "2026-11-03T10:06:00Z"),
        ("d02-0", "d02", "Product Viewed", "2026-11-03T11:00:00Z"),
        ("d02-1", "d02", "Added to Cart", "2026-11-03T11:01:00Z"),
        ("d02-2", "d02", "Added to Cart", "2026-11-03T11:02:00Z"),
        ("d02-3", "d02", "Checkout Started", "2026-11-03T11:03:00Z"),
    ]
    dataset = _import_csv(client, org["id"], website["id"], rows)
    conformance = _get(
        client, org["id"], website["id"], "conformance", dataset_id=dataset["id"]
    ).json()["conformance"]
    # Added to Cart repeats in both cases (2 extra occurrences, 4 in
    # total); Product Viewed repeats once in d01.
    assert conformance["repeat_summary"] == [
        {
            "activity": "Added to Cart",
            "traces_with_repeat": 2,
            "extra_occurrences": 2,
            "total_occurrences": 4,
            "classification": "rework",
        },
        {
            "activity": "Product Viewed",
            "traces_with_repeat": 1,
            "extra_occurrences": 1,
            "total_occurrences": 2,
            "classification": "by_design",
        },
    ]


def test_case_times_exact_histogram_and_averages(client, tmp_path):
    org, website, _ = _setup(client, tmp_path)
    body = _get(client, org["id"], website["id"], "case-times").json()
    assert body["dataset_id"] is None
    case_times = body["case_times"]
    # Durations (seconds): c01 600, c02 240, c03 1200, c04 240, c05 0,
    # c06 480, c07 180, c08 240, c09 0, c10 300. Completed (reaching
    # Order Completed): c01 600, c03 1200, c06 480.
    assert case_times["total_cases"] == 10
    assert case_times["completed_cases"] == 3
    assert case_times["avg_seconds"] == pytest.approx(348.0)
    assert case_times["median_seconds"] == pytest.approx(240.0)
    assert case_times["avg_completed_seconds"] == pytest.approx(760.0)
    assert case_times["median_completed_seconds"] == pytest.approx(600.0)
    assert case_times["min_seconds"] == pytest.approx(0.0)
    assert case_times["max_seconds"] == pytest.approx(1200.0)
    # 8 equal-width bins over [0, 1200]: [0,150) 2, [150,300) 4,
    # [300,450) 1, [450,600) 1, [600,750) 1, [750,900) 0,
    # [900,1050) 0, [1050,1200] 1.
    assert [b["count"] for b in case_times["bins"]] == [2, 4, 1, 1, 1, 0, 0, 1]
    assert sum(b["count"] for b in case_times["bins"]) == 10


def test_case_times_empty_website_returns_nulls(client, tmp_path):
    set_free_plan_process_mining_premium(tmp_path, False)
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    case_times = _get(client, org["id"], website["id"], "case-times").json()["case_times"]
    assert case_times == {
        "total_cases": 0,
        "completed_cases": 0,
        "avg_seconds": None,
        "median_seconds": None,
        "avg_completed_seconds": None,
        "median_completed_seconds": None,
        "min_seconds": None,
        "max_seconds": None,
        "bins": [],
    }


def _perfect_rows() -> list[tuple[str, str, str, str]]:
    """Only the two perfect funnels from PLAN, as a second dataset."""
    rows: list[tuple[str, str, str, str]] = []
    for case in ("c01", "c06"):
        for i, (activity, hm) in enumerate(PLAN[case]):
            rows.append((f"{case}-b{i}", case, activity, f"2026-11-04T{hm}:00Z"))
    return rows


def test_compare_two_datasets_flags(client, tmp_path):
    org, website, dataset_a = _setup(client, tmp_path)
    dataset_b = _import_csv(client, org["id"], website["id"], _perfect_rows())
    response = client.get(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/process-mining/compare",
        params={"dataset_a_id": dataset_a["id"], "dataset_b_id": dataset_b["id"]},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["dataset_a"]["dataset_id"] == dataset_a["id"]
    assert body["dataset_b"]["dataset_id"] == dataset_b["id"]
    assert body["dataset_a"]["dataset_name"] == dataset_a["name"]
    # Each side carries the full mining computation (the frontend
    # reuses it for the two DFG diagrams).
    assert body["dataset_a"]["dfg"]["activities"]
    assert body["dataset_b"]["conformance"]["overall_fitness"] == pytest.approx(1.0)
    metrics = {m["key"]: m for m in body["metrics"]}
    # A: 10 cases, fitness 0.7133, conversion 0.2 (c01, c06 complete),
    # avg case 348s, completed avg 760s, slowest PV→OC 1200s, 8 variants.
    # B: 2 perfect cases, fitness 1.0, conversion 1.0, avg 540s,
    # completed avg 540s, slowest AC→CS 180s, 1 variant.
    conversion = metrics["overall_conversion"]
    assert conversion["a_value"] == pytest.approx(0.2)
    assert conversion["b_value"] == pytest.approx(1.0)
    assert conversion["delta"] == pytest.approx(0.8)
    assert conversion["better"] == "b"
    assert conversion["higher_is_better"] is True
    fitness = metrics["overall_fitness"]
    assert fitness["a_value"] == pytest.approx(0.7133333333333334)
    assert fitness["b_value"] == pytest.approx(1.0)
    assert fitness["better"] == "b"
    avg_case = metrics["avg_case_seconds"]
    assert avg_case["a_value"] == pytest.approx(348.0)
    assert avg_case["b_value"] == pytest.approx(540.0)
    assert avg_case["better"] == "a"  # lower is better
    avg_completed = metrics["avg_completed_seconds"]
    assert avg_completed["a_value"] == pytest.approx(760.0)
    assert avg_completed["b_value"] == pytest.approx(540.0)
    assert avg_completed["better"] == "b"
    slowest = metrics["slowest_median_seconds"]
    assert slowest["a_value"] == pytest.approx(1200.0)
    assert slowest["b_value"] == pytest.approx(180.0)
    assert slowest["better"] == "b"
    assert slowest["a_label"] == "Product Viewed → Order Completed"
    assert slowest["b_label"] == "Added to Cart → Checkout Started"
    variants = metrics["variant_count"]
    assert variants["a_value"] == pytest.approx(8.0)
    assert variants["b_value"] == pytest.approx(1.0)
    assert variants["better"] == "b"  # fewer variants = more standardised


def test_compare_rejects_same_dataset_and_foreign_dataset(client, tmp_path):
    # Foreign dataset first, in its own org (the Free plan allows
    # only one website per org, so a second website cannot live in
    # the test org).
    _, other_org, _ = authed_org(client, unique_email("foreign"))
    other_website = create_website(client, other_org["id"])["website"]
    foreign = _import_csv(client, other_org["id"], other_website["id"], _perfect_rows())
    # Then the org under test — _setup logs in as its owner.
    org, website, dataset_a = _setup(client, tmp_path)
    base = f"/api/v1/organizations/{org['id']}/websites/{website['id']}/process-mining/compare"
    same = client.get(
        base,
        params={"dataset_a_id": dataset_a["id"], "dataset_b_id": dataset_a["id"]},
    )
    assert same.status_code == 422
    cross = client.get(
        base,
        params={"dataset_a_id": dataset_a["id"], "dataset_b_id": foreign["id"]},
    )
    assert cross.status_code == 404


def test_existing_process_mining_not_gated_when_premium_off(client, tmp_path):
    """Batch 26.45: the premium switch gates only the NEW premium
    features. Every existing view — website- and dataset-scoped,
    including compare — works with premium off (Free)."""
    org, website, dataset = _setup(client, tmp_path, premium_enabled=False)
    base = f"/api/v1/organizations/{org['id']}/websites/{website['id']}/process-mining"
    for section in (
        "dfg",
        "variants",
        "bottlenecks",
        "case-times",
        "insights",
        "conformance",
    ):
        assert client.get(f"{base}/{section}").status_code == 200, section
    ds = f"/api/v1/organizations/{org['id']}/datasets/{dataset['id']}/process-mining"
    for section in (
        "dfg",
        "variants",
        "bottlenecks",
        "case-times",
        "insights",
        "conformance",
    ):
        assert client.get(f"{ds}/{section}").status_code == 200, section
    # Compare passes any gate too (same-dataset compare is 422,
    # not 403), and a real two-dataset compare succeeds with premium off.
    assert (
        client.get(
            f"{base}/compare",
            params={"dataset_a_id": dataset["id"], "dataset_b_id": dataset["id"]},
        ).status_code
        == 422
    )
    dataset_b = _import_csv(client, org["id"], website["id"], _perfect_rows())
    compare = client.get(
        f"{base}/compare",
        params={"dataset_a_id": dataset["id"], "dataset_b_id": dataset_b["id"]},
    )
    assert compare.status_code == 200, compare.text
