"""Phase 4 — Data Management API tests.

Covers the full import flow (upload -> mapping/validation -> confirm
-> worker -> dataset ready), quarantine validation counts, rerun
idempotence, tenant isolation, RBAC (Viewer read-only), archiving,
saved field mappings, and the worker function called directly.

The CSV fixture below is synthetic test data (labelled as such):
10 data rows with known good/bad/duplicate rows so the expected
validation counts are exact, not guessed.

Storage in tests: STORAGE_PATH is pointed at a per-test tmp dir via
the cached settings object — no file is ever written into the repo.
The worker's session factory is rebound to the in-memory
TestingSessionLocal so the worker sees the same database as the API.
"""

import time
from datetime import UTC

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.security.permissions import Role
from app.workers import import_worker
from tests.db import TestingSessionLocal
from tests.helpers import (
    add_member_direct,
    make_org,
    make_verified_user,
    make_website,
)

# Synthetic test fixture CSV (NOT real business data): 10 data rows.
# Row 1  e1, c1, Product Viewed, ISO timestamp            -> valid
# Row 2  e2, c1, Added to Cart, ISO timestamp             -> valid
# Row 3  e3, c1, Checkout Started, "%Y-%m-%d %H:%M:%S"    -> valid
# Row 4  (no event_id), c2, Product Viewed                -> valid, id generated
# Row 5  e5, (no case_id), Added to Cart                   -> missing_required
# Row 6  e6, c3, Product Viewed, "not-a-timestamp"         -> invalid_timestamp
# Row 7  e2 again (duplicate event_id)                     -> duplicate_event_id
# Row 8  e8, c1, Order Completed, earlier than row 3       -> valid + out-of-order warning
# Row 9  e9, c4, Product Viewed, epoch seconds 1730371200  -> valid (2024-10-31T10:40Z)
# Row 10 e10, c5, Product Viewed, "%d/%m/%Y %H:%M"         -> valid
# Expected: total 10, valid 7, invalid 3, missing case_id 1,
# duplicates 1, out-of-order 1.
FIXTURE_CSV = """event_id,case_id,activity,timestamp,page_url,resource,attributes
e1,c1,Product Viewed,2026-11-01T10:00:00Z,/products/1,web,"{""device"": ""mobile""}"
e2,c1,Added to Cart,2026-11-01T10:05:00Z,/cart,web,
e3,c1,Checkout Started,2026-11-01 10:10:00,/checkout,web,
,c2,Product Viewed,2026-11-01T11:00:00Z,/products/2,web,
e5,,Added to Cart,2026-11-01T11:05:00Z,/cart,web,
e6,c3,Product Viewed,not-a-timestamp,/products/3,web,
e2,c1,Checkout Started,2026-11-01T10:12:00Z,/checkout,web,
e8,c1,Order Completed,2026-11-01T10:03:00Z,/thanks,web,
e9,c4,Product Viewed,1730371200,/products/4,web,
e10,c5,Product Viewed,01/11/2026 12:00,/products/5,web,
"""

ALL_BAD_CSV = """event_id,case_id,activity,timestamp
e1,,Product Viewed,2026-11-01T10:00:00Z
e2,c1,,2026-11-01T10:00:00Z
"""

FULL_MAPPING = {
    "event_id": "event_id",
    "case_id": "case_id",
    "activity": "activity",
    "timestamp": "timestamp",
    "page_url": "page_url",
    "resource": "resource",
    "attributes": "attributes",
}


@pytest.fixture(autouse=True)
def _test_storage_and_worker_session(tmp_path, monkeypatch):
    """Point storage at a tmp dir and the worker at the test DB."""
    storage_dir = tmp_path / "storage"
    monkeypatch.setattr(get_settings(), "storage_path", str(storage_dir))
    monkeypatch.setattr(import_worker, "SESSION_FACTORY", TestingSessionLocal)
    yield
    monkeypatch.undo()


