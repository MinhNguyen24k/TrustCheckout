# Landing template — porting record

Source: `index.html` in this folder (single-file static landing page Alan
uploaded 2026-12-03, Swetrix-style layout, Be Vietnam Pro, dark navy hero +
teal accent, VI/EN + light/dark). The file is kept here as the design
reference; the React app does NOT embed it — the design and copy were
ported into `Frontend/src` (see below).

## What was ported (2026-12-03)

- **Design tokens** → `Frontend/src/index.css`: navy `#081426`, teal
  `#0e7c66`, light bg `#f7f8f7`, dark bg `#0a141f`, radius 14px, Be Vietnam
  Pro / JetBrains Mono (loaded in `Frontend/index.html`). Applied app-wide
  via the Tailwind theme, so the authenticated pages share the landing's
  visual language in both themes.
- **Landing page** → `Frontend/src/pages/landing.tsx` (copy in
  `Frontend/src/lib/landingCopy.ts`, VI + EN): dark hero with nav, scan
  form, demo dashboard preview, Website Audit features, Dark Pattern &
  Journey, 3-step how-it-works, platforms grid, pricing, why, FAQ
  accordion, CTA band, footer. The hero scan form is real: a valid domain
  is carried through register (sessionStorage `tc:scan-url`) and prefills
  the add-website form on the Websites page.
- **Auth pages** → `Frontend/src/pages/auth.tsx`: two-column layout with
  the dark navy side panel (features, mini demo dashboard, quote). All
  real logic untouched (register/login, Google, email verification);
  added a password visibility toggle. Google button also added to the
  register page (same real `/auth/google` flow as login).
- **Pricing** renders the REAL plans from `GET /billing/plans` (price,
  limits, features, Sample badge) when the visitor is logged in.

## What was deliberately NOT ported (and why)

- **Template's demo dashboard / onboarding wizard / demo chatbot** — the
  real app already has these as wired pages (`/app/*`) and real chatbots
  (`components/chat.tsx`). The template versions are static demos; only
  the hero *preview* of the dashboard was ported, visibly labelled
  "Demo — dữ liệu minh họa".
- **Template prices (Starter 490.000₫, Growth 990.000₫), scan-count price
  slider and yearly −17% toggle** — invented numbers: real plans are
  299.000₫ / 799.000₫ / 2.990.000₫ with fixed monthly prices; no
  usage-based pricing or yearly billing exists.
- **VNPay / MoMo / ZaloPay mentions** — removed 2026-12-03, SePay-only.
  Pricing note and FAQ answer 6 rewritten for the SePay bank-transfer
  flow (transfer instructions, payment code, webhook activation).
- **Github social button, "check password leak" checkbox, terms
  checkbox, "forgot password" link, Zalo support button/phone** — no
  real backend behind them (no Github OAuth, no terms pages, no
  password-reset endpoint); adding them would be dead buttons.
- **Theme "auto" mode** — the template offers Sáng / Tối / Tự động; the
  app keeps its existing light/dark toggle (initial value already follows
  the OS preference).
- **Demo numbers in the preview/float cards** (TRS 78, 48 pages, funnel
  100/46/28/19, …) — kept as labelled demo visuals only ("Demo — dữ
  liệu minh họa"), never presented as the visitor's real data.

## Known gap (needs a backend change, not done here)

`/billing/plans` requires a verified login, so anonymous landing visitors
see tier names with "Đăng nhập để xem giá" instead of real prices. To
show real prices on the public landing page, add a public read-only
plans endpoint (plans are public marketing data) — a small backend
change for a later step. Prices are never hardcoded on the landing page.
