"""Payment provider seam — SePay only.

SePay is the single payment provider (decision 2026-12-03: keep
SePay, remove VNPay and PayOS entirely, never build MoMo/ZaloPay).
A provider is a module under ``app.services`` that implements:

- ``is_configured(settings) -> bool`` — every credential the
  provider needs is set (blank credentials mean the provider is
  unavailable, never faked).
- A create-payment step — SePay has no hosted page at all, so
  ``billing_service`` returns transfer instructions (bank, account,
  payment code, VietQR URL) built from the order and the SePay
  settings instead.
- ``verify_callback(...) -> bool`` — verifies the gateway's
  server-to-server notification before anything is trusted
  (``sepay.verify_webhook_signature`` over the raw webhook body).

``billing_service`` owns all the shared rules — one active
subscription per organization, renewal vs plan change,
entitlements, and activation only from a verified callback.
Providers never touch subscriptions.
"""

from __future__ import annotations

# The only provider the billing API accepts. SePay is the single
# payment method: bank transfer with a payment code, verified by
# webhook. VNPay and PayOS were removed 2026-12-03 (see
# ``docs/sepay/DECISIONS.md``); MoMo/ZaloPay will not be built.
PROVIDERS: tuple[str, ...] = ("sepay",)

PROVIDER_NAMES: dict[str, str] = {
    "sepay": "SePay",
}

# No future providers: the 2026-12-03 decision is SePay-only.
FUTURE_PROVIDERS: tuple[str, ...] = ()


def is_known_provider(provider: str) -> bool:
    """True when ``provider`` is an implemented provider."""
    return provider in PROVIDERS
