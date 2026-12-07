# Batch #26.1 — Email qua Mailjet API (thay thế batch #26)

## ⚠️ Batch này THAY THẾ batch #26 — chỉ giải nén batch này

Batch #26 (Brevo) chưa được push lên GitHub, nên batch này chứa
**toàn bộ** thay đổi của batch #26 cộng thêm Mailjet. **Đừng giải
nén batch #26 nữa** — chỉ giải nén batch #26.1 này đè lên
`trustcheckout-git2` rồi commit + push một lần.

## Vấn đề

1. Gmail SMTP không gửi được từ Render Free (gói Free chặn cổng
   SMTP 25/465/587 → `[Errno 101] Network is unreachable`).
2. Brevo (batch #26) cũng không dùng được: Brevo bắt xác minh số
   điện thoại mới cho tạo API key, và Alan không nhận được mã nào
   qua SMS hay cuộc gọi dù thử nhiều lần và đợi ~20 phút (khả năng
   Brevo khóa tạm sau nhiều lần gửi, hoặc nhà mạng chặn tin nhắn).
3. Resend không phải phương án thay thế: gói miễn phí của Resend
   chỉ gửi được tới đúng email đăng ký tài khoản Resend khi chưa
   có domain riêng đã xác minh — mà mình chưa có domain.

## Cách sửa

Gửi email qua **API của Mailjet** (Send API v3.1,
`POST https://api.mailjet.com/v3.1/send`) chạy trên HTTPS (cổng
443, Render không chặn). Mailjet miễn phí 6.000 email/tháng, tối
đa 200/ngày, không cần thẻ; đăng ký chỉ cần xác minh email, không
cần xác minh điện thoại; địa chỉ Gmail được xác minh làm sender
bằng link xác nhận trong hộp thư, không cần domain riêng.

Thứ tự ưu tiên trong code: Brevo (nếu có key) → Mailjet (nếu có
cặp key) → SMTP (chỉ còn là fallback cho chạy local).

## Thay đổi trong batch này (so với code trước batch #26)

- `Backend/app/core/config.py` — thêm `BREVO_API_KEY`,
  `BREVO_SENDER_EMAIL`, `MAILJET_API_KEY`, `MAILJET_SECRET_KEY`,
  `MAILJET_SENDER_EMAIL` (trống = dùng `SMTP_FROM`);
  `email_configured()` đúng khi có sender + một transport (Brevo
  key, cặp key Mailjet, hoặc SMTP host).
- `Backend/app/services/email_service.py` — thêm `_send_via_brevo()`
  (chỉ gửi `textContent`) và `_send_via_mailjet()` (Basic auth
  key:secret, chỉ gửi `TextPart`); Mailjet trả HTTP 200 kể cả khi
  message lỗi nên code kiểm tra thêm `Status` từng message và coi
  `Status: "error"` là gửi lỗi (ghi vào `email_log` + log).
- `Backend/app/services/auth_service.py` + `Backend/app/api/v1/auth.py`
  + `Backend/app/schemas/auth.py` — thêm `POST /api/v1/auth/resend-verification`
  (body `{"email": ...}`): cấp token mới và gửi lại email xác minh
  cho tài khoản chưa xác minh. Luôn trả 200 với cùng một thông điệp,
  kể cả khi không có tài khoản nào — không lộ địa chỉ email có đăng
  ký hay không.
- `Frontend/src/lib/api.ts`, `Frontend/src/lib/i18n.tsx`,
  `Frontend/src/pages/auth.tsx` — màn hình sau khi đăng ký có nút
  "Gửi lại email xác minh" (VI/EN).
- `render.yaml` — thêm `MAILJET_API_KEY`, `MAILJET_SECRET_KEY`,
  `MAILJET_SENDER_EMAIL` (`sync: false`); Brevo giữ lại làm phương
  án dự phòng.
- `.env.example` — thêm mục email (Brevo + Mailjet + SMTP).
- `docs/deploy/DEMO_FREE.md` — mục 6 viết lại theo Mailjet, bảng tài
  khoản ở mục 0 đổi Brevo → Mailjet.
- `Backend/tests/test_email_brevo.py` (mới, 10 test) và
  `Backend/tests/test_email_mailjet.py` (mới, 8 test) — ma trận
  `email_configured()`, đăng ký qua từng provider (không chạm
  transport khác), provider lỗi vẫn đăng ký được, sender fallback,
  resend (gửi token mới / đã xác minh thì không gửi / email lạ thì
  không gửi / email sai định dạng 422), thứ tự ưu tiên Brevo >
  Mailjet, Mailjet `Status: "error"` được tính là lỗi, log
  SENT/FAILED ở tầng service.

## Kiểm chứng (chạy local, 2026-12-07)

- pytest toàn bộ: **655 passed, 4 failed** trong 9 phút 37 giây.
  4 lỗi là các lỗi đã biết do file `.env` thật còn trong bản copy
  (các test cấu hình SePay/bảo mật), **không phải lỗi code**: khi
  tạm dời `.env` đi, cả 4 test đó cùng 19 test email (9 Mailjet +
  10 Brevo) đều pass — **23/23**. File `.env` đã được khôi phục.
- Ruff check + format: pass (139 files).
- Frontend `npm run build` (tsc + vite): pass.

KHÔNG kiểm chứng live: chưa có tài khoản Mailjet thật nên chưa gọi
API Mailjet thật lần nào; chưa chạy thử trên Render.

## Alan cần làm (theo thứ tự)

1. **Tạo tài khoản Mailjet miễn phí** tại https://www.mailjet.com
   (đăng ký bằng Gmail của bạn, chỉ cần xác minh email).
2. **Xác minh địa chỉ gửi:** trong Mailjet vào **Account Settings →
   Senders & Domains** → **Add a sender address**, nhập Gmail của
   bạn → mở hộp thư Gmail, bấm link xác nhận Mailjet gửi tới.
3. **Lấy API key:** trong Mailjet vào **Account Settings → REST API
   → API Key Management** → copy **API key** và **Secret key**
   (secret chỉ hiện một lần).
   Đây là bí mật — chỉ nhập lên Render, **không gửi vào chat**.
4. **Giải nén batch #26.1 này đè lên `trustcheckout-git2`** (giữ
   nguyên `.env` local, không copy `.env` trong zip — zip này
   không chứa `.env`), rồi commit + push như mọi lần.
   (Bỏ qua file zip batch #26 đã nhận trước đó.)
5. **Trên Render** → service `trustcheckout-api` → tab **Environment**
   → thêm hai biến `MAILJET_API_KEY` và `MAILJET_SECRET_KEY` vừa
   copy (và `MAILJET_SENDER_EMAIL` = Gmail đã xác minh, để trống
   cũng được vì đã có `SMTP_FROM`). Lưu lại — Render tự deploy lại.
6. **Kiểm chứng:**
   - Đăng ký một tài khoản mới trên https://trust-checkout.vercel.app
     → email xác minh phải tới trong vòng ~1 phút (kiểm tra cả Spam).
   - Tài khoản `anhhtuan116@gmail.com` đã tạo từ trước (chưa xác minh):
     đăng ký lại sẽ báo trùng email — thay vào đó bấm **Gửi lại email
     xác minh** trên màn hình sau khi đăng ký; email mới phải tới,
     bấm link trong email là đăng nhập được.
7. Sau khi email chạy, việc còn lại của bản demo: checklist cuối trong
   `docs/deploy/DEMO_FREE.md` (giá landing, CSV import, TRS, mua thử
   SePay).