@pytest.fixture()
def owner_setup(client):
    """A verified owner with an org + website. Returns dict of ids.

    Depends on the conftest ``client`` fixture so the in-memory
    tables exist (the helper below opens its own TestClient)."""
    client, user = make_verified_user("owner4@example.com")
    org = make_org(client, "Acme Phase 4")
    website = make_website(client, org["id"], "https://shop4.example.com")
    return {"client": client, "user": user, "org": org, "website": website}


@pytest.fixture()
def viewer_client(owner_setup):
    """A second user added to the same org as Viewer."""
    client, user = make_verified_user("viewer4@example.com")
    add_member_direct(owner_setup["org"]["id"], user["id"], Role.VIEWER)
    return client


def upload_csv(client: TestClient, website_id: str, content: str,
               filename: str = "events.csv"):
    return client.post(
        f"/api/v1/websites/{website_id}/imports",
        files={"file": (filename, content.encode("utf-8"), "text/csv")},
    )


def upload_and_map(owner_setup, content: str = FIXTURE_CSV,
                   mapping: dict | None = None):
    client = owner_setup["client"]
    website_id = owner_setup["website"]["id"]
    resp = upload_csv(client, website_id, content)
    assert resp.status_code == 201, resp.text
    job = resp.json()
    mapped = client.post(
        f"/api/v1/imports/{job['id']}/mapping",
        json={"mapping": mapping if mapping is not None else FULL_MAPPING},
    )
    assert mapped.status_code == 200, mapped.text
    return job, mapped.json()


def wait_for_job(client: TestClient, job_id: str, timeout: float = 10.0) -> dict:
    """Poll GET /imports/{id} until the job leaves 'running'."""
    deadline = time.time() + timeout
    while True:
        resp = client.get(f"/api/v1/imports/{job_id}")
        assert resp.status_code == 200, resp.text
        job = resp.json()
        if job["status"] in ("completed", "failed"):
            return job
        assert time.time() < deadline, f"job {job_id} stuck in {job['status']}"
        time.sleep(0.05)


# --- Upload --------------------------------------------------------------


def test_upload_happy_path(owner_setup, tmp_path):
    client = owner_setup["client"]
    website_id = owner_setup["website"]["id"]
    resp = upload_csv(client, website_id, FIXTURE_CSV)
    assert resp.status_code == 201, resp.text
    job = resp.json()
    assert job["status"] == "uploaded"
    assert job["filename"] == "events.csv"
    assert job["columns"] == [
        "event_id", "case_id", "activity", "timestamp",
        "page_url", "resource", "attributes",
    ]
    assert job["dataset_id"]
    assert job["stored_path"].startswith(f"datasets/{website_id}/{job['id']}/")
    # The draft dataset exists; the file was stored under the tmp dir.
    stored = (
        tmp_path / "storage" / job["stored_path"]
    )
    assert stored.is_file()
    dataset = client.get(f"/api/v1/datasets/{job['dataset_id']}")
    assert dataset.status_code == 200, dataset.text
    assert dataset.json()["status"] == "draft"


def test_upload_bad_type_rejected(owner_setup):
    resp = upload_csv(owner_setup["client"], owner_setup["website"]["id"],
                      "a,b\n1,2\n", filename="events.txt")
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "validation_error"


