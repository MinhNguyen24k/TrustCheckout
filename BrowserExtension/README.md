# TrustCheckout Browser Scan — Chrome extension

Scan the page you are viewing for dark patterns, using the same
rule engine as the server audit — but from your own browser.

## Why it exists

The server audit crawls with Playwright. Big platforms (Etsy,
Shopee, Lazada) detect the automated browser and block it, so the
audit collects 0 pages and finds nothing — even on a page that
plainly contains a pattern (e.g. an Etsy listing saying "Only 1
left"). Your own browser is a real browser with your own session,
so those sites do not block it. The extension sends the page you
are viewing to the same `POST /browser-scans` endpoint the app
form uses, and the same 10 rules run over it.

## Install (Chrome / Edge / Brave)

1. Open `chrome://extensions`.
2. Turn on **Developer mode** (top right).
3. Click **Load unpacked** and select this `BrowserExtension` folder.
4. The TrustCheckout icon appears in the toolbar. Pin it if you like.

## Use

1. The defaults already point at the free demo — API
   `https://trustcheckout-api.onrender.com`, app
   `https://trust-checkout.vercel.app` — so no setup is needed
   to scan against the deployed demo. For local development,
   start the backend (`uvicorn app.main:app --reload --port 8000
   --loop app.core.event_loop:windows_proactor_loop_factory`) and
   the frontend (`npm run dev`) as usual, then change the two
   URLs below to `http://localhost:8000` / `http://localhost:5173`.
2. Open the page you want to scan in a tab — e.g. an Etsy listing.
3. Click the extension icon. The popup shows the current tab's URL.
4. Check the **API base URL** (default
   `https://trustcheckout-api.onrender.com`) and the **App URL**
   (default `https://trust-checkout.vercel.app`). Change them if
   the backend/app run elsewhere (e.g. local dev); they are saved
   in the extension's storage.
5. If you are not logged in, the popup shows a login form. Log in
   once with your TrustCheckout email + password.
6. Pick the organization and the website the scan belongs to.
7. Click **Scan this page**. The popup lists the findings
   (rule, severity, confidence); **Open in app** jumps to the
   Findings page, where the same findings appear with a
   "Trình duyệt / Browser" badge. The scan also attaches a
   screenshot of the **visible part** of the page (what you
   see in the tab right now, not the full scrollable page),
   shown as a thumbnail in the finding detail in the app.

> After updating the extension files, reload the unpacked
> extension at `chrome://extensions` (the circular-arrow
> button on the TrustCheckout card) — Chrome does not pick
> up folder changes on its own. No new permission was added
> for the screenshot: the manifest's existing `activeTab` +
> host permissions already cover `chrome.tabs.captureVisibleTab`,
> and the capture runs on your Scan click.

## How auth works

- The access JWT lives in the HttpOnly `tc_access` cookie on the
  API origin. Page JavaScript cannot read HttpOnly cookies, but
  the extension's `cookies` API can — the popup reads the cookie
  and sends it as an `Authorization: Bearer` header.
- The token is kept in the popup's memory only. It is never
  written to storage, never logged, and never displayed.
- If there is no cookie, the login form POSTs to `/auth/login`
  with credentials included, so the session cookie lands on the
  API origin; the popup then reads it the same way.
- Fetches from the extension to a host in `host_permissions` are
  CORS-exempt, so no `chrome-extension://` origin is added to the
  backend's CORS list.

## What it sends (privacy)

Only when you click **Scan this page**, the extension sends the
current tab's URL, title and rendered HTML (`documentElement.
outerHTML`) to the API endpoint above, plus a screenshot of the
visible part of the tab (PNG, max 2 MB — a still image of what
you see right now, not the full page). Nothing is sent on page
load, nothing is sent in the background, and the extension never
reads any other tab. If the screenshot cannot be captured (for
example on a restricted page), the scan still runs — just
without the thumbnail.

## Honest limits

- **One page at a time.** The extension scans exactly the page
  you are viewing. It does not follow links or crawl a site —
  that is what the server audit is for.
- **The page must be open in your browser.** You need to be able
  to view the page yourself (including logging in to the site, if
  the page requires it).
- **No audit quota is used** — a browser scan creates no AuditJob.
  The flip side: it also produces no crawl report and no
  per-page evidence files; the stored submitted HTML — plus the
  visible-tab screenshot on extension scans (batch #20) — is
  the evidence.
- **Findings feed the same review flow** as audit findings
  (unreviewed → confirmed / dismissed / false positive), and they
  count toward the website's risk inputs the same way any real
  finding does — because they are real findings on a real page.
- **Anti-bot blocking is an arms race.** Today your real browser
  is not blocked. A site could still show you a captcha page, in
  which case the scan sees the captcha page, not the product —
  and the findings (or lack of them) say so honestly.
