"""SePay tests — the only billing provider (bank transfer).

Every test uses fake SePay settings and a locally signed webhook:
no real SePay account, no network call to SePay, no real money.
The webhook is signed with the same HMAC-SHA256 code the server
verifies, over the RAW body bytes, so a bad signature / wrong
amount / stale timestamp is a real rejection, not a stub.
"""

from __future__ import annotations

import json
import re
import time

from app.services import sepay
from tests.conftest import (
    TEST_SEPAY_ACCOUNT_NUMBER,
    TEST_SEPAY_BANK_CODE,
    TEST_SEPAY_BANK_NAME,
    TEST_SEPAY_WEBHOOK_SECRET,
    authed_org,
    buy_plan,
    enable_sepay,
    sign_sepay_webhook,
    simulate_sepay_webhook,
)

ORDERS = "/api/v1/organizations/{org_id}/billing/orders"
SUBSCRIPTION = "/api/v1/organizations/{org_id}/billing/subscription"
ENTITLEMENTS = "/api/v1/organizations/{org_id}/billing/entitlements"


def _subscription(client, org_id):
    response = client.get(SUBSCRIPTION.format(org_id=org_id))
    assert response.status_code == 200, response.text
    return response.json()


def _create_sepay_order(client, org_id, plan_code, **kwargs):
    return client.post(
        ORDERS.format(org_id=org_id),
        json={"plan_code": plan_code, "provider": "sepay", **kwargs},
    )


def _fetch_order(client, org_id, order_id):
    response = client.get(f"/api/v1/organizations/{org_id}/billing/orders/{order_id}")
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------
# SePay signing + payment codes (pure functions)
# ---------------------------------------------------------------------------


def test_sign_webhook_known_vector():
    """A fixed timestamp + raw body + secret must hash to this exact
    digest (HMAC-SHA256 over ``"{timestamp}.{raw_body}"``). The
    digest was computed with an independent ``hmac`` call, not with
    the code under test.
    """
    import hashlib
    import hmac

    raw_body = b'{"id":123,"code":"TC12345678","transferAmount":799000}'
    timestamp = 1764758400
    expected = (
        "sha256="
        + hmac.new(
            TEST_SEPAY_WEBHOOK_SECRET.encode("utf-8"),
            f"{timestamp}.".encode() + raw_body,
            hashlib.sha256,
        ).hexdigest()
    )
    assert sepay.sign_webhook(timestamp, raw_body, TEST_SEPAY_WEBHOOK_SECRET) == expected


def test_verify_signature_round_trip_and_tamper():
    raw_body = b'{"id":123,"code":"TC12345678","transferAmount":799000}'
    timestamp = int(time.time())
    signature = sepay.sign_webhook(timestamp, raw_body, TEST_SEPAY_WEBHOOK_SECRET)
    assert (
        sepay.verify_webhook_signature(
            raw_body, signature, str(timestamp), TEST_SEPAY_WEBHOOK_SECRET, now_unix=timestamp
        )
        is True
    )
    # Uppercase hex must also verify (comparison is case-insensitive).
    assert (
        sepay.verify_webhook_signature(
            raw_body,
            signature.upper(),
            str(timestamp),
            TEST_SEPAY_WEBHOOK_SECRET,
            now_unix=timestamp,
        )
        is True
    )
    tampered = b'{"id":123,"code":"TC12345678","transferAmount":799001}'
    assert (
        sepay.verify_webhook_signature(
            tampered, signature, str(timestamp), TEST_SEPAY_WEBHOOK_SECRET, now_unix=timestamp
        )
        is False
    )
    assert (
        sepay.verify_webhook_signature(
            raw_body, signature, str(timestamp), "another-test-secret", now_unix=timestamp
        )
        is False
    )
    assert (
        sepay.verify_webhook_signature(
            raw_body, None, str(timestamp), TEST_SEPAY_WEBHOOK_SECRET, now_unix=timestamp
        )
        is False
    )
    assert (
        sepay.verify_webhook_signature(
            raw_body, signature, None, TEST_SEPAY_WEBHOOK_SECRET, now_unix=timestamp
        )
        is False
    )
    assert (
        sepay.verify_webhook_signature(
            raw_body,
            "not-a-signature",
            str(timestamp),
            TEST_SEPAY_WEBHOOK_SECRET,
            now_unix=timestamp,
        )
        is False
    )


