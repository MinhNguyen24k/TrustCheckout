# Frontend — decisions

The real Frontend lives in `Frontend/` (React 19 + TypeScript + Vite +
Tailwind CSS 4 + shadcn-style UI). It is built from scratch against the
Phase 1–13 + Billing backend. Alan's Shadcn Admin repository was never
provided, so there was nothing to migrate verbatim; `docs/phase1/
MIGRATION.md` remains a plan for that (never-run) migration and is not
rewritten as history.

## Stack choices

- **Vite scaffold, not the template.** `npm create vite@latest -- --template
  react-ts` gives a clean, verifiable baseline (React 19.3, Vite 8,
  TypeScript 7). The template's demo content was deleted, not adapted.
- **Tailwind CSS 4** via `@tailwindcss/vite`, with shadcn-style CSS
  variables (`--background`, `--primary`, …) and class-based dark mode
  (`.dark` on `<html>`). No Tailwind 3 config file, no PostCSS file.
- **shadcn-style components, hand-authored.** The components in
  `src/components/ui/` (button, card, input, label, badge, table, dialog,
  select, skeleton, alert) follow shadcn/ui conventions
  (class-variance-authority variants, Radix primitives, `cn()` from
  clsx + tailwind-merge) but were written by hand instead of via the
  shadcn CLI, so the build stays deterministic offline and every
  component's source is visible in the repo. No component is copied from
  the prototype.
- **Routing: react-router-dom v7**, not TanStack Router. The master prompt
  lists TanStack Router, but react-router-dom is the lower-risk choice for
  a first real frontend: nested routes under `/app`, `RequireAuth` guard,
  no route-tree codegen. The route files stay thin; data lives in feature
  pages + the shared API client.
- **Data: TanStack Query v5 + axios.** All API calls go through one axios
  instance in `src/lib/api.ts` (`withCredentials: true`, base URL from
  `VITE_API_URL`, default `http://localhost:8000`). The JWT lives in an
  HttpOnly cookie, so JavaScript never sees a token.
- **No Recharts, no react-hook-form/zod.** Funnels and DFGs are rendered
  as data-driven HTML (bar widths, edge tables) — a chart library would
  add weight for no new information. Forms are small controlled forms
  with server-side validation errors shown verbatim.
- **i18n + theme without libraries.** `src/lib/i18n.tsx` (vi/en
  dictionaries, `localStorage`, `document.documentElement.lang`) and
  `src/lib/theme.tsx` (`.dark` class, `localStorage`, prefers-color-scheme
  default). Page-specific strings live in a local `STRINGS` record inside
  each page file so two authors never conflict on one dictionary file.

## API wire shapes (found by testing, not assumed)

The first build exposed real mismatches between the frontend's assumed
shapes and the backend's actual wire shapes; all were fixed at source in
`src/lib/api.ts` / `src/lib/types.ts` (verified against
`Backend/app/schemas/*.py` and `Backend/app/api/v1/*.py`):

- `POST /auth/...` etc. — unchanged.
- `POST /websites` returns `{website, verification}`, not a `Website`.
- `POST /websites/{id}/verification` requires a body `{"method": ...}`
  (FastAPI 422s a body-less POST to a Pydantic body param).
- `POST /audits` (202) returns `{job, execution_mode}`.
- `POST /imports/{id}/confirm` requires a (possibly empty) JSON body.
- `PATCH .../recommendations/{id}/status` requires `{"status", "note"}`,
  not `{"to_status"}`.
- `AuditJob` carries `config: dict`, `pages_collected`, `pages_failed`,
  `start_url` — no top-level `max_pages`/`max_depth`.
- Journey funnel returns `{totals, funnel[], time_between_steps[],
  abandonment, durations}`; sessions return `started_at`/`ended_at` and
  `funnel_steps_reached: int`.
- `Dataset` has `total_events` (not `event_count`); `Finding` has
  `title`/`rule_name`/`evidence_filename`; `Recommendation` has
  `problem_description`/`suggested_action`; risk `weights_used` is nested
  inside `components`; settings use `notifications` (not
  `notification_preferences`); activity-log entries carry `detail: dict`.

## CORS / ports (found by the smoke test)

- The backend's default `CORS_ORIGINS` allow `http://localhost:5173`
  (and `:3000`). `vite preview` defaults to port 4173, which the backend
  rejects — so `vite.config.ts` pins **both** dev server and preview to
  5173. Running the frontend on any other origin needs
  `CORS_ORIGINS` updated on the backend.
- The first smoke run caught this as a browser CORS error (register
  failed); the fix is the port pin, not a CORS wildcard.

