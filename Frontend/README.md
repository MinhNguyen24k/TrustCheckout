# TrustCheckout Frontend (Phase 3)

React 19 + TypeScript + Vite + Tailwind CSS 4 + TanStack Router +
TanStack Query + Zustand + react-hook-form + Zod + i18next.

Phase 3 implements **Business Overview**: a website-scoped
overview page (`/overview`) and organisation counts, built only
from real API data — no demo KPIs. Phase 2 implemented Identity &
Website Management (auth, organisations, websites, verification).

## Routes

| Route | Page | Protected |
| --- | --- | --- |
| `/login` | Sign in | Redirects to `/` when already signed in |
| `/register` | Create account | Redirects to `/` when already signed in |
| `/verify-email?token=…` | Email verification + resend | No |
| `/` | Dashboard (my organisations, websites of the current org, verification counts) | Yes |
| `/overview` | Business Overview (selected website: verification, pages collected, activity; org counts; "not yet available" for future modules) | Yes |
| `/organizations` | Organisation list, create, members | Yes |
| `/websites` | Website list (org-scoped, status filter), create, edit, archive/restore, verification | Yes |

Protected routes redirect to `/login` when there is no session.
The session lives in HttpOnly cookies (`tc_access`, `tc_refresh`);
the access token is kept in memory only, never in localStorage.
Current organisation / website ids are persisted in localStorage
(`trustcheckout:selection:v1`).

## i18n — Vietnamese / English

- Default language: Vietnamese (`vi`). Switcher in the header.
- Choice persisted in localStorage (`trustcheckout-lang`), switching
  via `i18n.changeLanguage` with no page reload.
- Translations: `src/locales/vi.json`, `src/locales/en.json`
  (233 keys each, same key set). Init in `src/lib/i18n.ts`.
- Every user-facing string goes through `t()`.

## Theme — light / dark

- Toggle in the header (Sun/Moon). Preference persisted in
  localStorage (`trustcheckout-theme`: `light` | `dark` | `system`),
  defaulting to the OS preference on first visit.
- Class strategy: the `dark` class on `<html>` selects the `.dark`
  tokens in `src/index.css` (Tailwind v4 `@custom-variant dark` +
  Shadcn-style CSS variables). An inline script in `index.html`
  applies the class before the app loads (no flash of wrong theme).
- All components use token utilities (`bg-background`,
  `text-foreground`, `bg-card`, `border-border`, …) and work in
  both themes.

## What exists in Phase 2

| Path | Purpose |
| --- | --- |
| `src/main.tsx` | Entry point; Query client, router, i18n, theme init |
| `src/App.tsx` | Root layout: header (nav, org switcher, language, theme, logout), outlet, footer with Backend health |
| `src/routes/router.tsx` | Code-based TanStack Router + auth guards |
| `src/lib/api.ts` | Centralised API layer (axios, `withCredentials`, 401 → refresh once → redirect to `/login`), typed functions for every Phase 2 endpoint |
| `src/lib/i18n.ts`, `src/lib/theme.ts`, `src/lib/form.ts` | i18n init, theme helpers, minimal zod → react-hook-form resolver |
| `src/lib/utils.ts` | Shadcn `cn()` helper, date formatting per UI locale |
| `src/stores/auth.ts`, `src/stores/org.ts` | Zustand: session (in-memory token) and current org/website (persisted) |
| `src/components/ui/` | Minimal Shadcn-style Button, Input, Label, Card, Alert (+ Field wrapper) — placeholders to be replaced by the Shadcn Admin migration |
| `src/components/ThemeToggle.tsx`, `src/components/LanguageSwitcher.tsx` | Header controls |
| `src/features/auth/` | LoginForm, RegisterForm, VerifyEmail, LogoutButton |
| `src/features/organizations/` | OrganizationList, OrganizationCreateForm, OrganizationSwitcher, MembersList |
| `src/features/websites/` | WebsiteList, WebsiteCreateForm, WebsiteEditForm, WebsiteActions (archive/restore), WebsiteVerificationPanel, WebsiteStatusBadge |
| `src/features/dashboard/` | DashboardPage (real API data only) |
| `src/features/overview/` | OverviewPage (Phase 3: website + org overview, honest empty / "not yet available" states) |
| `src/locales/vi.json`, `src/locales/en.json` | Translations |

## Shadcn Admin migration — PENDING

This is **not** the Shadcn Admin template. That template is local
to Alan and has not been provided/uploaded yet. When it arrives, it
is migrated into this `Frontend/` folder following Phase 0,
Section B.3, and these minimal components are replaced. Do not claim
the migration has happened until that parity check passes.

## Run locally (without Docker)

```bash
cd Frontend
cp .env.example .env
npm install
npm run dev
```

Then open http://localhost:5173. The Backend must run at
`VITE_API_URL` (default http://localhost:8000); the footer reports
whether it answers.

## Run with Docker Compose

See `Infra/docker-compose.yml` and `docs/phase1-local-dev.md`.

## Scripts

- `npm run dev` — Vite dev server (port 5173)
- `npm run build` — `tsc -b && vite build`
- `npm run typecheck` — `tsc --noEmit`
- `npm run lint` — ESLint

## Notes

- Node 20+. New in Phase 2: `i18next` and `react-i18next` are
  declared dependencies. `@hookform/resolvers` was intentionally
  NOT added — a minimal zod resolver lives in `src/lib/form.ts`
  (see `docs/phase2-frontend-notes.md`).
- This `Frontend/` folder (capital F) is the new TrustCheckout
  frontend. The lowercase `frontend/` folder already in the repo is
  OpenReplay's antd frontend — reference only, do not modify it.
  The two coexist; the archive step that resolves this is pending
  Alan's review (see `docs/decisions/phase1-coexistence.md`).
- No `npm install` / typecheck / build was run in this working copy
  (no `node_modules` here); see `docs/phase2-frontend-notes.md`
  for exactly what was and was not verified.
