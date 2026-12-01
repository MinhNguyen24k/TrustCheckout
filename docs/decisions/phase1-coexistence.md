# Decision record — Phase 1 temporary coexistence (to be resolved)

**Status:** Accepted for Phase 1 only. To be resolved by the archive
step after Alan reviews Phase 1.

## Context

The repository `MinhNguyen24k/TrustCheckout` on `main` currently
contains the full OpenReplay codebase (AGPLv3) plus a Next.js
landing template. Alan confirmed on 2026-12-01 that OpenReplay is
**reference only** — it is not the TrustCheckout codebase, and its
code must not be copied into TrustCheckout.

Phase 0 (Section B.2) recommended archiving that reference code out
of `main` in Phase 1. The Phase 1 implementation task, however,
explicitly forbade deleting, moving or modifying any existing file
in this phase, so the archive step is **deferred**, not cancelled.

## Decision

Phase 1 creates the new TrustCheckout monorepo alongside the
existing code, using the exact capitalised folder names from the
Master Prompt:

| New (TrustCheckout, Phase 1) | Existing (OpenReplay, reference only) |
| --- | --- |
| `Backend/` (FastAPI skeleton) | `backend/` (Go), `api/` (FastAPI, OpenReplay) |
| `Frontend/` (React/Vite skeleton) | `frontend/` (OpenReplay, antd) |
| `Infra/` (Docker Compose) | `scripts/docker-compose/` (OpenReplay) |
| `MCP/` (Python stub) | `mcp_app/` (OpenReplay, TypeScript) |

The landing template `chatdeck-shadcn-saas-landing-page-template-main/`
is also left untouched in Phase 1.

## Consequences

- `main` + this branch temporarily contain two products side by
  side. Readers must not confuse them: the TrustCheckout product
  is only in `Backend/`, `Frontend/`, `Infra/`, `MCP/` and
  `docs/phase1-local-dev.md`.
- The root `README.md` still describes OpenReplay. The TrustCheckout
  local-dev guide is `docs/phase1-local-dev.md` until the root README
  is replaced as part of the archive step.
- CI in `.github/workflows/trustcheckout-ci.yml` only covers the new
  folders. The 31 existing OpenReplay workflows are untouched.
- No OpenReplay file was modified, moved or deleted in Phase 1.
  No OpenReplay code was copied into the new folders.

## What resolves this

After Alan reviews Phase 1, the archive step (Phase 0, Sections
B.2 and L-03) runs as its own reviewed change: tag/branch archive
containing the OpenReplay + landing-template state, an ADR recording
the reference-only decision and the AGPLv3 risk, then removal of
that code from the product tree on `main`. That step needs Alan's
explicit approval and a restorable git checkpoint. It is not part
of Phase 1.