def test_upload_non_utf8_and_too_large_rejected(owner_setup):
    client = owner_setup["client"]
    website_id = owner_setup["website"]["id"]
    resp = client.post(
        f"/api/v1/websites/{website_id}/imports",
        files={"file": ("events.csv", b"\xff\xfe bad bytes", "text/csv")},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "validation_error"
    big = b"a,b\n" + b"x" * (10 * 1024 * 1024)
    resp = client.post(
        f"/api/v1/websites/{website_id}/imports",
        files={"file": ("events.csv", big, "text/csv")},
    )
    assert resp.status_code == 400
    assert "10 MB" in resp.json()["error"]["message"]


def test_upload_unauthenticated_401(client):
    resp = client.post(
        "/api/v1/websites/00000000-0000-0000-0000-000000000000/imports",
        files={"file": ("events.csv", b"a,b\n1,2\n", "text/csv")},
    )
    assert resp.status_code == 401


# --- Mapping + validation ---------------------------------------------------


def test_mapping_missing_required_field_returns_400(owner_setup):
    client = owner_setup["client"]
    # Fresh upload, then a mapping without timestamp.
    resp = upload_csv(client, owner_setup["website"]["id"], FIXTURE_CSV)
    job_id = resp.json()["id"]
    bad = client.post(
        f"/api/v1/imports/{job_id}/mapping",
        json={"mapping": {"event_id": "event_id", "case_id": "case_id",
                          "activity": "activity"}},
    )
    assert bad.status_code == 400
    assert "timestamp" in bad.json()["error"]["message"]


def test_mapping_unknown_column_returns_400(owner_setup):
    client = owner_setup["client"]
    resp = upload_csv(client, owner_setup["website"]["id"], FIXTURE_CSV)
    job_id = resp.json()["id"]
    bad = client.post(
        f"/api/v1/imports/{job_id}/mapping",
        json={"mapping": {**FULL_MAPPING, "nope": "case_id"}},
    )
    assert bad.status_code == 400


def test_mapping_validation_report_counts(owner_setup):
    client = owner_setup["client"]
    _job, mapped = upload_and_map(owner_setup)
    report = mapped["quality_report"]
    assert mapped["job"]["status"] == "validated"
    assert report["total_rows"] == 10
    assert report["valid_rows"] == 7
    assert report["invalid_rows"] == 3
    assert report["missing_by_field"] == {"case_id": 1}
    assert report["duplicate_event_ids"] == 1
    assert report["out_of_order_events"] == 1
    # Paginated error rows carry the three codes.
    errors = client.get(f"/api/v1/imports/{mapped['job']['id']}/validation-errors")
    assert errors.status_code == 200, errors.text
    codes = sorted(e["code"] for e in errors.json()["items"])
    assert codes == ["duplicate_event_id", "invalid_timestamp", "missing_required"]
    assert errors.json()["total"] == 3


def test_mapping_zero_valid_rows_fails_job(owner_setup):
    client = owner_setup["client"]
    resp = upload_csv(client, owner_setup["website"]["id"], ALL_BAD_CSV)
    job_id = resp.json()["id"]
    mapped = client.post(
        f"/api/v1/imports/{job_id}/mapping",
        json={"mapping": {"event_id": "event_id", "case_id": "case_id",
                          "activity": "activity", "timestamp": "timestamp"}},
    )
    assert mapped.status_code == 200, mapped.text
    assert mapped.json()["job"]["status"] == "failed"
    assert mapped.json()["quality_report"]["valid_rows"] == 0
    assert mapped.json()["quality_report"]["total_rows"] == 2


def test_confirm_requires_validated_status(owner_setup):
    client = owner_setup["client"]
    resp = upload_csv(client, owner_setup["website"]["id"], FIXTURE_CSV)
    job_id = resp.json()["id"]
    assert client.post(f"/api/v1/imports/{job_id}/confirm").status_code == 400
    assert client.post(f"/api/v1/imports/{job_id}/rerun").status_code == 400


# --- Confirm -> worker -> dataset --------------------------------------------


def test_confirm_worker_dataset_ready(owner_setup):
    client = owner_setup["client"]
    job, _mapped = upload_and_map(owner_setup)
    job_id = job["id"]
    dataset_id = job["dataset_id"]
    confirmed = client.post(f"/api/v1/imports/{job_id}/confirm")
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] in ("running", "completed")
    finished = wait_for_job(client, job_id)
    assert finished["status"] == "completed", finished
    assert finished["progress"] == 100
    assert finished["quality_report"]["valid_rows"] == 7

    dataset = client.get(f"/api/v1/datasets/{dataset_id}").json()
    assert dataset["status"] == "ready"
    assert dataset["row_count"] == 10
    assert dataset["valid_rows"] == 7
    assert dataset["invalid_rows"] == 3
    assert len(dataset["events_sample"]) == 7

    events = client.get(f"/api/v1/datasets/{dataset_id}/events?limit=100").json()
    assert events["total"] == 7
    by_event_id = {e["event_id"]: e for e in events["items"]}
    assert by_event_id["e1"]["activity"] == "Product Viewed"
    assert by_event_id["e1"]["attributes"] == {"device": "mobile"}
    # Deterministic generated id for the row with no event_id.
    assert f"row-{dataset_id}-4" in by_event_id
    # Epoch seconds normalised to UTC; dd/mm/yyyy format parsed.
    # (SQLite returns naive datetimes in tests, PostgreSQL aware
    # ones — compare parsed values, not the raw string.)
    from datetime import datetime as _dt

    assert _dt.fromisoformat(by_event_id["e9"]["timestamp"]).replace(
        tzinfo=UTC
    ) == _dt(2024, 10, 31, 10, 40, tzinfo=UTC)
    assert _dt.fromisoformat(by_event_id["e10"]["timestamp"]).replace(
        tzinfo=UTC
    ) == _dt(2026, 11, 1, 12, 0, tzinfo=UTC)
    # Case filter: c1 has rows 1, 2, 3 and 8.
    filtered = client.get(
        f"/api/v1/datasets/{dataset_id}/events?case_id=c1&limit=100"
    ).json()
    assert filtered["total"] == 4