def test_verify_signature_rejects_stale_timestamp():
    raw_body = b'{"id":123,"code":"TC12345678","transferAmount":799000}'
    now = int(time.time())
    stale = now - 3600
    signature = sepay.sign_webhook(stale, raw_body, TEST_SEPAY_WEBHOOK_SECRET)
    assert (
        sepay.verify_webhook_signature(
            raw_body, signature, str(stale), TEST_SEPAY_WEBHOOK_SECRET, now_unix=now
        )
        is False
    )
    # Just inside the 5-minute window still verifies.
    fresh = now - 60
    signature = sepay.sign_webhook(fresh, raw_body, TEST_SEPAY_WEBHOOK_SECRET)
    assert (
        sepay.verify_webhook_signature(
            raw_body, signature, str(fresh), TEST_SEPAY_WEBHOOK_SECRET, now_unix=now
        )
        is True
    )


def test_generate_payment_code_format_and_uniqueness():
    codes = {sepay.generate_payment_code() for _ in range(200)}
    assert len(codes) == 200
    assert all(re.fullmatch(r"TC\d{8}", code) for code in codes)
    assert all(len(code) == sepay.SEPAY_PAYMENT_CODE_LENGTH == 10 for code in codes)


def test_extract_payment_code_from_content():
    assert sepay.extract_payment_code("TC12345678 thanh toan goi Growth") == "TC12345678"
    assert sepay.extract_payment_code("chuyen khoan TC87654321") == "TC87654321"
    assert sepay.extract_payment_code("no code here") is None
    assert sepay.extract_payment_code("") is None
    assert sepay.extract_payment_code(None) is None


def test_build_vietqr_url_from_real_order_data():
    url = sepay.build_vietqr_url(
        bank_code=TEST_SEPAY_BANK_CODE,
        account_number=TEST_SEPAY_ACCOUNT_NUMBER,
        amount_vnd=799000,
        transfer_content="TC12345678",
        account_holder="NGUYEN VAN A",
    )
    assert url.startswith("https://img.vietqr.io/image/970418-1234567890-compact2.png?")
    assert "amount=799000" in url
    assert "addInfo=TC12345678" in url
    assert "accountName=NGUYEN+VAN+A" in url


# ---------------------------------------------------------------------------
# Create order (provider dispatch + transfer instructions)
# ---------------------------------------------------------------------------


