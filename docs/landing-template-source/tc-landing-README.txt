TrustCheckout Landing — source code (exported 2026-12-03)
============================================================
Files:
- index.html  — the whole landing page (landing + signup/signin + onboarding + dashboard + chatbot), single file, no build step
- icon.webp   — favicon/logo image
- space.json  — artifact metadata
- AGENTS.md   — build notes for this artifact

How to run: open index.html directly in a browser (double-click), or serve it:
  python3 -m http.server 8000
then open http://localhost:8000/index.html

Notes:
- The page is a static demo: forms validate on the page only and do not create real accounts — it is not yet connected to the TrustCheckout backend.
- Defaults to Vietnamese, with VI/EN and light/dark switching.
- Content, VND prices and VNPay/MoMo/ZaloPay are TrustCheckout's own; layout modeled on Swetrix, no Swetrix logo/images/testimonials copied.
