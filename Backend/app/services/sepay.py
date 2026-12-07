"""SePay helpers — pure functions, no network calls.

SePay is a bank-transfer gateway, NOT a hosted checkout: the
customer transfers money to the merchant's bank account with a
payment code in the transfer content, and SePay POSTs a webhook
when it detects the transfer. There is no payment URL to redirect
to — the backend returns transfer instructions instead.

Facts verified against the official SePay developer docs
(https://developer.sepay.vn, read 2026-12-03):

- Webhook auth is chosen per webhook in the SePay dashboard
  (my.sepay.vn, Test mode or Live): None / API Key / HMAC-SHA256
  (recommended) / OAuth 2.0. This module implements HMAC-SHA256,
  the recommended method — Alan must pick it when creating the
  webhook (see ``docs/sepay/DECISIONS.md``).
- HMAC-SHA256: SePay signs ``{timestamp}.{raw_body}`` with the
  webhook Secret Key and sends ``X-SePay-Signature:
  sha256={hex}`` plus ``X-SePay-Timestamp: {unix seconds}``. The
  signature covers the RAW body bytes — re-serialising parsed JSON
  does not reproduce it. Timestamps more than 5 minutes off are
  rejected (anti-replay, per SePay's own webhook example).
- Webhook payload (JSON): ``id`` (SePay transaction id),
  ``gateway``, ``transactionDate``, ``accountNumber``,
  ``subAccount``, ``code`` (payment code parsed from the transfer
  content), ``content`` (full transfer content),
  ``transferType`` (``"in"`` / ``"out"``), ``transferAmount``,
  ``accumulated``, ``referenceCode``, ``description``.
- Payment codes are at most 10 characters and are detected in the
  transfer content against the prefixes configured at
  Company → General settings → Payment code structure. This
  backend uses ``"TC"`` + 8 digits (exactly 10 chars) and also
  extracts the code from ``content`` itself, so matching does not
  depend on the dashboard prefix configuration.
- Test mode (my.sepay.vn sidebar) is fully separate from Live:
  "Mô phỏng giao dịch" (Simulate transaction) creates a mock
  incoming transfer and fires webhooks exactly like a real one,
  no real money moves. A webhook URL can be a public URL (a
  tunnel) or received via SePay CLI ``webhook listen``.
- SePay retries delivery up to 7× over 5h on a non-2xx answer,
  so the webhook endpoint always answers HTTP 200 (the outcome
  rides in the body).
- VietQR image (optional, for the transfer instructions): the
  public VietQR Quick Link service builds a scannable QR from
  real order data — ``https://img.vietqr.io/image/<BANK_ID>-
  <ACCOUNT_NO>-<TEMPLATE>.png?amount=...&addInfo=...&
  accountName=...`` where BANK_ID is the bank BIN, common name or
  NAPAS short name (e.g. ``970418``, ``Vietinbank``, ``BIDV``).
  No API key, no stored image — the URL is derived from the order
  at response time.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from urllib.parse import quote, urlencode

# The VietQR Quick Link image service (public, no key): a scannable
# QR built from the real order data. Template "compact2" shows the
# beneficiary name, amount and memo.
VIETQR_IMAGE_BASE_URL = "https://img.vietqr.io/image"
VIETQR_TEMPLATE = "compact2"

# Payment code: "TC" + 8 digits, exactly 10 characters — the SePay
# maximum. Generated per order, unique in ``payment_orders``.
SEPAY_PAYMENT_CODE_PREFIX = "TC"
SEPAY_PAYMENT_CODE_LENGTH = 10

# HMAC anti-replay window (seconds), per SePay's webhook example.
SEPAY_SIGNATURE_MAX_AGE_SECONDS = 300


def generate_payment_code() -> str:
    """A random payment code: ``"TC"`` + 8 digits.

    Exactly 10 characters, the SePay maximum. Randomness makes a
    collision negligible; the service also checks the database
    before using one.
    """
    digits = "".join(secrets.choice("0123456789") for _ in range(8))
    return f"{SEPAY_PAYMENT_CODE_PREFIX}{digits}"


_PAYMENT_CODE_RE = re.compile(r"TC\d{8}")


def extract_payment_code(content: str | None) -> str | None:
    """The ``TC`` + 8 digits payment code inside transfer content.

    SePay parses the code itself into the payload's ``code`` field;
    this is the fallback when that field is empty, and it is also
    how tests build a realistic payload. Returns None when the
    content holds no such code.
    """
    if not content:
        return None
    match = _PAYMENT_CODE_RE.search(content)
    return match.group(0) if match else None


def sign_webhook(timestamp: int, raw_body: bytes, secret: str) -> str:
    """The signature SePay sends: ``"sha256="`` + HMAC-SHA256 of
    ``"{timestamp}.{raw_body}"`` with the webhook Secret Key."""
    message = f"{timestamp}.".encode() + raw_body
    digest = hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def verify_webhook_signature(
    raw_body: bytes,
    signature: str | None,
    timestamp: str | None,
    secret: str,
    *,
    now_unix: int,
    max_age_seconds: int = SEPAY_SIGNATURE_MAX_AGE_SECONDS,
) -> bool:
    """True when the webhook is genuinely from SePay.

    All four must hold: a secret is configured, the signature has
    the ``sha256=<hex>`` shape, the timestamp is an integer within
    ``max_age_seconds`` of ``now_unix`` (anti-replay), and the
    HMAC over ``"{timestamp}.{raw_body}"`` matches. Comparison is
    case-insensitive and timing-safe.
    """
    if not secret or not signature or not timestamp:
        return False
    try:
        timestamp_int = int(timestamp)
    except (TypeError, ValueError):
        return False
    if abs(now_unix - timestamp_int) > max_age_seconds:
        return False
    expected = sign_webhook(timestamp_int, raw_body, secret)
    if len(signature) != len(expected):
        return False
    return hmac.compare_digest(expected, signature.lower())


def build_transfer_content(payment_code: str) -> str:
    """The transfer content the customer types: the payment code
    itself. SePay detects it in the content and reports it back in
    the webhook's ``code`` field."""
    return payment_code


def build_vietqr_url(
    *,
    bank_code: str,
    account_number: str,
    amount_vnd: int,
    transfer_content: str,
    account_holder: str,
) -> str:
    """A VietQR Quick Link image URL for this order.

    Built purely from the real order data (bank, account, amount,
    transfer content, holder) — no stored image, no API key. The
    image service renders the QR on demand; the URL is only
    returned when all inputs are present.
    """
    path = f"{quote(bank_code, safe='')}-{quote(account_number, safe='')}-{VIETQR_TEMPLATE}.png"
    query = urlencode(
        {
            "amount": amount_vnd,
            "addInfo": transfer_content,
            "accountName": account_holder,
        }
    )
    return f"{VIETQR_IMAGE_BASE_URL}/{path}?{query}"
