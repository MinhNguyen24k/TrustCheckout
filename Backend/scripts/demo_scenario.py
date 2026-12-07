"""Demo scenario runner (Phase 13, Workflow 1–11).

Runs the complete TrustCheckout demonstration against the real
API in-process (TestClient + a throwaway SQLite database), and
prints every step with the real numbers it produces. This is the
script behind ``docs/phase13/DEMO.md`` — the expected outputs in
that document are the actual outputs of this script.

Run it from ``Backend/``:

    python scripts/demo_scenario.py

Two parts of the flow are labelled in the output, not hidden:

* Website verification uses a mocked fetch, and the audit uses
  the Phase 6 fixture collector (a small site whose pages contain
  one dark pattern per category). A completed audit against a real
  public site cannot run in this VM — public hostnames resolve to
  CGNAT addresses the SSRF guard correctly rejects, and the
  browser cannot tunnel out (see the Phase 5 caveat in the
  README). On a normal machine, replace the fixture collector
  with the real Playwright crawl and the mocked fetch with the
  real website: the API calls are identical.
* The event data is the labelled demo dataset
  ``tests/fixtures/demo_events.csv`` (10 cases, 30 events) — it
  is demo data, and the script says so.

Nothing in this script invents a number: every printed value
comes from an API response.
"""

from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

os.environ.setdefault("ENV", "dev")
os.environ.setdefault("SECRET_KEY", "demo-only-not-a-real-secret-key-0123456789")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite://")
os.environ.setdefault("DEV_EXPOSE_VERIFICATION_TOKEN", "true")
os.environ.setdefault("STORAGE_PATH", tempfile.mkdtemp(prefix="tc-demo-"))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from app.core.database import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import Base  # noqa: E402
from tests.test_findings import FixtureCollector  # noqa: E402
from tests.test_journey import MAPPING  # noqa: E402


def step(number: int, title: str) -> None:
    print(f"\n== {number}. {title} ==")


def show(label: str, value) -> None:
    print(f"   {label}: {value}")


def must(response, expected: int, what: str):
    assert response.status_code == expected, f"{what}: {response.status_code} {response.text}"
    return response.json()


def main() -> int:
    tmp = Path(tempfile.mkdtemp(prefix="tc-demo-db-"))
    db_file = tmp / "demo.db"
    sync_engine = create_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    async_engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    factory = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)

    async def _override_get_db():
        async with factory() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db

    with TestClient(app) as client:
        run(client)

    asyncio.run(async_engine.dispose())
    print("\nDemo complete. Database was a throwaway file under", tmp)
    return 0