def test_worker_called_directly(owner_setup):
    """The worker function itself (not only the HTTP confirm path)."""
    client = owner_setup["client"]
    job, _mapped = upload_and_map(owner_setup)
    db = TestingSessionLocal()
    try:
        result = import_worker.process_import_job(job["id"], db=db)
    finally:
        db.close()
    assert result["status"] == "completed"
    assert result["valid_rows"] == 7
    dataset = client.get(f"/api/v1/datasets/{job['dataset_id']}").json()
    assert dataset["status"] == "ready"


def test_rerun_is_idempotent(owner_setup):
    client = owner_setup["client"]
    job, _mapped = upload_and_map(owner_setup)
    job_id, dataset_id = job["id"], job["dataset_id"]
    client.post(f"/api/v1/imports/{job_id}/confirm")
    assert wait_for_job(client, job_id)["status"] == "completed"
    first = client.get(f"/api/v1/datasets/{dataset_id}/events?limit=100").json()
    assert first["total"] == 7
    rerun = client.post(f"/api/v1/imports/{job_id}/rerun")
    assert rerun.status_code == 200, rerun.text
    assert wait_for_job(client, job_id)["status"] == "completed"
    second = client.get(f"/api/v1/datasets/{dataset_id}/events?limit=100").json()
    assert second["total"] == 7
    assert {e["event_id"] for e in first["items"]} == {
        e["event_id"] for e in second["items"]
    }


# --- Datasets: archive / restore / listing -----------------------------------


def test_archive_excluded_from_default_list(owner_setup):
    client = owner_setup["client"]
    website_id = owner_setup["website"]["id"]
    job, _mapped = upload_and_map(owner_setup)
    dataset_id = job["dataset_id"]
    archived = client.post(f"/api/v1/datasets/{dataset_id}/archive")
    assert archived.status_code == 200, archived.text
    assert archived.json()["status"] == "archived"
    listed = client.get(f"/api/v1/websites/{website_id}/datasets").json()
    assert listed["total"] == 0
    listed_all = client.get(
        f"/api/v1/websites/{website_id}/datasets?include_archived=true"
    ).json()
    assert listed_all["total"] == 1
    restored = client.post(f"/api/v1/datasets/{dataset_id}/restore")
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "ready"
    assert client.get(f"/api/v1/websites/{website_id}/datasets").json()["total"] == 1


# --- Saved field mappings ------------------------------------------------------


