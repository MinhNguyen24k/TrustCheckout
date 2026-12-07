"""Data Management API tests (Phase 4, Workflow 5): CSV upload,
column mapping, preview validation, confirm, datasets, events,
tenant isolation and RBAC."""

from __future__ import annotations

from pathlib import Path

from tests.conftest import (
    authed_org,
    create_org,
    create_website,
    login,
    login_as,
    register_verified,
    unique_email,
)

FIXTURE = Path(__file__).parent / "fixtures" / "sample_events.csv"

MAPPING = {
    "event_id": "event_id",
    "session_id": "case_id",
    "event_type": "activity",
    "timestamp": "timestamp",
    "page_url": "page_url",
}


def _upload(client, org_id, website_id, content=None, filename="sample_events.csv", name=None):
    data = {"website_id": website_id}
    if name is not None:
        data["name"] = name
    files = {
        "file": (filename, content if content is not None else FIXTURE.read_bytes(), "text/csv")
    }
    return client.post(f"/api/v1/organizations/{org_id}/imports", data=data, files=files)


def _import_flow(client, org_id, website_id):
    """Upload + preview + confirm the fixture. Returns (job, dataset)."""
    upload = _upload(client, org_id, website_id)
    assert upload.status_code == 201, upload.text
    import_id = upload.json()["import_job"]["id"]
    preview = client.post(
        f"/api/v1/organizations/{org_id}/imports/{import_id}/preview",
        json={"mapping": MAPPING},
    )
    assert preview.status_code == 200, preview.text
    confirm = client.post(f"/api/v1/organizations/{org_id}/imports/{import_id}/confirm", json={})
    assert confirm.status_code == 201, confirm.text
    body = confirm.json()
    return body["import_job"], body["dataset"]


def _add_member(client, org_id, email, role):
    response = client.post(
        f"/api/v1/organizations/{org_id}/members",
        json={"email": email, "role": role},
    )
    assert response.status_code == 201, response.text