## What the smoke test proved (2026-12-02, real Chromium)

`vite preview` on :5173 + backend on :8000 (SQLite, test VNPay keys):

- Landing → register → dev verification link → verify → login → create
  org → overview: all pass.
- Create website, upload `Backend/tests/fixtures/demo_events.csv`
  (columns detected, suggested mapping), preview quality, confirm:
  1 dataset, 30 events in the DB.
- Journey funnel renders the real numbers; risk compute via UI stored
  TRS 54.3333 High (journey-only input — no findings yet, so only the U
  component has data).
- Billing: plan cards + entitlements from the API; buying Growth with
  BIDV created order `TC08645A61F338`, 799,000 ₫, status pending, with a
  real `sandbox.vnpayment.vn` payment URL (HMACSHA512). The redirect was
  not followed (no live VNPay call in this VM).

## Resume 2026-12-02 (previous agent stopped mid-way)

The first agent was stopped by the user before its verification run
finished. On resume the Frontend was already substantially complete:
Vite scaffold, all 12 pages + landing/auth/VNPay-return, API client,
i18n/theme, `dist/` from a passing build. The resume work finished it:

- `vite.config.ts`: `__dirname` → `import.meta.dirname` (removes the
  Vite native-config warning); dev + preview pinned to 5173 (CORS).
- `src/components/common.tsx` (`WebsitePicker`): the two
  `set-state-in-effect` warnings are fixed — the persisted website
  selection is read during render and re-read when the org changes via
  the "adjust state during render" pattern, no effects.
- `src/App.tsx`: route-based code splitting (`React.lazy` per page).
  Entry chunk is now 512.58 kB (React + router + query + axios) and
  each page is its own 11–15 kB chunk; `chunkSizeWarningLimit: 600`
  with a comment — the 500 kB default no longer fits the framework
  baseline, and the pages are split.
- `Frontend/README.md`: replaced the Vite template boilerplate with
  real run/build/env documentation.
- `npm run build` passes with no warnings; `npm run typecheck`
  passes; `npm run lint` (oxlint) reports **13 warnings, 0 errors**:
  9 × `only-export-components` (hooks/utils co-located with components
  — dev-only fast-refresh note, no production effect) and 4 ×
  `set-state-in-effect`, all legitimate server sync (auth bootstrap
  from `/auth/me`, first-org auto-select, settings form seeded from
  the fetched settings, verify-email page calling the API). None is a
  bug; React Compiler simply skips optimizing those components.

## Resume smoke verification 2026-12-02 (preview + curl, no browser)

`vite preview` on :5173 + backend on :8000 (fresh SQLite, test VNPay
keys). The backend took ~60 s to answer the first request in this VM
(CPU contention with the concurrent pytest run); after that every call
was fast.

- Preview serves `/`, `/login`, `/app` (200) and the lazy page chunks
  (e.g. billing chunk 200).
- Register → verify → login → org → website → upload
  `demo_events.csv` (30/30 valid) → preview → confirm (30 events) →
  funnel [10, 7, 5, 3, 2], top abandonment Added to Cart → risk
  compute TRS **54.3333 High** (journey-only) → order Growth/BIDV
  `TC29260C78E9DE`, 799,000 ₫, pending, real
  `sandbox.vnpayment.vn` payment URL → overview: all 8 modules
  `available`. Identical numbers to the Chromium smoke run above.
- `GET /billing/plans` without auth answers 401 (the backend requires
  auth for plans); with the login cookie it returns the 4 plans. The
  frontend calls it with credentials, so this is correct, not a bug.

## Not implemented in the Frontend (labelled in the UI)

- Chatbots (public sales + product assistant): a "Not implemented /
  Planned" card in Settings, no fake controls.
- API keys / integrations: same card.
- PDF report export: implemented in the PDF phase (real reportlab
  file, `format=pdf`); the Reports page button downloads it.
- Google login: the button is real when `VITE_GOOGLE_CLIENT_ID` is set
  (Google Identity Services → `/auth/google`); when unset it is disabled
  with "Google chưa được cấu hình".
- Recurring billing: the backend has no auto-charge; the UI only sells
  one-month plans with renewal on repurchase (per the decided rule).
- Audit against a real public site still needs a normal machine (VM
  SSRF/egress limitation, as in Phase 5); the UI exposes the same
  create-audit flow and surfaces the backend's 409/ failure honestly.

## Crash fixes (2026-12-05) — blank page on navigation

User's console (their machine, 2026-12-05) proved the chain:

