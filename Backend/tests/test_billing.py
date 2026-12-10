"""Billing tests — SePay only (since 2026-12-03).

Every test uses fake SePay settings and a locally signed webhook:
no real SePay account, no network call to SePay, no real money.
The webhook is signed with the same HMAC-SHA256 code the server
verifies, so a bad signature / wrong amount is a real rejection,
not a stub.
"""

from __future__ import annotations

from datetime import UTC, datetime

from app.services import billing_service
from tests.conftest import (
    authed_org,
    buy_plan,
    create_website,
    enable_sepay,
    login,
    login_as,
    simulate_sepay_webhook,
    unique_email,
)

ORDERS = "/api/v1/organizations/{org_id}/billing/orders"
SUBSCRIPTION = "/api/v1/organizations/{org_id}/billing/subscription"
ENTITLEMENTS = "/api/v1/organizations/{org_id}/billing/entitlements"


def _plans(client):
    response = client.get("/api/v1/billing/plans")
    assert response.status_code == 200, response.text
    return {plan["code"]: plan for plan in response.json()}


def _subscription(client, org_id):
    response = client.get(SUBSCRIPTION.format(org_id=org_id))
    assert response.status_code == 200, response.text
    return response.json()


def _order(client, org_id, plan_code, **kwargs):
    response = client.post(ORDERS.format(org_id=org_id), json={"plan_code": plan_code, **kwargs})
    return response


# ---------------------------------------------------------------------------
# Billing helpers (pure functions)
# ---------------------------------------------------------------------------


def test_add_months_clamps_month_end():
    jan31 = datetime(2026, 1, 31, 12, 0, tzinfo=UTC)
    assert billing_service.add_months(jan31, 1) == datetime(2026, 2, 28, 12, 0, tzinfo=UTC)
    assert billing_service.add_months(jan31, 12) == datetime(2027, 1, 31, 12, 0, tzinfo=UTC)


def test_generate_txn_ref_unique_and_prefixed():
    refs = {billing_service.generate_txn_ref() for _ in range(50)}
    assert len(refs) == 50
    assert all(ref.startswith("TC") and len(ref) == 14 for ref in refs)


# ---------------------------------------------------------------------------
# Plans
# ---------------------------------------------------------------------------


def test_list_plans_returns_four_sample_plans(client):
    _, org, _ = authed_org(client)
    plans = _plans(client)
    assert set(plans) == {"free", "starter", "growth", "enterprise"}
    assert plans["free"]["price_monthly_vnd"] == 0
    assert plans["starter"]["price_monthly_vnd"] == 299_000
    # Batch 26.28: plans expose no website/audit limits (one
    # website per organization for every plan, audits unlimited).
    for plan in plans.values():
        assert "max_websites" not in plan
        assert "max_audits_per_month" not in plan
    assert plans["starter"]["max_organizations"] == 3
    # Batch #23, task 3: browser-scan quota per plan (one scan =
    # one page; None = unlimited).
    assert plans["free"]["max_browser_scans_per_month"] == 5
    assert plans["starter"]["max_browser_scans_per_month"] == 20
    assert plans["growth"]["max_browser_scans_per_month"] == 100
    assert plans["enterprise"]["max_browser_scans_per_month"] is None
    assert plans["growth"]["price_monthly_vnd"] == 799_000
    assert plans["growth"]["max_organizations"] == 10
    assert plans["enterprise"]["price_monthly_vnd"] == 2_990_000
    assert all(plan["is_sample"] for plan in plans.values())


def test_plan_features_do_not_imply_unenforced_gating():
    """Batch #21: ``features`` are display-only, so no bullet may
    imply a gate the code does not enforce. Every plan lists the
    same analysis features; Enterprise only adds its two honest
    extras. Descriptions must not state numbers that can drift."""
    plans = billing_service.PLANS
    analysis = billing_service.ANALYSIS_FEATURES
    for code in ("free", "starter", "growth"):
        assert plans[code]["features"] == analysis, code
    assert plans["enterprise"]["features"] == [
        *analysis,
        "Custom limits on request",
        # Batch 26.68: no "(sample)" label — the support line is
        # the Vietnamese "Hỗ trợ ưu tiên" (English cards map it
        # back to "Priority support", see planDisplay.ts).
        "Hỗ trợ ưu tiên",
    ]
    banned = ("basic", "advanced", "everything in", "premium", "pro ")
    for code, spec in plans.items():
        for feature in spec["features"]:
            lowered = feature.lower()
            assert not any(word in lowered for word in banned), (code, feature)
        # No digit anywhere in a description: limits are stored
        # separately and admin-editable, so a number here would go
        # stale (the Free description used to say "one website").
        assert not any(ch.isdigit() for ch in spec["description"]), code