def test_create_order_unknown_provider_422(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = client.post(
        ORDERS.format(org_id=org["id"]),
        json={"plan_code": "growth", "provider": "momo"},
    )
    assert response.status_code == 422, response.text


def test_create_order_sepay_not_configured_503(client):
    _, org, _ = authed_org(client)
    response = client.post(
        ORDERS.format(org_id=org["id"]),
        json={"plan_code": "growth", "provider": "sepay"},
    )
    assert response.status_code == 503, response.text
    assert "sepay_not_configured" in response.json()["error"]["message"]


def test_create_order_sepay_returns_transfer_instructions(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _create_sepay_order(client, org["id"], "growth")
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["provider"] == "sepay"
    assert body["status"] == "pending"
    # No hosted payment page: no redirect URL at all.
    assert body["payment_url"] == ""
    # Payment code: "TC" + 8 digits, exactly 10 chars (SePay max).
    assert re.fullmatch(r"TC\d{8}", body["sepay_payment_code"])
    assert body["sepay_transfer_content"] == body["sepay_payment_code"]
    assert body["sepay_bank_name"] == TEST_SEPAY_BANK_NAME
    assert body["sepay_bank_code"] == TEST_SEPAY_BANK_CODE
    assert body["sepay_account_number"] == TEST_SEPAY_ACCOUNT_NUMBER
    assert body["sepay_account_holder"] == "NGUYEN VAN A"
    assert body["sepay_qr_url"].startswith("https://img.vietqr.io/image/")
    assert f"amount={body['amount_vnd']}" in body["sepay_qr_url"]
    assert f"addInfo={body['sepay_payment_code']}" in body["sepay_qr_url"]
    # Nothing is active yet: activation needs the webhook.
    assert _subscription(client, org["id"]) is None


def test_create_order_sepay_payment_codes_are_unique(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    codes = set()
    for _ in range(5):
        response = _create_sepay_order(client, org["id"], "starter")
        assert response.status_code == 201, response.text
        codes.add(response.json()["sepay_payment_code"])
    assert len(codes) == 5


def test_providers_endpoint_lists_sepay_only(client, monkeypatch):
    """SePay is the only provider (VNPay/PayOS were removed 2026-12-03)."""
    _, org, _ = authed_org(client)
    response = client.get("/api/v1/billing/providers")
    assert response.status_code == 200, response.text
    providers = {p["code"]: p for p in response.json()}
    assert set(providers) == {"sepay"}
    assert providers["sepay"] == {"code": "sepay", "name": "SePay", "configured": False}
    enable_sepay(monkeypatch)
    providers = {p["code"]: p for p in client.get("/api/v1/billing/providers").json()}
    assert providers["sepay"]["configured"] is True


# ---------------------------------------------------------------------------
# Webhook: full flow, idempotency, negative cases
# ---------------------------------------------------------------------------


def test_webhook_full_flow_activates_subscription(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    order = buy_plan(client, org["id"], "growth")
    fetched = _fetch_order(client, org["id"], order["id"])
    assert fetched["status"] == "paid"
    assert fetched["provider"] == "sepay"
    assert fetched["subscription_status"] == "active"
    assert fetched["sepay_transaction_id"] == 123456789
    subscription = _subscription(client, org["id"])
    assert subscription is not None
    assert subscription["plan"]["code"] == "growth"
    assert subscription["status"] == "active"
    entitlements = client.get(ENTITLEMENTS.format(org_id=org["id"])).json()
    assert entitlements["plan"]["code"] == "growth"
    # Batch 26.28: 1 website per organization even on Growth.
    assert entitlements["websites_limit"] == 1


def test_webhook_duplicate_is_noop(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    order = buy_plan(client, org["id"], "growth")
    first_end = _subscription(client, org["id"])["end_at"]
    body = simulate_sepay_webhook(client, order)
    assert body == {"success": True}
    assert _subscription(client, org["id"])["end_at"] == first_end
    orders = client.get(f"/api/v1/organizations/{org['id']}/billing/orders").json()
    assert orders["total"] == 1


def test_webhook_bad_signature(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _create_sepay_order(client, org["id"], "growth")
    order = response.json()
    body = simulate_sepay_webhook(client, order, signature="sha256=" + "0" * 64)
    assert body == {"success": False, "code": "97", "message": "Invalid signature"}
    assert _fetch_order(client, org["id"], order["id"])["status"] == "pending"
    assert _subscription(client, org["id"]) is None


def test_webhook_wrong_key_signature(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _create_sepay_order(client, org["id"], "growth")
    order = response.json()
    payload = {
        "id": 123456789,
        "gateway": "BIDV",
        "transactionDate": "2026-12-03 10:00:00",
        "accountNumber": TEST_SEPAY_ACCOUNT_NUMBER,
        "subAccount": "",
        "code": order["sepay_payment_code"],
        "content": order["sepay_transfer_content"],
        "transferType": "in",
        "transferAmount": order["amount_vnd"],
        "accumulated": order["amount_vnd"],
        "referenceCode": "SB123456789",
        "description": "",
    }
    raw_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    timestamp = int(time.time())
    response = client.post(
        "/api/v1/billing/sepay/webhook",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-SePay-Signature": sign_sepay_webhook(raw_body, timestamp, secret="wrong-secret"),
            "X-SePay-Timestamp": str(timestamp),
        },
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"success": False, "code": "97", "message": "Invalid signature"}
    assert _fetch_order(client, org["id"], order["id"])["status"] == "pending"


def test_webhook_stale_timestamp(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _create_sepay_order(client, org["id"], "growth")
    order = response.json()
    body = simulate_sepay_webhook(client, order, timestamp=int(time.time()) - 3600)
    assert body == {"success": False, "code": "97", "message": "Invalid signature"}
    assert _fetch_order(client, org["id"], order["id"])["status"] == "pending"


def test_webhook_missing_signature_headers(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _create_sepay_order(client, org["id"], "growth")
    order = response.json()
    payload = {
        "id": 123456789,
        "gateway": "BIDV",
        "transactionDate": "2026-12-03 10:00:00",
        "accountNumber": TEST_SEPAY_ACCOUNT_NUMBER,
        "subAccount": "",
        "code": order["sepay_payment_code"],
        "content": order["sepay_transfer_content"],
        "transferType": "in",
        "transferAmount": order["amount_vnd"],
        "accumulated": order["amount_vnd"],
        "referenceCode": "SB123456789",
        "description": "",
    }
    response = client.post("/api/v1/billing/sepay/webhook", json=payload)
    assert response.status_code == 200, response.text
    assert response.json() == {"success": False, "code": "97", "message": "Invalid signature"}


def test_webhook_amount_mismatch(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _create_sepay_order(client, org["id"], "growth")
    order = response.json()
    body = simulate_sepay_webhook(client, order, transferAmount=order["amount_vnd"] + 1000)
    assert body == {"success": False, "code": "04", "message": "Invalid amount"}
    # A mismatched amount leaves the order pending: the customer can
    # retry the transfer with the right amount.
    assert _fetch_order(client, org["id"], order["id"])["status"] == "pending"
    assert _subscription(client, org["id"]) is None


def test_webhook_unknown_payment_code(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _create_sepay_order(client, org["id"], "growth")
    order = response.json()
    body = simulate_sepay_webhook(client, order, code="TC99999999", content="TC99999999")
    assert body == {"success": False, "code": "01", "message": "Order not found"}
    assert _fetch_order(client, org["id"], order["id"])["status"] == "pending"


def test_webhook_code_extracted_from_content(client, monkeypatch):
    """SePay's own parse may leave ``code`` empty; the backend falls
    back to extracting the payment code from the transfer content."""
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth")
    # A second, still-pending order (same plan = renewal, no confirm
    # needed) whose code only appears in the transfer content, not
    # in the payload's ``code`` field.
    response = _create_sepay_order(client, org["id"], "growth")
    assert response.status_code == 201, response.text
    second = response.json()
    body = simulate_sepay_webhook(
        client,
        second,
        code="",
        content=f"chuyen khoan {second['sepay_payment_code']} cam on",
    )
    assert body == {"success": True}
    assert _fetch_order(client, org["id"], second["id"])["status"] == "paid"


def test_webhook_outgoing_transfer_ignored(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _create_sepay_order(client, org["id"], "growth")
    order = response.json()
    body = simulate_sepay_webhook(client, order, transferType="out")
    assert body == {"success": True}
    assert _fetch_order(client, org["id"], order["id"])["status"] == "pending"


def test_webhook_wrong_account_number(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    response = _create_sepay_order(client, org["id"], "growth")
    order = response.json()
    body = simulate_sepay_webhook(client, order, accountNumber="9999999999")
    assert body == {"success": False, "code": "01", "message": "Order not found"}
    assert _fetch_order(client, org["id"], order["id"])["status"] == "pending"


def test_webhook_bidv_virtual_account(client, monkeypatch):
    """BIDV personal: QR shows the VA, payload accountNumber is the
    main account and subAccount carries the VA — must still match."""
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    monkeypatch.setenv("SEPAY_ACCOUNT_NUMBER", "96247TRUSTCHECKOUT")
    response = _create_sepay_order(client, org["id"], "growth")
    order = response.json()
    body = simulate_sepay_webhook(
        client,
        order,
        accountNumber="1234567890",
        subAccount="96247TRUSTCHECKOUT",
    )
    assert body == {"success": True}
    assert _fetch_order(client, org["id"], order["id"])["status"] == "paid"


def test_sepay_renewal_and_plan_change(client, monkeypatch):
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    first = buy_plan(client, org["id"], "growth")
    first_subscription = _subscription(client, org["id"])
    # Same plan again: renewal — the same subscription extends.
    buy_plan(client, org["id"], "growth")
    renewed = _subscription(client, org["id"])
    assert renewed["id"] == first_subscription["id"]
    assert renewed["end_at"] > first_subscription["end_at"]
    # Different plan without confirm: 409 at order time.
    response = _create_sepay_order(client, org["id"], "starter")
    assert response.status_code == 409, response.text
    # With confirm: old subscription superseded, new one active.
    buy_plan(client, org["id"], "starter", confirm_plan_change=True)
    current = _subscription(client, org["id"])
    assert current["plan"]["code"] == "starter"
    assert current["id"] != first_subscription["id"]
    orders = client.get(f"/api/v1/organizations/{org['id']}/billing/orders").json()
    assert orders["total"] == 3
    statuses = {o["txn_ref"]: o["subscription_status"] for o in orders["items"]}
    assert statuses[first["txn_ref"]] == "superseded"


def test_repeated_sepay_orders_renew_the_same_subscription(client, monkeypatch):
    """Three SePay payments for the same plan are renewals of the
    same subscription, so there is still exactly one active one."""
    _, org, _ = authed_org(client)
    enable_sepay(monkeypatch)
    first = buy_plan(client, org["id"], "growth")
    second = buy_plan(client, org["id"], "growth")
    third = buy_plan(client, org["id"], "growth")
    orders = client.get(f"/api/v1/organizations/{org['id']}/billing/orders").json()
    assert orders["total"] == 3
    assert {o["provider"] for o in orders["items"]} == {"sepay"}
    assert {o["txn_ref"] for o in orders["items"]} == {
        first["txn_ref"],
        second["txn_ref"],
        third["txn_ref"],
    }
    assert _subscription(client, org["id"])["plan"]["code"] == "growth"