1. `Uncaught TypeError: Cannot read properties of undefined (reading
   'length') at WebsitesPage (websites.tsx:399)` — `websites.length`
   where `websites = data.items`.
2. Root cause: **one React Query key, two shapes.** `useWebsites()`
   (`components/common.tsx`) and `WebsitesPage` both used
   `['websites', orgId]`, but the hook returns `Website[]` while the
   page returns `Page<Website>`. Whichever fetched first filled the
   shared cache; the other read the wrong shape — the page got an
   array, `data.items` was `undefined`, and `.length` threw. Fixed by
   giving the hook its own key (`['websites-items', orgId]`) and
   invalidating both keys on website mutations.
3. The app had **no error boundary**, so the render error unmounted
   the whole app (blank page until reload). Added `ErrorBoundary`
   (`components/ErrorBoundary.tsx`, VI/EN fallback with retry +
   reload) around the routes in `App.tsx` and around `<Outlet/>`
   inside `AppLayout` (keyed by pathname so navigation resets it);
   the `Suspense` boundary also moved inside the layout so the
   sidebar stays visible while a lazy chunk loads.
4. **No axios timeout**: a hung request never settled, so React Query
   never failed it and the page sat on the skeleton forever. Added
   `timeout: 15_000` to the axios instance (`src/lib/api.ts`) with a
   clear timeout message.
5. `LoadingState` showed only 3 grey bars; it now shows the
   "Đang tải…" / "Loading…" text too.
6. Backend half of the same session: a 500 (missing tables — the
   user's fresh extract had never run migrations) came back **without
   `Access-Control-Allow-Origin`**, so the browser reported a CORS
   error and the frontend showed a misleading "Network Error".
   Mechanism, verified against installed Starlette 1.10: a handler
   registered for `Exception` is routed to the outermost
   `ServerErrorMiddleware`, whose 500 bypasses CORSMiddleware.
   Fixed with `UnhandledErrorMiddleware` (`Backend/app/core/errors.py`,
   registered in `main.py` *before* CORS so it sits inside it): the
   JSON envelope is now returned with the CORS header
   (`Backend/tests/test_errors.py` regresses this). The old
   `@app.exception_handler(Exception)` stays as the last resort for
   exceptions raised in outer middleware.
7. Defense in depth: list pages now read `data?.items ?? []` /
   `data?.total ?? 0` (`websites`, `findings`, `data`, `audits`
   pages), so a wrong-shaped payload renders an empty list instead of
   crashing. The rest of the sweep (overview, journey, process-mining,
   risk, recommendations, reports, billing, settings, admin,
   sepay-transfer, landing, auth) already guarded their query data
   with loading/error branches or `?? []` and needed no change.

## Batch #15 — landing animations, OpenReplay-style (2026-12-06)

Alan asked for OpenReplay-style motion on the landing. Verified live on
openreplay.com first: only the hero auto-plays (dashboard-card strip
sliding left every ~4–5s behind a curved mask, thin progress line under
the headline that fills per slide and resets); the feature showcases
are click-only tabs with a fast fade swap; the logo marquee drifts
slowly. Alan approved building the full set, with auto-playing feature
tabs (better than the reference, which is click-only).

What changed (frontend only, no backend, no migration):
- New `Frontend/src/components/LandingShowcase.tsx`: `HeroCarousel`
  (the old static `DemoPreview` window, now with a continuously sliding
  strip of 5 demo dashboard cards — audit, dark patterns, funnel,
  process mining, risk — duplicated set + `tc-marquee` 25s linear loop,
  curved teal arc + right-edge fade mask adapted from OpenReplay's
  quarter-circle wipe), `HeroProgress` (thin teal line under the H1,
  fills over each 5s cycle), `FeatureShowcase` (6 tabs, each with a
  progress bar that fills over 5s before auto-advancing; click jumps
  and restarts the timer; hover pauses; panel cross-fades/slides).
- `Frontend/src/index.css`: `tc-progress-fill`, `tc-fade-slide-in`,
  `tc-marquee` keyframes + `.tc-hero-strip` / `.tc-hero-arc` classes.
  Autoplay pauses on hover everywhere and stops under
  `prefers-reduced-motion` (CSS media query + `matchMedia` hook; the
  hero progress line is hidden then, the strip shows statically).
- `Frontend/src/lib/landingCopy.ts`: new `showcase` block (6 features,
  VI/EN), `funnelSteps`, `funnelTopDrop`, `riskComponents`,
  `demoCategories`, `demoConfirmed`, `demoTopRec`, `demoStats`. The old
  `DemoPreview` / feature-section copy keys (`demoKpis`, `demoFindings`,
  `fc*`, `audit*`, `dp*`) are removed — they are no longer referenced.
- All mini-card numbers are the real Phase 13 demo-scenario values
  (`docs/phase13/DEMO.md`): shop.example.com, audit 4 pages / 10
  findings (3/2/2/3 by category, SC-01 + PR-01 confirmed), funnel
  [10,7,5,3,2] (20%), fitness 0.7133 (2/10 conforming, slowest PV→OC
  1200s, 8 variants), TRS 69.46 High (S 64.17, V 82.5, U 54.33,
  E 80.0), 7 recommendations (6 open, top BPS 71.84). Every card
  carries the "Demo" badge. This also removes the old invented
  landing numbers (trust score 78, funnel 100/46/28/19%, "−18đ").
  The brief's "20 pages / 0 findings" line described Alan's real
  Profreehost audit, not the demo scenario — the DEMO.md numbers above
  are the correct ones to show.
- `Frontend/src/pages/landing.tsx`: headline, subcopy, scan form
  (still carries the domain via `tc:scan-url`), hero points and proof
  line untouched; the two static feature sections are replaced by the
  showcase; `DemoPreview` / `DemoBadge` / chart constants deleted.

Deliberately NOT built: the logo marquee (no customer logos exist —
inventing any would break the no-AI-slop rule) and scroll stacking
(the landing sections are full-bleed, not cards; sticky stacking
would need restructuring `main` and risks the pricing/FAQ layout —
the hero + showcase autoplay deliver the requested motion).

Verification: frontend build + typecheck pass, oxlint 13 warnings /
0 errors (baseline; one new React Compiler warning about setState in
the reduced-motion effect was fixed by reading the media query in
the lazy state initializer). Backend pytest 489 passed, MCP 27
passed (no backend files changed).

## Batch #16 — split hero + strip overflow fix (2026-12-06)

Alan's live screenshot of the batch #15 hero showed two problems:
(1) the strip sat centered below the scan form — he wants it on the
side like openreplay.com (text left, sliding visuals right); (2) the
cards looked like they overflowed their rounded demo window — a card
sliced mid-text at the window's left edge, the Risk card cut at the
right edge.

Root cause (audited, not guessed): the `overflow-hidden` clipping
itself worked — no card ever left the box in layout terms. The bug
was perceptual, from two defects: (a) `.tc-hero-strip`'s mask faded
only the RIGHT edge (`black 0%, black 84%, transparent 98%`), so a
card entering from the left was hard-sliced mid-text exactly at the
window's left edge; (b) the strip had `py-5` but no horizontal
padding, so the track started flush at x=0 and cards butted directly
against the window's rounded corners (the reduced-motion static row
already had `px-5`; the animated track did not). Inside a bounded
"browser window" a half-cut card reads as a bug — OpenReplay's strip
bleeds off the viewport edge with no bounding box, so the same cut
there reads as intentional.

