# Phase 2 decisions — Identity and Website Management (2026-12-01)

Decisions actually made while implementing Phase 2 (Workflows 1 + 2).
Where a Phase 0 decision was revisited, the reason is recorded here.

## Auth: JWT in a secure HttpOnly cookie (Phase 0 choice confirmed)

- **Chosen:** JWT access tokens in an HttpOnly cookie (`tc_access`,
  15 min, HS256, signed with `SECRET_KEY`), plus an opaque refresh token
  in a second HttpOnly cookie (`tc_refresh`, 30 days), rotated on every
  refresh. Sessions are stored server-side (`sessions` table, refresh
  token stored as a SHA-256 hash); logout and logout-all revoke them.
- **Why not Clerk (the Phase 0 alternative):** the project is a
  graduate-level build where the auth flow itself is part of the
  deliverable, and Clerk would hide the session/refresh/verification
  mechanics the thesis needs to show. Clerk also adds an external
  dependency and per-user cost for a B2B product whose user count is
  small. Revisit if the product ever needs social logins beyond Google
  or enterprise SSO.
- **Why not a separate `JWT_SECRET`:** one secret, `SECRET_KEY`, signs
  the JWTs. A second secret would only add a misconfiguration surface
  (two values to rotate, two values to leak) for no security gain at
  this scale. If key rotation becomes a requirement, introduce a
  `JWT_KEY_ID` + key set then — not before.
- **Why HttpOnly cookie, not `Authorization: Bearer`:** the frontend is
  a first-party SPA on the same origin; a cookie keeps the token out of
  JavaScript entirely. Cookies are `HttpOnly`, `Secure` in prod,
  `SameSite=Lax`, `Path=/api/v1/auth` for the refresh cookie (so it is
  only sent to auth endpoints).

## Password hashing: Argon2id (argon2-cffi), not bcrypt