def test_field_mappings_save_and_reuse(owner_setup):
    client = owner_setup["client"]
    website_id = owner_setup["website"]["id"]
    saved = client.post(
        f"/api/v1/websites/{website_id}/field-mappings",
        json={"name": "shop-events", "mapping": FULL_MAPPING},
    )
    assert saved.status_code == 201, saved.text
    saved_id = saved.json()["id"]
    # Duplicate name -> 409.
    assert client.post(
        f"/api/v1/websites/{website_id}/field-mappings",
        json={"name": "shop-events", "mapping": FULL_MAPPING},
    ).status_code == 409
    listed = client.get(f"/api/v1/websites/{website_id}/field-mappings").json()
    assert listed["total"] == 1
    # Reuse the saved mapping on a fresh upload (no inline mapping).
    resp = upload_csv(client, website_id, FIXTURE_CSV)
    job_id = resp.json()["id"]
    mapped = client.post(
        f"/api/v1/imports/{job_id}/mapping",
        json={"saved_mapping_id": saved_id, "save_as_name": "copy-of-shop"},
    )
    assert mapped.status_code == 200, mapped.text
    assert mapped.json()["quality_report"]["valid_rows"] == 7
    assert client.get(f"/api/v1/websites/{website_id}/field-mappings").json()["total"] == 2


def test_save_mapping_missing_required_returns_400(owner_setup):
    client = owner_setup["client"]
    resp = client.post(
        f"/api/v1/websites/{owner_setup['website']['id']}/field-mappings",
        json={"name": "bad", "mapping": {"case_id": "case_id"}},
    )
    assert resp.status_code == 400


# --- Tenant isolation + RBAC -----------------------------------------------------


def test_tenant_isolation_non_member_404(owner_setup):
    outsider, _ = make_verified_user("outsider4@example.com")
    job, _mapped = upload_and_map(owner_setup)
    assert outsider.get(f"/api/v1/imports/{job['id']}").status_code == 404
    assert outsider.get(f"/api/v1/datasets/{job['dataset_id']}").status_code == 404
    assert outsider.get(
        f"/api/v1/datasets/{job['dataset_id']}/events"
    ).status_code == 404
    assert outsider.get(
        f"/api/v1/websites/{owner_setup['website']['id']}/imports"
    ).status_code == 404
    assert outsider.post(
        f"/api/v1/websites/{owner_setup['website']['id']}/imports",
        files={"file": ("events.csv", b"a,b\n1,2\n", "text/csv")},
    ).status_code == 404


def test_viewer_read_only(owner_setup, viewer_client):
    website_id = owner_setup["website"]["id"]
    # Viewer cannot upload.
    resp = viewer_client.post(
        f"/api/v1/websites/{website_id}/imports",
        files={"file": ("events.csv", FIXTURE_CSV.encode(), "text/csv")},
    )
    assert resp.status_code == 403
    job, _mapped = upload_and_map(owner_setup)
    # Viewer cannot confirm or archive; but CAN read.
    assert viewer_client.post(f"/api/v1/imports/{job['id']}/confirm").status_code == 403
    assert viewer_client.post(
        f"/api/v1/datasets/{job['dataset_id']}/archive"
    ).status_code == 403
    assert viewer_client.get(f"/api/v1/imports/{job['id']}").status_code == 200
    assert viewer_client.get(
        f"/api/v1/websites/{website_id}/datasets"
    ).status_code == 200
    assert viewer_client.get(
        f"/api/v1/imports/{job['id']}/validation-errors"
    ).status_code == 200


def test_overview_no_longer_lists_datasets(owner_setup):
    client = owner_setup["client"]
    website_id = owner_setup["website"]["id"]
    org_id = owner_setup["org"]["id"]
    assert "datasets" not in client.get(
        f"/api/v1/websites/{website_id}/overview"
    ).json()["not_available"]
    assert "datasets" not in client.get(
        f"/api/v1/organizations/{org_id}/overview"
    ).json()["not_available"]