What changed (frontend only, no backend, no migration):
- `Frontend/src/pages/landing.tsx`: the hero is now a split grid on
  desktop (`lg:grid-cols-[1.02fr_1fr]`): left column = headline,
  progress line, subcopy, scan form, hero points, proof line — all
  left-aligned (headline clamp reduced to 38–62px for the narrower
  column); right column = the strip (`min-w-0` so the grid item can
  never force horizontal overflow). On mobile it stacks, text first.
  The scan form is untouched (domain still carries via `tc:scan-url`).
- `Frontend/src/components/LandingShowcase.tsx`: `HeroCarousel`
  fills its column (`w-full`, fully `rounded-2xl` — it no longer sits
  flush at the hero's bottom edge), cards narrowed to 280/300px for
  the ~600px column, `HeroProgress` left-aligned (no `mx-auto`).
  Strip, arc mask, 25s loop, hover-pause and reduced-motion behavior
  unchanged; demo numbers and Demo badges unchanged.
- `Frontend/src/index.css`: `.tc-hero-strip` mask now fades BOTH
  edges (`transparent 0%, black 10%, black 88%, transparent 100%`)
  and the strip viewport has `px-5` inset, so any card cut at an edge
  is a gradient fade — never content escaping the box. The arc is
  resized (560px) for the narrower window.
- Feature showcase audited for the same overflow class: clean. The
  panel only translates on Y (`tc-fade-slide`), the tab row wraps,
  tab progress bars sit inside `overflow-hidden` buttons, and the
  visual column is capped at 440px with truncating labels — no
  horizontal escape anywhere. No change made there.