def test_enterprise_copy_has_no_sample_label(client):
    """Batch 26.68: the Enterprise description and support line
    carry no "(sample ...)" label — the description is the plain
    sentence and the support feature is "Hỗ trợ ưu tiên"."""
    response = client.get("/api/v1/billing/public/plans")
    assert response.status_code == 200, response.text
    enterprise = next(p for p in response.json() if p["code"] == "enterprise")
    assert enterprise["description"] == "For larger businesses with custom needs."
    assert "(sample" not in enterprise["description"].lower()
    assert "Hỗ trợ ưu tiên" in enterprise["features"]
    assert not any("(sample" in f.lower() for f in enterprise["features"])


def test_list_plans_requires_auth(client):
    assert client.get("/api/v1/billing/plans").status_code == 401


def test_public_plans_returns_four_plans_without_auth(client):
    response = client.get("/api/v1/billing/public/plans")
    assert response.status_code == 200, response.text
    plans = {plan["code"]: plan for plan in response.json()}
    assert set(plans) == {"free", "starter", "growth", "enterprise"}
    assert plans["free"]["price_monthly_vnd"] == 0
    assert plans["starter"]["price_monthly_vnd"] == 299_000
    assert plans["growth"]["price_monthly_vnd"] == 799_000
    assert plans["enterprise"]["price_monthly_vnd"] == 2_990_000


def test_public_plans_exposes_only_public_fields(client):
    response = client.get("/api/v1/billing/public/plans")
    assert response.status_code == 200, response.text
    allowed = {
        "code",
        "name",
        "price_monthly_vnd",
        "price_yearly_vnd",
        "currency",
        # Batch #23, task 3: the browser-scan quota is a public limit.
        "max_browser_scans_per_month",
        # Batch #22: the per-user org cap is a public limit.
        "max_organizations",
        "description",
        "features",
        "is_sample",
        # Batch 26.29: best-value badge flag is public.
        "is_featured",
        # Batch 26.68: hidden flag is public — the public list
        # never contains a hidden plan, so it is always False
        # there; the same shape also carries a customer's own
        # (possibly hidden) current plan in subscription views.
        "is_hidden",
        # Batch 26.45: Process Mining premium switch is public.
        "process_mining_premium_enabled",
    }
    for plan in response.json():
        assert set(plan) == allowed


def test_entitlements_default_to_free_plan(client):
    _, org, _ = authed_org(client)
    response = client.get(ENTITLEMENTS.format(org_id=org["id"]))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["plan"]["code"] == "free"
    assert body["subscription"] is None
    assert body["websites_used"] == 0
    assert body["websites_limit"] == 1
    # Batch 26.28: no audit quota in entitlements anymore.
    assert "audits_limit" not in body
    assert "audits_used_this_month" not in body
    # Batch #23, task 3: Free gets 5 browser scans a month.
    assert body["browser_scans_used_this_month"] == 0
    assert body["browser_scans_limit"] == 5
    assert _subscription(client, org["id"]) is None


# ---------------------------------------------------------------------------
# Order creation
# ---------------------------------------------------------------------------


def test_create_order_without_sepay_settings_is_503(client):
    _, org, _ = authed_org(client)
    response = _order(client, org["id"], "growth")
    assert response.status_code == 503, response.text
    assert "sepay_not_configured" in response.json()["error"]["message"]


