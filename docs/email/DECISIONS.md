# Email — decisions (SMTP, real outgoing mail)

## What was built

Real SMTP email with the standard library only (`smtplib` +
`email.message`); no new dependency. Service:
`Backend/app/services/email_service.py`. Delivery attempts are
recorded in the `email_log` table (Alembic `0010_email`):
recipient, template, subject, `sent` / `failed`, short error.
**No email body is ever stored** — the verification email body
contains the token, which is a credential until used.

## Templates

Plain-text files under `Backend/app/templates/email/`:
`verify`, `verification_confirmed`, `payment_receipt`,
`audit_completed`, `risk_computed`, `recommendation_approved`,
each in `vi` and `en`. File format: first line
`Subject: ...`, blank line, body; `{placeholders}` are filled from
real records only. Rendering falls back to English when the
requested language has no file. Verification mail defaults to
Vietnamese — a brand-new account has no language preference yet,
and the product's primary market is Vietnam. Payment, audit, risk
and recommendation mail use the org's `default_language`.

## Verification URL shape

```
{FRONTEND_BASE_URL}/verify-email?token=<token>
```

The frontend already had this route (`/verify-email`, reads
`?token=` and calls `POST /auth/verify-email`); the email only
had to point at it. After register with email configured, the
register page shows "check your inbox" instead of a dev link.

## Dev hook, then and now

`DEV_EXPOSE_VERIFICATION_TOKEN` still works, but only as a
dev-only fallback: the register response exposes
`dev_verification_url` only when `ENV=dev` **and** the hook is on
**and** email is not configured. When SMTP is configured, the
token is never in an API response. `ENV=prod` now rejects
`DEV_EXPOSE_VERIFICATION_TOKEN=true` at startup (config
validation), because the token is a credential until the email
is verified.

## Failure semantics

Sending email never fails the operation that triggered it:

- register still creates the account (the user just cannot log
  in until verified — same 403 as before);
- a verified IPN still activates the subscription;
- an audit still completes.

A failed send is a `failed` row in `email_log` plus a log line.
There is intentionally **no retry queue**: SMTP is called
synchronously in the request (via `asyncio.to_thread`, timeout
`SMTP_TIMEOUT_SECONDS`, default 10 s). A background retry worker
would be the next step if delivery reliability matters more than
simplicity.

## What is sent, and when

| Trigger | Recipient | Condition |
| --- | --- | --- |
| Register | the new user | email configured |
| Email verified | the user | email configured |
| IPN paid (RspCode `00`) | order creator | email configured |
| Audit completed / partially completed | **all org members** | `notify_audit_completed` on **and** email configured |
| Risk computed | **all org members** | `notify_risk_computed` on **and** email configured |
| Recommendation approved | **all org members** | `notify_recommendation_approved` on **and** email configured |

All three org notifications go to every member of the org (every
role, ordered by join date), in the org's `default_language` —
users have no stored language preference of their own. The
audit mail used to go to org Owners only (batch #14 changed the
recipients). Each trigger is best-effort: the send runs after the
operation commits and never fails it (audit runner hook, risk
compute hook, recommendation status-change hook — only on a
transition *into* Approved, not on every status update). The
`notifications_sent_by_email` field in the settings response is
`True` for all three. No email is sent for a failed payment or a
failed/cancelled audit — those have no notification preference
at all.

## Configuration

```env
EMAIL_ENABLED=true
SMTP_HOST=smtp.example.com
SMTP_PORT=587            # 465 = implicit TLS, anything else = STARTTLS when SMTP_USE_TLS=true
SMTP_USER=apikey         # blank = no SMTP login (e.g. a local sink)
SMTP_PASSWORD=...
SMTP_FROM=noreply@example.com
SMTP_USE_TLS=true
SMTP_TIMEOUT_SECONDS=10
FRONTEND_BASE_URL=http://localhost:5173
```

No provider is assumed: any SMTP server works (Gmail app
password, SendGrid/Mailgun SMTP relay, a local Postfix, or the
debug sink below). Credentials live only in `.env`, never in the
repo; the password is used in memory for one SMTP login and is
never logged or stored.

## Local testing — debug SMTP sink

`Backend/scripts/debug_smtp_sink.py` is a stdlib-only SMTP
server (Python 3.12 removed `python -m smtpd`) that prints every
message to stdout and appends it to a file. Run it, then run the
API with email pointed at it:

```bash
python Backend/scripts/debug_smtp_sink.py --port 1025 --out /tmp/tc-mail.log
EMAIL_ENABLED=true SMTP_HOST=127.0.0.1 SMTP_PORT=1025 \
  SMTP_FROM=noreply@trustcheckout.test FRONTEND_BASE_URL=http://localhost:5173 \
  .venv/bin/uvicorn app.main:app --port 8000
```

Registering then shows the verification email (with the real
`/verify-email?token=...` link) in the sink output. No real mail
is ever sent in tests: pytest monkeypatches `smtplib.SMTP`
with a fake (see `tests/test_email.py`).

## Not built

- Resend / retry endpoint for a failed email (re-trigger the
  operation, or check `email_log`).
- Failed-payment and failed-audit emails.
- Per-user language preference (verification mail is `vi`).
- HTML email (plain text only).
- Rate limiting on mail sending (no rate limiting exists
  anywhere in the project yet).
