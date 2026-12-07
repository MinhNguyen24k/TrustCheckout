# TrustCheckout — Frontend (real app)

React 19 + TypeScript + Vite + Tailwind CSS 4, with shadcn-style UI
components, wired to the real TrustCheckout `/api/v1` backend. See
`../docs/frontend/DECISIONS.md` for the stack and wire-shape decisions,
and the root `README.md` ("Frontend" section) for what is wired vs
labelled not-implemented.

## Design

Landing + auth pages follow the template in
`../docs/landing-template-source/` (Swetrix-style, Be Vietnam Pro, dark
navy hero + teal accent) — tokens live in `src/index.css`, copy in
`src/lib/landingCopy.ts`. The template's demo dashboard/onboarding were
NOT ported (the real `/app/*` pages and chatbots already exist); the
hero dashboard preview is labelled "Demo — dữ liệu minh họa". Pricing
renders real plans from `GET /billing/plans` when logged in; anonymous
visitors see "Đăng nhập để xem giá" (the endpoint needs auth — a public
plans endpoint is the known gap, see
`../docs/landing-template-source/PORTING.md`).

## Run

```bash
npm install
npm run dev      # serves on http://localhost:5173
```

The backend must run on `http://localhost:8000` (or set `VITE_API_URL`
in `.env`, see `.env.example`). The backend's default `CORS_ORIGINS`
allow `http://localhost:5173` — running the frontend on any other origin
needs `CORS_ORIGINS` updated on the backend. `npm run preview` uses
the same port (5173) for the same reason.

## Build / typecheck / lint

```bash
npm run build      # tsc -b + vite build — must pass
npm run typecheck  # tsc -b — must pass
npm run lint       # oxlint
```

## Environment

| Variable | Default | Notes |
| --- | --- | --- |
| `VITE_API_URL` | `http://localhost:8000` | Backend base URL (no trailing slash). The app calls `${VITE_API_URL}/api/v1`. |
| `VITE_GOOGLE_CLIENT_ID` | *(blank)* | Google OAuth client ID for the real `/auth/google` flow. Leave blank and the Google button shows as unavailable — never a fake Google login. |

## What it covers

The same 12 sections as the prototype — Overview, Website Management,
Website Audit, Dark Pattern Detection, Data Management, Customer
Journey, Process Mining, Risk Assessment, Recommendations, Reports,
Pricing & Billing, Settings — every one wired to the real backend
endpoints. VI/EN language switch and light/dark theme work across the
whole app (persisted in `localStorage`).

Auth is real register/login against `/auth/*` (JWT HttpOnly cookie,
`withCredentials`). The SePay checkout flow creates a real order and
returns bank transfer instructions (bank, account, amount, payment
code, VietQR); a subscription activates only after the server-to-server
webhook is verified.

No fake KPIs, no dead buttons, no invented data. Empty states say what
is empty; a `null` TRS renders as "—" with an honest note. Chatbots,
API keys and recurring billing are labelled Not implemented / Planned
in the UI, never rendered as working. PDF report export is implemented
(`format=pdf`, real reportlab file) and its button downloads the file.