def test_upload_detects_columns_and_suggests_mapping(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    response = _upload(client, org["id"], website["id"], name="November events")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["columns"] == [
        "event_id",
        "session_id",
        "event_type",
        "timestamp",
        "page_url",
        "extra_note",
    ]
    assert body["suggested_mapping"] == MAPPING
    job = body["import_job"]
    assert job["status"] == "queued"
    assert job["name"] == "November events"
    assert job["source_filename"] == "sample_events.csv"
    assert job["quality_report"] == {
        "total_rows": 0,
        "valid_rows": 0,
        "invalid_rows": 0,
        "duplicate_rows": 0,
        "error_breakdown": {},
        "failure_reason": None,
    }


def test_upload_rejects_non_csv_and_oversized_file(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    response = _upload(client, org["id"], website["id"], content=b"a,b\n1,2\n", filename="data.txt")
    assert response.status_code == 422, response.text
    response = _upload(
        client,
        org["id"],
        website["id"],
        content=b"x" * (10 * 1024 * 1024 + 1),
        filename="big.csv",
    )
    assert response.status_code == 413, response.text


def test_upload_rejects_unknown_website_and_empty_file(client):
    _, org, _ = authed_org(client)
    response = _upload(client, org["id"], "00000000-0000-0000-0000-000000000000", name="No site")
    assert response.status_code == 404, response.text
    website = create_website(client, org["id"])["website"]
    response = _upload(client, org["id"], website["id"], content=b"")
    assert response.status_code == 422, response.text


def test_preview_reports_exact_quality_counts(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    import_id = _upload(client, org["id"], website["id"]).json()["import_job"]["id"]
    response = client.post(
        f"/api/v1/organizations/{org['id']}/imports/{import_id}/preview",
        json={"mapping": MAPPING},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["import_job"]["status"] == "previewed"
    # Fixture: 10 rows — 6 valid, 4 invalid (1 duplicate, 1 missing
    # activity, 1 bad timestamp, 1 out of order).
    assert body["quality_report"] == {
        "total_rows": 10,
        "valid_rows": 6,
        "invalid_rows": 4,
        "duplicate_rows": 1,
        "error_breakdown": {
            "duplicate_event_id": 1,
            "missing_required": 1,
            "invalid_timestamp": 1,
            "out_of_order": 1,
        },
        "failure_reason": None,
    }
    assert {e["row_number"] for e in body["errors"]} == {7, 8, 9, 11}
    assert {e["code"] for e in body["errors"]} == {
        "duplicate_event_id",
        "missing_required",
        "invalid_timestamp",
        "out_of_order",
    }
    # The stored errors are retrievable, paginated.
    errors = client.get(f"/api/v1/organizations/{org['id']}/imports/{import_id}/errors").json()
    assert errors["total"] == 4
    assert errors["items"][0]["code"] == "duplicate_event_id"


def test_preview_rejects_bad_mapping(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    import_id = _upload(client, org["id"], website["id"]).json()["import_job"]["id"]
    base = f"/api/v1/organizations/{org['id']}/imports/{import_id}/preview"
    assert client.post(base, json={"mapping": {"event_id": "event_id"}}).status_code == 422
    assert client.post(base, json={"mapping": {**MAPPING, "nope": "case_id"}}).status_code == 422
    assert (
        client.post(base, json={"mapping": {**MAPPING, "session_id": "event_id"}}).status_code
        == 422
    )


def test_confirm_creates_dataset_with_valid_rows_only(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    job, dataset = _import_flow(client, org["id"], website["id"])
    assert job["status"] == "partially_completed"  # 4 of 10 rows were invalid
    assert job["dataset_id"] == dataset["id"]
    assert dataset["import_job_id"] == job["id"]  # resolved via ImportJob.dataset_id
    assert dataset["total_events"] == 6
    assert dataset["source_filename"] == "sample_events.csv"
    assert dataset["website_id"] == website["id"]

    events_url = f"/api/v1/organizations/{org['id']}/datasets/{dataset['id']}/events"
    events = client.get(events_url).json()
    assert events["total"] == 6
    assert [e["event_id"] for e in events["items"]] == [
        "e-001",
        "e-002",
        "e-003",
        "e-004",
        "e-005",
        "e-009",
    ]
    first = events["items"][0]
    assert first["case_id"] == "sess-1"
    assert first["activity"] == "Product Viewed"
    assert first["timestamp"] == "2026-11-01T10:00:00+00:00"
    assert first["attributes"] == {"extra_note": "first view"}

    viewed = client.get(events_url, params={"activity": "Product Viewed"}).json()
    assert viewed["total"] == 3
    window = client.get(
        events_url,
        params={"start": "2026-11-01T11:00:00Z", "end": "2026-11-01T11:30:00Z"},
    ).json()
    assert [e["event_id"] for e in window["items"]] == ["e-004", "e-005"]

    # The case_id filter (used by the process-mining case drill-down)
    # returns only that case's events, in time order.
    sess1 = client.get(events_url, params={"case_id": "sess-1"}).json()
    assert sess1["total"] == 3
    assert [e["event_id"] for e in sess1["items"]] == ["e-001", "e-002", "e-003"]
    sess2 = client.get(events_url, params={"case_id": "sess-2"}).json()
    assert sess2["total"] == 2
    assert [e["event_id"] for e in sess2["items"]] == ["e-004", "e-005"]
    missing = client.get(events_url, params={"case_id": "no-such-case"}).json()
    assert missing["total"] == 0
    assert missing["items"] == []


def test_confirm_requires_preview_and_is_single_use(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    import_id = _upload(client, org["id"], website["id"]).json()["import_job"]["id"]
    base = f"/api/v1/organizations/{org['id']}/imports/{import_id}"
    assert client.post(f"{base}/confirm", json={}).status_code == 409
    assert client.post(f"{base}/preview", json={"mapping": MAPPING}).status_code == 200
    assert client.post(f"{base}/preview", json={"mapping": MAPPING}).status_code == 409
    assert client.post(f"{base}/confirm", json={}).status_code == 201
    assert client.post(f"{base}/confirm", json={}).status_code == 409


def test_reimport_of_the_same_file_is_all_duplicates(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    _import_flow(client, org["id"], website["id"])

    import_id = _upload(client, org["id"], website["id"]).json()["import_job"]["id"]
    preview = client.post(
        f"/api/v1/organizations/{org['id']}/imports/{import_id}/preview",
        json={"mapping": MAPPING},
    ).json()
    assert preview["quality_report"]["total_rows"] == 10
    # Only e-010 is valid on re-import: it failed the first import on
    # ordering alone, so it was never committed, and with the earlier
    # sess-3 rows gone it is in order now. Every other row is a
    # duplicate, missing a field, or has a bad timestamp.
    assert preview["quality_report"]["valid_rows"] == 1
    assert preview["quality_report"]["invalid_rows"] == 9
    assert preview["quality_report"]["duplicate_rows"] == 7
    assert preview["quality_report"]["error_breakdown"] == {
        "duplicate_event_id": 7,
        "missing_required": 1,
        "invalid_timestamp": 1,
    }
    confirm = client.post(f"/api/v1/organizations/{org['id']}/imports/{import_id}/confirm", json={})
    assert confirm.status_code == 201, confirm.text
    assert confirm.json()["dataset"]["total_events"] == 1
    assert confirm.json()["import_job"]["status"] == "partially_completed"
    datasets = client.get(f"/api/v1/organizations/{org['id']}/datasets").json()
    assert datasets["total"] == 2


def test_confirm_with_no_valid_rows_fails_and_creates_no_dataset(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    content = (
        b"event_id,session_id,event_type,timestamp\n"
        b"e-1,s-1,,2026-11-01T10:00:00Z\n"
        b"e-2,s-1,,2026-11-01T10:01:00Z\n"
    )
    import_id = _upload(client, org["id"], website["id"], content=content).json()["import_job"][
        "id"
    ]
    preview = client.post(
        f"/api/v1/organizations/{org['id']}/imports/{import_id}/preview",
        json={
            "mapping": {
                "event_id": "event_id",
                "session_id": "case_id",
                "event_type": "activity",
                "timestamp": "timestamp",
            }
        },
    ).json()
    assert preview["quality_report"]["valid_rows"] == 0
    assert preview["quality_report"]["invalid_rows"] == 2
    confirm = client.post(f"/api/v1/organizations/{org['id']}/imports/{import_id}/confirm", json={})
    assert confirm.status_code == 422, confirm.text
    job = client.get(f"/api/v1/organizations/{org['id']}/imports/{import_id}").json()
    assert job["status"] == "failed"
    assert job["dataset_id"] is None
    datasets = client.get(f"/api/v1/organizations/{org['id']}/datasets").json()
    assert datasets["total"] == 0


def test_cross_org_isolation_returns_404(client):
    _, org, owner_email = authed_org(client)
    website = create_website(client, org["id"])["website"]
    _, dataset = _import_flow(client, org["id"], website["id"])
    import_id = client.get(f"/api/v1/organizations/{org['id']}/imports").json()["items"][0]["id"]

    login_as(client, unique_email("other"))
    other_org = create_org(client)
    base = f"/api/v1/organizations/{other_org['id']}"
    assert client.get(f"{base}/datasets/{dataset['id']}").status_code == 404
    assert client.get(f"{base}/datasets/{dataset['id']}/events").status_code == 404
    assert client.get(f"{base}/imports/{import_id}").status_code == 404
    assert client.get(f"{base}/datasets").json()["total"] == 0
    # The other org's owner cannot upload into the first org either.
    assert _upload(client, org["id"], website["id"]).status_code == 404
    login(client, owner_email)
    assert client.get(f"/api/v1/organizations/{org['id']}/datasets").json()["total"] == 1


def test_viewer_can_read_but_not_write(client):
    _, org, owner_email = authed_org(client)
    org_id = org["id"]
    website = create_website(client, org_id)["website"]
    _, dataset = _import_flow(client, org_id, website["id"])
    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    login(client, owner_email)
    _add_member(client, org_id, viewer_email, "viewer")
    login(client, viewer_email)

    assert client.get(f"/api/v1/organizations/{org_id}/datasets").status_code == 200
    assert (
        client.get(f"/api/v1/organizations/{org_id}/datasets/{dataset['id']}/events").status_code
        == 200
    )
    assert client.get(f"/api/v1/organizations/{org_id}/imports").status_code == 200
    assert _upload(client, org_id, website["id"]).status_code == 403
    assert (
        client.delete(f"/api/v1/organizations/{org_id}/datasets/{dataset['id']}").status_code == 403
    )


def test_dataset_delete_keeps_import_job_and_overview_count(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    job, dataset = _import_flow(client, org["id"], website["id"])
    org_id = org["id"]
    overview = client.get(f"/api/v1/organizations/{org_id}/overview").json()
    assert overview["modules"]["datasets"] == {
        "status": "available",
        "phase": 4,
        "label": "Data Management (CSV import) is available.",
        "count": 1,
    }

    response = client.delete(f"/api/v1/organizations/{org_id}/datasets/{dataset['id']}")
    assert response.status_code == 200, response.text
    assert client.get(f"/api/v1/organizations/{org_id}/datasets/{dataset['id']}").status_code == 404
    assert (
        client.get(f"/api/v1/organizations/{org_id}/datasets/{dataset['id']}/events").status_code
        == 404
    )
    kept = client.get(f"/api/v1/organizations/{org_id}/imports/{job['id']}").json()
    assert kept["status"] == "partially_completed"
    assert kept["dataset_id"] is None
    assert kept["quality_report"]["total_rows"] == 10
    overview = client.get(f"/api/v1/organizations/{org_id}/overview").json()
    assert overview["modules"]["datasets"]["count"] == 0


def test_import_list_filters_and_overview_empty_org(client):
    _, org, _ = authed_org(client)
    overview = client.get(f"/api/v1/organizations/{org['id']}/overview").json()
    assert overview["modules"]["datasets"]["status"] == "available"
    assert overview["modules"]["datasets"]["count"] == 0
    website = create_website(client, org["id"])["website"]
    _import_flow(client, org["id"], website["id"])
    _upload(client, org["id"], website["id"])
    base = f"/api/v1/organizations/{org['id']}/imports"
    assert client.get(base).json()["total"] == 2
    done = client.get(base, params={"status": "partially_completed"}).json()
    assert done["total"] == 1
    queued = client.get(base, params={"status": "queued"}).json()
    assert queued["total"] == 1
