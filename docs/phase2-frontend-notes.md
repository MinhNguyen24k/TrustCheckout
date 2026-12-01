# Phase 2 — Frontend notes (Identity & Website Management)

Working dir: `~/workspace/trustcheckout-phase2/` (copy of the Phase 1
skeleton, main HEAD `f7df7d87` after PR #1 merged). Branch for the
parent agent to push/PR: `feature/trustcheckout-phase2-identity-website`.
This document covers the **Frontend half only**. Backend is owned by
the Backend subagent (`docs/phase2-local-dev.md` Backend section).

## What was built

- **Routing** — TanStack Router (code-based) in
  `Frontend/src/routes/router.tsx`, wired in `src/main.tsx`:
  `/login`, `/register`, `/verify-email?token=…`, `/` (dashboard,
  protected), `/organizations`, `/websites` (protected). Protected
  routes redirect to `/login` when unauthenticated; auth pages
  redirect to `/` when a session already exists. The root route
  hydrates the session from the HttpOnly cookie once per app load.
- **API layer** — `Frontend/src/lib/api.ts`: axios with
  `withCredentials: true`, in-memory access token (Bearer header when
  present, never localStorage), typed functions for **every** Phase 2
  endpoint in `API_CONTRACT_PHASE2.md`, error shape
  `{"error":{"code","message"}}`, pagination (`skip`/`limit`).
  401 handling: one silent refresh retry, then redirect to `/login`
  (never on auth pages, never for auth endpoints). No `fetch()` in
  any component.
- **Stores** — `src/stores/auth.ts` (Zustand: user + in-memory
  access token + `hydrate()`), `src/stores/org.ts` (Zustand:
  `currentOrgId` / `currentWebsiteId` persisted in localStorage
  under `trustcheckout:selection:v1`; switching org clears the
  website).
- **UI** — `src/components/ui/`: minimal Shadcn-style Button, Input,
  Label, Card, Alert (plus a `Field` label+input+error wrapper),
  theme-aware via the tokens in `src/index.css`. Labelled as
  placeholders to be replaced by the Shadcn Admin migration.
- **Auth** — `src/features/auth/`: LoginForm, RegisterForm
  (shows the real dev-only `verification_url` when the API returns
  one, labelled dev-only), VerifyEmail (reads `?token=`, calls the
  API, success/failure from the response, plus a resend form),
  LogoutButton. React Hook Form + Zod everywhere, loading/error
  states, no fake success.
- **Organisations** — `src/features/organizations/`:
  OrganizationList, OrganizationCreateForm, OrganizationSwitcher
  (header), MembersList (role update / remove, controls shown only
  to Owner/Admin; Owner rows can never be changed/removed here —
  the backend enforces the same rules).
- **Websites** — `src/features/websites/`: WebsiteList (org-scoped,
  `?status=` filter, empty state; selecting a website opens its
  detail panel below the list), WebsiteCreateForm, WebsiteEditForm
  (no URL change in Phase 2), WebsiteActions (Archive/Restore
  buttons), WebsiteVerificationPanel (meta-tag + well-known
  instructions from the API, copy-token button, Check button,
  attempts / last_error / verified_at display),
  WebsiteStatusBadge.
- **Dashboard** (`src/features/dashboard/DashboardPage.tsx`) — only
  real API data: my organisations, websites of the current org,
  verification status counts computed from that list. No KPIs, no
  charts, no invented numbers; empty states when there is no data.
- **Layout** — `src/App.tsx` replaces the Phase 1 skeleton home
  page: header (nav, org switcher, language switcher, theme
  toggle, email, logout), footer with an honest Phase 2 note
  (Shadcn Admin migration pending) and the real Backend health
  status. Auth pages render without the header.

## i18n — Vietnamese / English

- `src/lib/i18n.ts` initialises i18next + react-i18next; wired in
  `src/main.tsx` before rendering. Default language **vi**.
- `src/locales/vi.json` and `src/locales/en.json`: 198 keys each,
  identical key sets (verified by script — see below).
- `src/components/LanguageSwitcher.tsx` in the header: persists
  `trustcheckout-lang` in localStorage, switches with
  `i18n.changeLanguage`, **no page reload**.
- Every user-facing string goes through `t()`. Strings that
  intentionally stay hardcoded (not UI copy): the brand name
  `TrustCheckout`; the `404` code; language names `Tiếng Việt` /
  `English` in the switcher (names of languages in themselves);
  the URL placeholder `https://example.com` in the website form;
  verification token / meta-tag / well-known URL values returned by
  the API (shown verbatim as code).

## Theme — light / dark

- `src/lib/theme.ts` + `src/components/ThemeToggle.tsx` (Sun/Moon,
  lucide-react, translated accessible label) in the header.
- Preference persisted in localStorage (`trustcheckout-theme`:
  `light` | `dark` | `system`); first visit defaults to the OS
  preference via `matchMedia('(prefers-color-scheme: dark)')`.
  The toggle switches between explicit light/dark; `system` only
  applies until the user first toggles.
- Tailwind v4 class strategy: `@custom-variant dark` +
  Shadcn-style CSS variables (`:root` light, `.dark` dark) in
  `src/index.css`, exposed as `bg-background`, `text-foreground`,
  `bg-card`, `text-muted-foreground`, `border-border`, … All
  Phase 2 components use token utilities or explicit `dark:`
  variants (status badges); no hardcoded white-only backgrounds.
- FOUC guard: the inline script in `Frontend/index.html` reads
  localStorage / OS preference and sets the `dark` class on
  `<html>` **before** the app loads. `initTheme()` in `main.tsx`
  re-applies the same logic at boot.

## How to run

```bash
cd Frontend
cp .env.example .env   # VITE_API_URL=http://localhost:8000
npm install
npm run dev            # http://localhost:5173
npm run typecheck      # tsc --noEmit
npm run build          # tsc -b && vite build
```

The Backend must run at `VITE_API_URL`; the footer reports
whether it answers.

## Deviations / judgement calls

1. **`@hookform/resolvers` NOT added.** No new UI libraries and no
   installs were allowed, so forms use a minimal local zod →
   react-hook-form resolver in `src/lib/form.ts`. Call sites already
   match the official `zodResolver<Values>(schema)` signature, so
   swapping it later is a one-line change.
2. **`i18next` + `react-i18next` declared** in `package.json`
   (`^23.0.0` / `^15.0.0`) per the additional brief — declared
   only, **not installed**. `tsconfig.json` gained
   `"resolveJsonModule": true` so the locale JSON files can be
   imported.
3. **Members list shape**: the contract shows member objects
   without pinning a wrapper, so `listMembers()` accepts both a
   bare array and a paginated `{items}` response.
4. **Verification record shape**: the contract does not pin the
   GET `.../verification` record fields, so `VerificationRecord`
   keeps `token` / `expires_at` / timestamps optional.
5. **VerifyEmail token**: read via `URLSearchParams` instead of
   the router's typed search params — same behaviour, no coupling
   between the feature component and the route definition.
6. **Website detail / edit / verification** render inside the
   `/websites` page (selected-website panel below the list). No
   extra routes were added beyond the contract's six.
7. **`Field` component** in `src/components/ui/` is an extra
   beyond the five named components (label + control + error
   wrapper, shared by all forms).
8. **No new dependencies besides i18next/react-i18next.**
   `package.json` is otherwise unchanged; `.env.example` is
   unchanged (`VITE_API_URL` kept).

## What was NOT verified (honest)

- **No `node_modules` exists in this working copy and `npm
  install` was forbidden, so `npm run typecheck`, `npm run
  build`, `npm run lint` and `npm run dev` were NOT run.** The
  parent agent must run `npm install && npm run typecheck &&
  npm run build` after checkout and fix anything the compiler
  reports.
- **No end-to-end check against a running Backend** (none is
  running here): login/register/verification flows were not
  exercised in a browser. The API calls follow the contract
  exactly, but a live pass is still needed.
- **No visual check of light/dark rendering** (no browser run):
  classes were chosen to be theme-aware, but contrast should be
  eyeballed in both themes once the app runs.

## What WAS checked (without node_modules)

- Locale files parse as JSON; `vi.json` and `en.json` have
  identical key sets (198 keys each) — script output: no keys
  missing on either side.
- Every `t("…")` key used in `src/**/*.tsx|ts` was extracted and
  compared against the locale key sets: 193 static keys, all
  present in both files. The 9 remaining keys are reached only via
  dynamic `t()` calls (`dashboard.counts*`, `organizations.role.*`)
  and were verified present by hand. The generic API fallback
  message in `lib/api.ts` also goes through `i18n.t()`.
- All source files were re-read after writing; grep for
  hardcoded Vietnamese text in `.tsx` files and for UI strings
  outside `t()`; the only leftovers are the ones listed under
  "i18n" above (brand name, `404`, language names, the URL
  placeholder, API-returned verification values).
- `git` is not initialised in this working copy, so no branch
  was created here; the parent agent owns push/PR/merge.
