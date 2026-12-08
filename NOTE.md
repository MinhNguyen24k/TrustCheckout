# Batch 26.19 — Bỏ nhãn "Demo — illustrative data"

- Bỏ badge "Demo — dữ liệu minh họa" / "Demo — illustrative data" khỏi mọi thẻ giới thiệu trên landing (hero + showcase tính năng) và panel đăng nhập/đăng ký.
- Tiêu đề panel hero đổi từ "TrustCheckout Demo" thành "TrustCheckout".
- File sửa: Frontend/src/components/LandingShowcase.tsx, Frontend/src/lib/landingCopy.ts, Frontend/src/pages/auth.tsx.
- Kiểm chứng: tsc + vite build pass, oxlint 0 errors (1 warning cũ ở ResetPasswordPage, không liên quan). Chưa kiểm tra trực tiếp trên trình duyệt.
- Cách áp: giải nén đè lên trustcheckout-git2, git add -A, commit, push. Vercel tự deploy lại.