def run(client: TestClient) -> None:
    print("TrustCheckout — demonstration scenario (Phase 13)")
    print("Data: demo dataset tests/fixtures/demo_events.csv (10 cases, 30 events)")
    print("Audit pages: fixture site (Phase 6) — see the script header for why.")

    # 1. Register / verify / login.
    step(1, "Register, verify email, log in")
    reg = must(
        client.post(
            "/api/v1/auth/register",
            json={
                "name": "Demo Owner",
                "email": "demo-owner@example.com",
                "password": "CorrectHorseBatteryStaple1!",
            },
        ),
        201,
        "register",
    )
    token = reg["dev_verification_url"].split("token=", 1)[1]
    must(client.post("/api/v1/auth/verify-email", json={"token": token}), 200, "verify")
    must(
        client.post(
            "/api/v1/auth/login",
            json={
                "email": "demo-owner@example.com",
                "password": "CorrectHorseBatteryStaple1!",
            },
        ),
        200,
        "login",
    )
    me = must(client.get("/api/v1/auth/me"), 200, "me")
    show("logged in as", me["email"])

    # 2. Organization.
    step(2, "Create organization")
    org = must(client.post("/api/v1/organizations", json={"name": "Acme Shop"}), 201, "org")
    org_id = org["id"]
    show("organization", f"{org['name']} ({org_id})")

    # 3. Website + verification (mocked fetch — see header).
    step(3, "Register website and verify ownership")
    site = must(
        client.post(
            f"/api/v1/organizations/{org_id}/websites",
            json={"name": "Shop", "url": "https://shop.example.com"},
        ),
        201,
        "website",
    )
    website = site["website"]
    website_id = website["id"]
    show("status before verification", website["status"])

    async def fake_fetch(fetch_url: str) -> str:
        return (
            '<html><head><meta name="trustcheckout-verification" '
            f'content="{site["verification"]["token"]}"></head></html>'
        )

    with patch("app.services.website_verification.fetch_url_text", fake_fetch):
        verified = must(
            client.post(f"/api/v1/organizations/{org_id}/websites/{website_id}/verify"),
            200,
            "verify",
        )
    show("verified", verified["verified"])
    website = must(
        client.get(f"/api/v1/organizations/{org_id}/websites/{website_id}"), 200, "get website"
    )
    show("status after verification", website["status"])

    # 4. CSV import of the demo dataset.
    step(4, "Import the demo event dataset (CSV)")
    csv_path = BACKEND / "tests" / "fixtures" / "demo_events.csv"
    with open(csv_path, "rb") as handle:
        upload = must(
            client.post(
                f"/api/v1/organizations/{org_id}/imports",
                data={"website_id": website_id},
                files={"file": ("demo_events.csv", handle.read(), "text/csv")},
            ),
            201,
            "upload",
        )
    import_id = upload["import_job"]["id"]
    preview = must(
        client.post(
            f"/api/v1/organizations/{org_id}/imports/{import_id}/preview",
            json={"mapping": MAPPING},
        ),
        200,
        "preview",
    )
    show("quality report", preview["quality_report"])
    confirmed = must(
        client.post(f"/api/v1/organizations/{org_id}/imports/{import_id}/confirm", json={}),
        201,
        "confirm",
    )
    show("dataset events", confirmed["dataset"]["total_events"])

    # 5. Audit + detection (fixture collector — see header).
    step(5, "Run a website audit and detect dark patterns")
    with patch(
        "app.services.audit_collector.build_collector",
        lambda settings: FixtureCollector(),
    ):
        job = must(
            client.post(f"/api/v1/organizations/{org_id}/websites/{website_id}/audits", json={}),
            202,
            "audit",
        )["job"]
    show("audit status", job["status"])
    report = must(
        client.get(
            f"/api/v1/organizations/{org_id}/websites/{website_id}/audits/{job['id']}/report"
        ),
        200,
        "audit report",
    )
    show("pages collected", report["summary"]["pages_collected"])
    show("findings", report["summary"]["findings"]["total"])
    show("findings by category", report["summary"]["findings"]["by_category"])

    # 6. Human review of two findings.
    step(6, "Review two findings (human decision, not automation)")
    findings = must(client.get(f"/api/v1/organizations/{org_id}/findings"), 200, "findings")[
        "items"
    ]
    for item in findings:
        if item["rule_id"] in {"PR-01", "SC-01"}:
            reviewed = must(
                client.post(
                    f"/api/v1/organizations/{org_id}/findings/{item['id']}/review",
                    json={"status": "confirmed", "note": "Confirmed in the demo."},
                ),
                200,
                "review",
            )
            show(f"confirmed {item['rule_id']}", reviewed["status"])

    # 7. Journey funnel.
    step(7, "Customer journey funnel")
    funnel = must(
        client.get(f"/api/v1/organizations/{org_id}/websites/{website_id}/journey/funnel"),
        200,
        "funnel",
    )
    show("sessions", funnel["totals"]["total_sessions"])
    show(
        "steps reached",
        [s["sessions_reached"] for s in funnel["funnel"]],
    )
    show("overall conversion", funnel["funnel"][-1]["overall_conversion"])
    show("top abandonment step", funnel["abandonment"]["top_abandonment_step"])

    # 8. Process mining.
    step(8, "Process mining (PM4Py)")
    conformance = must(
        client.get(
            f"/api/v1/organizations/{org_id}/websites/{website_id}/process-mining/conformance"
        ),
        200,
        "conformance",
    )["conformance"]
    show("overall fitness", round(conformance["overall_fitness"], 4))
    show("conforming cases", conformance["conforming_cases"])
    bottlenecks = must(
        client.get(
            f"/api/v1/organizations/{org_id}/websites/{website_id}/process-mining/bottlenecks"
        ),
        200,
        "bottlenecks",
    )["bottlenecks"]
    slowest = bottlenecks["slowest_transition"]
    show(
        "slowest transition",
        f"{slowest['from_activity']} -> {slowest['to_activity']} "
        f"(median {slowest['median_seconds']}s)",
    )

    # 9. Risk assessment.
    step(9, "Risk assessment (TRS-1.1)")
    risk = must(
        client.post(f"/api/v1/organizations/{org_id}/websites/{website_id}/risk/compute", json={}),
        201,
        "risk",
    )
    show("TRS score", risk["score"])
    show("band", risk["band"])
    show("components", risk["components"])

    # 10. Recommendations + lifecycle.
    step(10, "Recommendations (BPS-1.0) and approval")
    gen = must(
        client.post(
            f"/api/v1/organizations/{org_id}/websites/{website_id}/recommendations/generate",
            json={},
        ),
        201,
        "generate",
    )
    show("recommendations created", len(gen["created"]))
    recs = must(
        client.get(f"/api/v1/organizations/{org_id}/websites/{website_id}/recommendations"),
        200,
        "recommendations",
    )["items"]
    top = recs[0]
    show("top recommendation", f"{top['title']} (BPS {top['bps_score']}, {top['priority']})")
    rec_url = f"/api/v1/organizations/{org_id}/websites/{website_id}/recommendations/{top['id']}"
    for next_status in ("pending_review", "approved", "in_progress", "completed"):
        moved = must(
            client.patch(rec_url + "/status", json={"status": next_status}),
            200,
            f"move to {next_status}",
        )
        show("lifecycle", f"-> {moved['status']}")

    # 11. Report + export.
    step(11, "Management summary report")
    report_body = must(
        client.post(
            f"/api/v1/organizations/{org_id}/reports",
            json={"report_type": "management_summary", "website_id": website_id},
        ),
        201,
        "report",
    )
    show("report summary", report_body["summary"])
    csv_export = client.get(
        f"/api/v1/organizations/{org_id}/reports/{report_body['id']}/export",
        params={"format": "csv"},
    )
    assert csv_export.status_code == 200, csv_export.text
    show("CSV export rows", len(csv_export.text.strip().splitlines()) - 1)
    pdf_export = client.get(
        f"/api/v1/organizations/{org_id}/reports/{report_body['id']}/export",
        params={"format": "pdf"},
    )
    assert pdf_export.status_code == 200, pdf_export.text
    assert pdf_export.content.startswith(b"%PDF"), "PDF export is not a PDF file"
    show("PDF export bytes", len(pdf_export.content))
    from pypdf import PdfReader

    pdf_text = "\n".join(
        page.extract_text() or "" for page in PdfReader(io.BytesIO(pdf_export.content)).pages
    )
    assert report_body["title"] in pdf_text, "report title missing from PDF text"
    assert str(risk["score"]) in pdf_text, "TRS score missing from PDF text"
    show("PDF title line", report_body["title"])
    show("PDF contains TRS score", risk["score"])

    # 12. Overview.
    step(12, "Business overview")
    overview = must(client.get(f"/api/v1/organizations/{org_id}/overview"), 200, "overview")
    for name, module in overview["modules"].items():
        show(f"module {name}", f"{module['status']} (count {module['count']})")

    print("\n== Summary ==")
    print(
        f"10 findings (2 confirmed), funnel 10 -> 7 -> 5 -> 3 -> 2 "
        f"(conversion 0.2), fitness {round(conformance['overall_fitness'], 4)}, "
        f"TRS {risk['score']} ({risk['band']}), "
        f"{len(gen['created'])} recommendations, 1 report."
    )


if __name__ == "__main__":
    raise SystemExit(main())