def test_create_order_unknown_provider_is_422(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _order(client, org["id"], "growth", provider="vnpay")
    assert response.status_code == 422, response.text
    response = _order(client, org["id"], "growth", provider="payos")
    assert response.status_code == 422, response.text


def test_create_order_free_plan_is_422(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _order(client, org["id"], "free")
    assert response.status_code == 422, response.text


def test_create_order_unknown_plan_is_404(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _order(client, org["id"], "platinum")
    assert response.status_code == 404, response.text


def test_create_order_returns_transfer_instructions(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _order(client, org["id"], "growth")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["plan_code"] == "growth"
    assert body["amount_vnd"] == 799_000
    assert body["currency"] == "VND"
    assert body["provider"] == "sepay"
    assert body["status"] == "pending"
    assert body["txn_ref"].startswith("TC")
    assert body["subscription_id"] is None
    assert body["subscription_status"] is None
    # SePay has no hosted payment page: no redirect URL, the
    # response carries the bank transfer instructions instead.
    assert body["payment_url"] == ""
    code = body["sepay_payment_code"]
    assert code is not None and len(code) == 10 and code.startswith("TC")
    assert code[2:].isdigit()
    assert body["sepay_bank_name"] == "BIDV"
    assert body["sepay_bank_code"] == "970418"
    assert body["sepay_account_number"] == "1234567890"
    assert body["sepay_account_holder"] == "NGUYEN VAN A"
    assert body["sepay_transfer_content"] == code
    assert "img.vietqr.io" in body["sepay_qr_url"]
    assert code in body["sepay_qr_url"]


def test_create_order_viewer_is_forbidden(client, monkeypatch):
    _, org, owner_email = authed_org(client)
    enable_sepay(monkeypatch)
    viewer_email = unique_email("viewer")
    login_as(client, viewer_email)
    # Make the viewer a member of the org (owner adds them).
    login(client, owner_email)
    add = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": viewer_email, "role": "viewer"},
    )
    assert add.status_code == 201, add.text
    login(client, viewer_email)
    assert _order(client, org["id"], "growth").status_code == 403


# ---------------------------------------------------------------------------
# SePay webhook verification
# ---------------------------------------------------------------------------


def test_webhook_valid_signature_activates_growth(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    order = _order(client, org["id"], "growth").json()
    body = simulate_sepay_webhook(client, order)
    assert body == {"success": True}

    fetched = client.get(f"/api/v1/organizations/{org['id']}/billing/orders/{order['id']}").json()
    assert fetched["status"] == "paid"
    assert fetched["sepay_payment_code"] == order["sepay_payment_code"]
    assert fetched["sepay_transaction_id"] == 123456789
    assert fetched["subscription_status"] == "active"

    subscription = _subscription(client, org["id"])
    assert subscription["plan"]["code"] == "growth"
    assert subscription["status"] == "active"
    assert subscription["cancel_at_period_end"] is False

    entitlements = client.get(ENTITLEMENTS.format(org_id=org["id"])).json()
    assert entitlements["plan"]["code"] == "growth"
    # Batch 26.28: even Growth gets 1 website per organization.
    assert entitlements["websites_limit"] == 1
    assert "audits_limit" not in entitlements


def test_webhook_bad_signature_is_97_and_nothing_activates(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    order = _order(client, org["id"], "growth").json()
    body = simulate_sepay_webhook(client, order, signature="sha256=" + "0" * 64)
    assert body == {"success": False, "code": "97", "message": "Invalid signature"}
    fetched = client.get(f"/api/v1/organizations/{org['id']}/billing/orders/{order['id']}").json()
    assert fetched["status"] == "pending"
    assert _subscription(client, org["id"]) is None


def test_webhook_wrong_amount_is_04(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    order = _order(client, org["id"], "growth").json()
    body = simulate_sepay_webhook(client, order, transferAmount=100)
    assert body == {"success": False, "code": "04", "message": "Invalid amount"}
    fetched = client.get(f"/api/v1/organizations/{org['id']}/billing/orders/{order['id']}").json()
    assert fetched["status"] == "pending"


def test_webhook_unknown_order_is_01(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    body = simulate_sepay_webhook(
        client,
        {
            "amount_vnd": 799_000,
            "sepay_payment_code": "TC99999999",
            "sepay_transfer_content": "TC99999999",
        },
    )
    assert body == {"success": False, "code": "01", "message": "Order not found"}


def test_webhook_duplicate_is_idempotent_and_no_double_extension(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    order = buy_plan(client, org["id"], "growth")
    first = _subscription(client, org["id"])
    # The same webhook again: answered as success, changes nothing.
    body = simulate_sepay_webhook(client, order)
    assert body == {"success": True}
    second = _subscription(client, org["id"])
    assert second["id"] == first["id"]
    assert second["end_at"] == first["end_at"]


# ---------------------------------------------------------------------------
# Renewal vs plan change
# ---------------------------------------------------------------------------


def test_renewal_same_plan_extends_same_subscription(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth")
    first = _subscription(client, org["id"])
    buy_plan(client, org["id"], "growth")
    second = _subscription(client, org["id"])
    assert second["id"] == first["id"]
    assert second["status"] == "active"
    assert second["end_at"] > first["end_at"]
    # One active subscription; the history keeps both paid orders.
    history = client.get(f"/api/v1/organizations/{org['id']}/billing/orders").json()
    assert history["total"] == 2
    assert {item["status"] for item in history["items"]} == {"paid"}
    assert {item["subscription_status"] for item in history["items"]} == {"active"}


def test_plan_change_requires_confirmation_then_supersedes(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth")
    growth = _subscription(client, org["id"])

    response = _order(client, org["id"], "starter")
    assert response.status_code == 409, response.text
    assert "confirm_plan_change" in response.json()["error"]["message"]

    buy_plan(client, org["id"], "starter", confirm_plan_change=True)
    starter = _subscription(client, org["id"])
    assert starter["id"] != growth["id"]
    assert starter["plan"]["code"] == "starter"
    assert starter["status"] == "active"

    history = client.get(f"/api/v1/organizations/{org['id']}/billing/orders").json()
    assert history["total"] == 2
    # Exactly one subscription is active, and it is the Starter one;
    # the Growth order now points at a superseded subscription.
    statuses = {item["subscription_status"] for item in history["items"]}
    assert statuses == {"superseded", "active"}


# ---------------------------------------------------------------------------
# Yearly billing period (2026-12-04): 10 monthly payments, 2 months free
# ---------------------------------------------------------------------------


def _parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value)


def test_list_plans_returns_yearly_prices(client):
    _, org, _ = authed_org(client)
    plans = _plans(client)
    assert plans["free"]["price_yearly_vnd"] == 0
    assert plans["starter"]["price_yearly_vnd"] == 2_990_000
    assert plans["growth"]["price_yearly_vnd"] == 7_990_000
    assert plans["enterprise"]["price_yearly_vnd"] == 29_900_000


def test_create_order_yearly_growth_amount(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _order(client, org["id"], "growth", billing_period="yearly")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["billing_period"] == "yearly"
    assert body["amount_vnd"] == 7_990_000
    assert body["status"] == "pending"


def test_create_order_invalid_billing_period_is_422(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    assert _order(client, org["id"], "growth", billing_period="quarterly").status_code == 422
    assert _order(client, org["id"], "growth", billing_period="YEARLY").status_code == 422


def test_create_order_free_yearly_is_422(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _order(client, org["id"], "free", billing_period="yearly")
    assert response.status_code == 422, response.text


def test_webhook_yearly_activates_twelve_months(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    order = _order(client, org["id"], "growth", billing_period="yearly").json()
    body = simulate_sepay_webhook(client, order)
    assert body == {"success": True}

    subscription = _subscription(client, org["id"])
    assert subscription["plan"]["code"] == "growth"
    assert subscription["status"] == "active"
    assert subscription["billing_period"] == "yearly"
    start = _parse_dt(subscription["start_at"])
    end = _parse_dt(subscription["end_at"])
    assert end == billing_service.add_months(start, 12)
    # Monthly quotas are unchanged on a yearly plan.
    entitlements = client.get(ENTITLEMENTS.format(org_id=org["id"])).json()
    # Batch 26.28: even Growth gets 1 website per organization.
    assert entitlements["websites_limit"] == 1
    assert "audits_limit" not in entitlements


def test_yearly_renewal_extends_twelve_months(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth", billing_period="yearly")
    first = _subscription(client, org["id"])
    buy_plan(client, org["id"], "growth", billing_period="yearly")
    second = _subscription(client, org["id"])
    assert second["id"] == first["id"]
    assert second["billing_period"] == "yearly"
    assert _parse_dt(second["end_at"]) == billing_service.add_months(_parse_dt(first["end_at"]), 12)


def test_monthly_to_yearly_change_requires_confirmation(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth")  # monthly
    monthly = _subscription(client, org["id"])
    assert monthly["billing_period"] == "monthly"

    response = _order(client, org["id"], "growth", billing_period="yearly")
    assert response.status_code == 409, response.text
    assert "confirm_plan_change" in response.json()["error"]["message"]

    buy_plan(client, org["id"], "growth", billing_period="yearly", confirm_plan_change=True)
    yearly = _subscription(client, org["id"])
    assert yearly["id"] != monthly["id"]
    assert yearly["billing_period"] == "yearly"
    assert yearly["status"] == "active"
    assert _parse_dt(yearly["end_at"]) == billing_service.add_months(
        _parse_dt(yearly["start_at"]), 12
    )


def test_yearly_to_monthly_change_supersedes(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth", billing_period="yearly")
    yearly = _subscription(client, org["id"])
    buy_plan(client, org["id"], "growth", confirm_plan_change=True)  # back to monthly
    monthly = _subscription(client, org["id"])
    assert monthly["id"] != yearly["id"]
    assert monthly["billing_period"] == "monthly"
    assert monthly["status"] == "active"
    assert _parse_dt(monthly["end_at"]) == billing_service.add_months(
        _parse_dt(monthly["start_at"]), 1
    )


def test_cancel_subscription_at_period_end(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "starter")
    response = client.post(SUBSCRIPTION.format(org_id=org["id"]) + "/cancel")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "active"  # still usable until end_at
    assert body["cancel_at_period_end"] is True
    entitlements = client.get(ENTITLEMENTS.format(org_id=org["id"])).json()
    assert entitlements["plan"]["code"] == "starter"


def test_cancel_without_paid_subscription_is_404(client):
    _, org, _ = authed_org(client)
    response = client.post(SUBSCRIPTION.format(org_id=org["id"]) + "/cancel")
    assert response.status_code == 404, response.text


# ---------------------------------------------------------------------------
# Entitlement enforcement
# ---------------------------------------------------------------------------


def test_free_website_limit_is_enforced(client):
    _, org, _ = authed_org(client)
    assert create_website(client, org["id"], "https://a.example.com")["website"]
    response = client.post(
        f"/api/v1/organizations/{org['id']}/websites",
        json={"name": "B", "url": "https://b.example.com"},
    )
    assert response.status_code == 403, response.text
    assert "at most 1 website" in response.json()["error"]["message"]


def test_growth_plan_still_allows_only_one_website(client, monkeypatch):
    """Batch 26.28: one website per organization regardless of
    plan — buying Growth does not raise the website cap."""
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth")
    assert create_website(client, org["id"], "https://shop.example.com")["website"]
    response = client.post(
        f"/api/v1/organizations/{org['id']}/websites",
        json={"name": "Second", "url": "https://second.example.com"},
    )
    assert response.status_code == 403, response.text
    assert "at most 1 website" in response.json()["error"]["message"]
    assert "regardless of plan" in response.json()["error"]["message"]


def test_audits_have_no_monthly_limit(client, monkeypatch):
    from tests.test_audits import FakeCollector, _verified_website

    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector", lambda settings: FakeCollector()
    )
    # Batch 26.28: the old Free 1-audit/month quota is gone — a
    # second (and third) audit in the same month still runs.
    url = f"/api/v1/organizations/{org['id']}/websites/{website['id']}/audits"
    assert client.post(url, json={}).status_code == 202
    assert client.post(url, json={}).status_code == 202
    assert client.post(url, json={}).status_code == 202


def test_archived_website_frees_its_quota_slot(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"], "https://a.example.com")["website"]
    assert (
        client.post(
            f"/api/v1/organizations/{org['id']}/websites/{website['id']}/archive"
        ).status_code
        == 200
    )
    assert create_website(client, org["id"], "https://b.example.com")["website"]


# ---------------------------------------------------------------------------
# Isolation
# ---------------------------------------------------------------------------


def test_billing_cross_org_is_404(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    order = buy_plan(client, org["id"], "growth")
    _, org2, _ = authed_org(client, unique_email("owner2"))
    assert (
        client.get(f"/api/v1/organizations/{org2['id']}/billing/orders/{order['id']}").status_code
        == 404
    )
    assert client.get(SUBSCRIPTION.format(org_id=org2["id"])).json() is None
    assert client.get(f"/api/v1/organizations/{org2['id']}/billing/orders").json()["total"] == 0


def test_activity_log_records_payment_and_subscription(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth")
    entries = client.get(
        f"/api/v1/organizations/{org['id']}/activity-log?action=payment.completed"
    ).json()
    assert entries["total"] == 1
    entries = client.get(
        f"/api/v1/organizations/{org['id']}/activity-log?action=subscription.changed"
    ).json()
    assert entries["total"] == 1