- **Chosen:** Argon2id via `argon2-cffi` (memory cost 64 MiB, time cost
  3, parallelism 4 — OWASP's recommended parameters for Argon2id).
- **Why not bcrypt:** Argon2id is memory-hard (resistant to GPU/ASIC
  cracking), has no 72-byte password limit, and is OWASP's current
  first recommendation for password storage. bcrypt remains acceptable,
  but Argon2id is strictly stronger on the same hardware budget.
- The hasher lives in `app/core/security.py` (`hash_password` /
  `verify_password`) so the algorithm can be swapped without touching
  the service layer. Passwords are validated (min 8 chars, mixed case,
  digit, symbol) in the `RegisterRequest` schema, not in the hasher.

## Email verification: real tokens, no fake sending

- Verification is a random 32-byte token, SHA-256-hashed in the
  `email_verifications` table, 24 h expiry, single use. Login returns
  403 until the address is verified.
- **No SMTP is wired up and no email is faked.** In dev,
  `DEV_EXPOSE_VERIFICATION_TOKEN=true` makes register return a
  `dev_verification_url` and logs it; in prod the token must be emailed
  by a mailer that does not exist yet (Phase 3+ or the billing track).
  The flag is rejected by the prod settings validator if left on.
- `POST /auth/verify-email` accepts the token as a JSON body
  (`{"token": ...}`) **or** as a `?token=` query parameter, because the
  dev URL uses the query form — a URL the endpoint rejects is a bug,
  and that exact bug was caught by the curl end-to-end check and fixed
  in this phase.

## Google OAuth: verify the ID token server-side (google-auth)

- **Chosen:** `google.oauth2.id_token.verify_oauth2_token` from the
  `google-auth` library, audience = `GOOGLE_CLIENT_ID` from env.
  The frontend sends only the ID token; the backend verifies signature,
  issuer, audience and expiry. Google users are auto-verified and are
  linked to an existing email account when one exists.
- **Not configured = honest 503:** when `GOOGLE_CLIENT_ID` is blank,
  `POST /auth/google` returns 503 `google_not_configured`. The API
  never claims a real Google login without verification.
- `GOOGLE_CLIENT_SECRET` is declared but unused in Phase 2 — it is
  reserved for a future server-side authorization-code exchange. It is
  not a secret that is needed to verify an ID token.

## RBAC: enum role on the membership, permission map in code

- Roles are `owner / admin / analyst / viewer`, stored as an enum on
  `OrganizationMember`. Permissions are a static map
  (`ROLE_PERMISSIONS` in `app/models/identity.py`): Owner/Admin have
  all Phase 2 permissions; Analyst can create/read/update websites but
  not manage members or archive; Viewer is read-only.
- Permission checks are FastAPI dependencies
  (`require_permission("website.create")` etc.) so a route cannot
  forget its check. Membership lookup returns 404 for non-members, so
  a non-member cannot tell whether an org id exists.
- The last Owner cannot be demoted or removed (checked in the service
  layer, tested).

## Tenant isolation: `OrganizationScopedMixin` is a real filter

- Every website query filters on `organization_id`, and every org
  route resolves the org through the caller's membership first.
  Cross-org access is tested and returns 404, not 403, so one tenant
  cannot probe another tenant's ids.
- One subtlety found while testing: the mixin's `organization_id`
  column has no foreign key, so the `Organization.websites`
  relationship could not resolve. `Website` overrides the column with
  its own `ForeignKey("organizations.id", ondelete="CASCADE")` and the
  mixin stays FK-free by design (it is shared by entities whose parent
  table differs).

## Website verification: token/file method, SSRF-hardened fetch

- Ownership is proven by a meta tag on the homepage or a file at
  `/.well-known/trustcheckout-verification.txt`. The token is a public
  proof string (like a Search Console token): stored in plain text by
  design, meant to be published on the site, never usable as a
  credential.
- The fetcher (`app/services/website_verification.py`) resolves the
  host and rejects private/loopback/link-local/reserved/metadata IPs,
  allows http/https only, follows at most 3 redirects (re-validating
  each hop), caps the body at 2 MiB and times out after 10 s. A failed
  fetch never raises — it is recorded as a failed attempt with
  `last_error` and the website becomes `verification_failed`.
- Duplicate domains: a (organization, domain) pair is unique only
  while the existing row is not archived. This is enforced twice —
  a service-level check (for the 409 message) and a **partial unique
  index** (`uq_website_org_domain_active ... WHERE status != 'archived'`)
  in both the model and migration 0002, so the rule holds even if a
  future code path forgets the check. A plain `UNIQUE` constraint
  would have blocked re-registration of an archived domain forever;
  that bug was caught by a test in this phase.
- Enums are stored by **value** (`values_callable`), not by name, so
  the values in the database match the values in the migration's
  `CHECK` constraints. (SQLAlchemy's default is to store the enum
  member *name*; on PostgreSQL that would have violated the migration
  CHECK. Caught by inspection, fixed before any Postgres run.)

## Two FastAPI gotchas fixed in this phase (for future phases)

1. **A dependency parameter becomes a body field.** Phase 1's `get_db`
   took a plain `settings` parameter; FastAPI treated it as a body
   field of every endpoint using `get_db`, so request bodies had to be
   wrapped as `{"payload": ...}` (422 otherwise). `get_db` now takes
   no parameters and reads settings internally. Rule: **dependency
   functions must only declare parameters that are themselves
   dependencies** (`Annotated[..., Depends(...)]`).
2. **A body param with a default needs `Body()`.** An optional JSON
   body must be declared as
   `payload: Annotated[Model | None, Body()] = None`; putting the
   default inside `Body(default=None)` raises at startup.

## SQLite in tests and local dev

- Tests use a throwaway file-based SQLite database per test
  (`aiosqlite`); PostgreSQL is not required to run them. Two
  consequences: SQLite timestamps are second-precision (so "latest
  verification row" ties — the verify endpoint accepts an explicit
  `{"method": "file"}` to disambiguate), and SQLite URLs need **four**
  slashes for an absolute path
  (`sqlite+aiosqlite:////tmp/app.db`); three slashes is a relative
  path and fails with "unable to open database file".
- Migration 0002 is dialect-aware: `pgcrypto` is only enabled on
  PostgreSQL, and server defaults use `sa.func.now()` (not `now()`),
  which works on both dialects. The partial unique index is created
  with both `postgresql_where` and `sqlite_where`.

## Batch #23 — website verification is UI-deprecated (not deleted)

- The Verify button, verification dialog and instructions flow were
  removed from `Frontend/src/pages/websites.tsx`. Verification is
  no longer part of the product flow: since the 2026-12-05 decision
  any registered website can be audited / browser-scanned, and the
  extension is now the primary scan path.
- UI-only removal. The backend verification endpoints, the
  `WebsiteVerification` model, the verification data of already
  verified sites, and all verification tests are kept untouched:
  reports, overview (`verified_percentage`) and other screens still
  read the stored status. The endpoints are deprecated in the UI
  only — do not delete them without a data migration and a check
  of every reader of the verification status.
