# Phase 13 — Security Checks

All checks below are executable tests in
`Backend/tests/test_security_phase13.py` — run them with:

```bash
cd Backend
python -m pytest tests/test_security_phase13.py -q
```

## 1. Authorization matrix (all passing)

| Check | Result |
| --- | --- |
| Viewer can read overview, websites, funnel, reports, activity log | 200 |
| Viewer cannot create a website, audit, import, risk computation, recommendation generation, report, settings change, member add, or org rename | 403 on every write |
| Analyst cannot approve or reject a recommendation (Owner/Admin only) | 403; Analyst can still read it (200) |
| Member of org B requesting any org A resource (org, websites, one website, overview, findings, reports, activity log, settings) | 404, never 403 — org A's existence is not leaked |
| Unauthenticated caller on every protected group (orgs, org, overview, websites, findings, reports, activity log, settings, `me`) | 401 |

The matrix is the same one Phases 2–11 built up endpoint by
endpoint; Phase 13 is the first place it is asserted as a whole,
in one test, so a future endpoint that forgets its permission
check is caught by the pattern rather than by luck.

## 2. SSRF guard (all passing)

The guard lives in `app/services/website_verification.py`
(`_validate_host`, reused by the Phase 5 audit collector).
It resolves the hostname and rejects the address *before* any
fetch, and re-validates every redirect hop (max 3), with a 2 MiB
response cap and a 10 s timeout.

Hostnames rejected by the validator (unit-tested, no network
request made):

| Hostname | Reason |
| --- | --- |
| `localhost`, `metadata.google.internal` | Blocked by name |
| `127.0.0.1`, `::1` | Loopback |
| `10.0.0.5`, `192.168.1.1`, `172.16.0.9` | Private (RFC 1918) |
| `169.254.169.254` | Link-local — cloud metadata endpoint |
| `0.0.0.0` | Unspecified |

Non-`http(s)` schemes (`file:///etc/passwd`, `ftp://…`,
`gopher://…`) are refused before resolution with
"Only http:// and https:// URLs may be fetched".

Live evidence (unchanged since Phase 2/5): in this VM,
`example.com` resolves to a CGNAT address, so the guard blocks
the fetch and the verification attempt is recorded as failed —
the guard working as designed, not a test artefact.

## 3. Input validation (all passing)

| Bad input | Result |
| --- | --- |
| Register with an invalid email and a short password | 422 `validation_error` |
| Create a website with `url: "not-a-url"` | 422 |
| Upload a `.txt` file as a CSV import | 400/422 |
| Funnel with an inverted date range (`start` after `end`) | 422 |
| Settings with timezone `Not/AZone` / language `xx` | 422 |
| Report with `report_type: "not_a_report"` | 422 |

Every rejection uses the error envelope
`{"error": {"code": ..., "message": ..., "details": ...}}`;
nothing is silently accepted or half-created.

## 4. Secret hygiene (all passing)

Checked on the actual repository tree by the test suite:

- No `.env` file exists in the repository root or in `Backend/`.
- `.env.example` holds no real secret value: `SECRET_KEY` is the
  clearly-marked dev default
  (`dev-only-change-me-before-production`), `VNPAY_HASH_SECRET`,
  `VNPAY_TMN_CODE`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`
  and `MCP_ACCESS_TOKEN` are blank. Production refuses to start
  with the dev key (`ENV=prod` requires a real `SECRET_KEY` —
  Phase 1 config test).
- A grep over the shipped source (`Backend/app`,
  `Backend/alembic`, `MCP/server`, `Infra`, `.github`) finds no
  assignment of a long literal to a secret-looking variable name
  (`secret`, `password`, `api_key`, `hash_secret`,
  `client_secret`). The test-only key in `tests/conftest.py`
  (`test-only-not-a-real-secret-key-32b`) is excluded from the scan: it
  is labelled test-only and never signs a production token.

## 5. What was NOT checked

Honest scope limits — these are not claimed:

- **No penetration test** was performed. The checks above are
  authorization/validation unit + API tests, not an adversarial
  review.
- **No dependency-vulnerability scan** (`pip-audit`, `safety`)
  was run in this phase.
- **No rate limiting** exists to verify: the master prompt lists
  rate limiting as a minimum security requirement (§9), but no
  phase implemented it. It is listed under "Not implemented" in
  the README and as future work in `REPORT.md`.
- **No production TLS / CORS review** against a real deployment:
  there is no deployment here. `ENV=prod` forbids CORS `*` and
  requires `SECRET_KEY` (Phase 1), but that is a config guard,
  not a deployment audit.
- **No audit of the Playwright browser sandbox** beyond the
  crawl-scope rules (same-domain, robots.txt, SSRF per URL, no
  form submission) already tested in Phase 5.
