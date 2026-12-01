# Decision record — Phase 2 authentication & website verification

Date: 2026-12-01. Status: implemented (Phase 2). Source of truth for
the API shape is `API_CONTRACT_PHASE2.md`; this file records the
*why* behind the choices.

## 1. JWT HS256 + HttpOnly cookies (not Clerk, not sessions-only)

- Access token: JWT, HS256, 15 minutes, signed with `JWT_SECRET`.
  Returned in the JSON body AND set as the HttpOnly cookie
  `tc_access`, so browser clients use the cookie and API/test clients
  can use `Authorization: Bearer <token>`.
- Refresh token: opaque random token (`secrets.token_urlsafe(32)`),
  7 days, stored SHA-256-hashed in the `sessions` table, in the
  HttpOnly cookie `tc_refresh`. Rotated on every refresh; revoked on
  logout. The old refresh token stops working after rotation.
- Why HS256 (not RS256, not Clerk): the Phase 0 open decision
  (JWT vs Clerk) is settled for Phase 2 as plain JWT — no external
  auth provider, no key distribution, single secret from the
  environment. RS256 adds nothing while there is a single backend
  verifying its own tokens. Revisit if a second service ever needs
  to verify tokens without the secret.
- Why cookies + bearer: the frontend is a browser app (cookies keep
  tokens out of JavaScript); the bearer fallback keeps the API
  usable from tests, curl and the future MCP server.
- `JWT_SECRET` ships with a DEV-ONLY default in `.env.example`
  labelled as such. It MUST be replaced by a long random secret in
  any real environment. There is no production deployment in Phase 2.

## 2. Passwords: bcrypt

- `bcrypt` package (`gensalt` / `hashpw` / `checkpw`). Only the hash
  is stored; plaintext is never stored, logged or returned.
- bcrypt rejects inputs over 72 bytes; that surfaces as a 400
  validation error, not a 500.

## 3. Email verification: real token flow, dev-only link

- `email_verification_tokens`: SHA-256 hash of a random token,
  24 h expiry, one-shot (`used_at`). `GET /verify-email?token=…`
  (and `POST {token}`) marks the user verified.
- No SMTP is configured in Phase 2, and the flow is NOT faked:
  while `SMTP_CONFIGURED=false`, register/resend responses include
  `verification_url` labelled `dev_only`. Once SMTP exists, set
  `SMTP_CONFIGURED=true` and the link is sent by email instead —
  it must never appear in an API response in production.
- Resend always answers `{ok: true}` so it never reveals whether
  an email exists or is already verified.
- **Unverified-login rule (decided for Phase 2):** login is ALLOWED
  for unverified users — they can call `/me` and see
  `is_email_verified: false`. Creating an organization or a website
  requires a verified email (403 `forbidden`). Rationale: the user
  must be able to reach the verify/resend UI after logging in, while
  no tenant or scannable resource can be created before the email
  is proven.

## 4. Website verification: meta tag primary, well-known file fallback

- Start returns a fresh random token (valid 7 days) plus
  instructions: `<meta name="trustcheckout-verification"
  content="TOKEN">` on the homepage, OR the exact token at
  `https://<domain>/.well-known/trustcheckout-verification.txt`.
- Check fetches exactly one URL with httpx and the SSRF guard
  (`app/security/ssrf.py`, written fresh for TrustCheckout):
  http/https only, ports 80/443, hostname resolved and every address
  checked against private/loopback/link-local/reserved/metadata
  ranges, timeout 10 s, max 3 redirects (each redirect re-validated),
  max 1 MB body. No crawling — this is not the Phase 5 audit.
- Attempts are counted; after 5 failed attempts the website status
  becomes `verification_failed`. Restarting verification issues a
  fresh token and resets the counter.
- The token is stored in clear in `website_verifications` and is
  returned ONLY by the start endpoint. That is intentional: the
  token is meant to be published on the verified site, so it is not
  a credential; the GET verification endpoint never returns it.
- Restoring an archived website returns it to
  `pending_verification` and clears `verified_at` — it must be
  re-verified (ownership may have changed while archived).

## 5. Roles & last-Owner guard

- Roles: Owner, Admin, Analyst, Viewer. Permission map in
  `app/security/permissions.py`; enforced in the SERVICE layer, not
  only in routes. Owner: all. Admin: members (except anything
  touching the Owner role) + websites + verification. Analyst:
  websites + verification + read. Viewer: read only.
- Tenant isolation: non-members get 404 for an org and everything
  in it; role failures inside one's own org are 403.
- Last-Owner guard: the sole Owner can neither be demoted nor
  removed, and an Owner's role cannot be changed at all via
  `PATCH .../members/{user_id}`. Admins can never touch Owner
  roles or remove an Owner.

## 6. Global domain-duplicate rule

- A domain already registered by ANY organization returns 409
  `conflict` (enforced in the service and by a UNIQUE constraint on
  `websites.domain`). Rationale from the contract: prevent duplicate
  / unauthorized scanning of the same site by two tenants. This is
  deliberately stricter than per-org uniqueness and may need a
  product revisit if legitimate multi-tenant same-domain cases
  appear (e.g. agencies managing a client's site) — that would be a
  Phase 2+ decision, not a silent change.

## 7. Error format & pagination

- Business errors: `{"error": {"code", "message"}}`, codes
  `validation_error` / `unauthorized` / `forbidden` / `not_found` /
  `conflict` / `verification_failed`. Pydantic validation keeps
  FastAPI's default 422 shape (documented in the contract).
- Lists: `{"items", "total", "skip", "limit"}`, `limit` max 100.
