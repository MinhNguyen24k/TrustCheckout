# TrustCheckout Frontend (Phase 1 skeleton)

React 19 + TypeScript + Vite + Tailwind CSS 4 + Shadcn UI.
**Skeleton only** — one placeholder home page that shows the
Backend health status. No business pages, no authentication, no
business data.

## What exists in Phase 1

| Path | Purpose |
| --- | --- |
| `src/main.tsx` | Entry point; TanStack Query client |
| `src/App.tsx` | Skeleton home page (labelled as skeleton) |
| `src/lib/api.ts` | Centralised API layer (axios) — the only call is `GET /api/v1/health` |
| `src/lib/utils.ts` | Shadcn `cn()` helper |
| `src/routes/`, `src/features/`, `src/components/`, `src/context/`, `src/hooks/`, `src/stores/`, `src/types/`, `src/styles/` | Reserved folders (`.gitkeep` placeholders) for Phases 2+ |

## Shadcn Admin migration — PENDING

This skeleton is **not** the Shadcn Admin template. That template is
local to Alan and has not been provided/uploaded yet. When it arrives,
it is migrated into this `Frontend/` folder following Phase 0,
Section B.3 (inventory → clean backup → move as-is → parity check
at localhost:5173), and this skeleton home page is replaced by the
template's real pages. Do not claim the migration has happened until
that parity check passes.

## Run locally (without Docker)

```bash
cd Frontend
cp .env.example .env
npm install
npm run dev
```

Then open http://localhost:5173. The page reports the Backend
health status; if the backend is not running it says "unreachable".

## Run with Docker Compose

See `Infra/docker-compose.yml` and `docs/phase1-local-dev.md`.

## Scripts

- `npm run dev` — Vite dev server (port 5173)
- `npm run build` — `tsc -b && vite build`
- `npm run typecheck` — `tsc --noEmit`
- `npm run lint` — ESLint

## Notes

- Node 20+. Dependencies are declared in `package.json`. TanStack
  Router and TanStack Query are declared; the router is wired from
  Phase 2, when the first real routes land.
- This `Frontend/` folder (capital F) is the new TrustCheckout
  frontend. The lowercase `frontend/` folder already in the repo is
  OpenReplay's antd frontend — reference only, do not modify it.
  The two coexist in Phase 1; the archive step that resolves this
  is pending Alan's review (see `docs/decisions/phase1-coexistence.md`).
