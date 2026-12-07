# Batch #26.3 — Quên mật khẩu + sửa cookie đăng nhập (gộp 26.2)

## Lưu ý khi giải nén

Batch này **gộp cả batch #26.2** (sửa cookie SameSite, đã gửi lúc
00:02 nhưng Alan chưa push) **và tính năng quên mật khẩu mới**.
Chỉ giải nén batch này, **bỏ qua zip 26.2 cũ** — mọi file của 26.2
đều nằm trong zip này rồi, không cần push hai lần.

## 1. Quên mật khẩu (tính năng mới, Alan yêu cầu 2026-12-08 00:02)

Người dùng quên mật khẩu thì bấm **“Quên mật khẩu?”** ngay dưới ô
mật khẩu ở trang đăng nhập.

Luồng hoạt động:

1. Trang `/forgot-password`: nhập email → bấm gửi. Hệ thống luôn
   trả về cùng một thông báo “đã gửi email” dù email đó có tồn tại
   hay không — để kẻ xấu không dò được địa chỉ nào đã đăng ký.
2. Nếu email đó có tài khoản đăng nhập bằng mật khẩu, hệ thống gửi
   một email đặt lại mật khẩu (qua Mailjet, như email xác minh).
   Tài khoản chỉ đăng nhập bằng Google thì không gửi (vì không có
   mật khẩu để đặt lại).
3. Email chứa đường dẫn `/reset-password?token=...`, **hết hạn sau
   1 giờ, chỉ dùng được một lần**. Trong email chỉ có link, không
   có mật khẩu.
4. Trang `/reset-password`: nhập mật khẩu mới (tối thiểu 8 ký tự)
   và nhập lại để xác nhận → xong thì về trang đăng nhập, đăng nhập
   bằng mật khẩu mới.
5. Đặt lại mật khẩu xong thì **mọi phiên đăng nhập cũ đều bị thu
   hồi** (không gia hạn được nữa) — giống như bấm “Đăng xuất mọi
   nơi”. Lưu ý: token đăng nhập đang cầm trên tay vẫn dùng được tối
   đa 15 phút rồi hết hạn, giống hệt nút logout-all có sẵn.

Bảo mật: chỉ mã băm (SHA-256) của token được lưu trong database,
token gốc không lưu ở đâu; token hết hạn hoặc đã dùng rồi thì báo
lỗi 400.

## 2. Sửa cookie đăng nhập (từ batch #26.2)

Lỗi gặp live 2026-12-07 23:44: đăng nhập trả 200 nhưng `/me` và
`/refresh` trả 401, user bị đẩy về lại trang login. Nguyên nhân:
cookie auth dùng `SameSite=Lax`, trình duyệt không gửi cookie `Lax`
theo lệnh gọi API khi frontend (`vercel.app`) và backend
(`onrender.com`) khác site. Ở local không lộ vì cùng `localhost`.

Cách sửa: ở prod (`ENV=prod`) cookie dùng `SameSite=None; Secure`;
ở dev giữ `SameSite=Lax`. Lúc đăng xuất cũng xóa cookie đúng thuộc
tính cũ, không thì cookie `Secure` không xóa được.

## Thay đổi trong batch này

- `Backend/app/api/v1/auth.py` (2 endpoint quên/đặt lại mật khẩu
  + sửa cookie 26.2)
- `Backend/app/schemas/auth.py` (schema 2 endpoint mới)
- `Backend/app/services/auth_service.py` (tạo + dùng token đặt lại
  mật khẩu, thu hồi phiên cũ)
- `Backend/app/services/email_service.py` (gửi email đặt lại mật
  khẩu, đường dẫn `/reset-password?token=...`)
- `Backend/app/models/identity.py` (model `PasswordReset`)
- `Backend/alembic/versions/0022_password_resets.py` (migration mới:
  tạo bảng `password_resets`; Render chạy `alembic upgrade head`
  khi deploy nên không cần làm gì thêm)
- `Backend/app/templates/email/reset_password.vi.txt`
  + `reset_password.en.txt` (mẫu email VI/EN)
- `Backend/tests/test_auth_password_reset.py` (mới, 9 test)
- `Backend/tests/test_auth_cookies_cross_site.py` (từ 26.2, 6 test)
- `Frontend/src/lib/api.ts` (2 hàm API mới + comment cookie)
- `Frontend/src/lib/i18n.tsx` (chuỗi VI/EN cho 2 trang mới)
- `Frontend/src/pages/auth.tsx` (link “Quên mật khẩu?” ở trang
  login + 2 trang Forgot/Reset Password)
- `Frontend/src/App.tsx` (route `/forgot-password`,
  `/reset-password`)

## Kiểm chứng (chạy local, 2026-12-08)

- Test quên mật khẩu mới: **9 passed** (gửi email đúng tài khoản;
  email lạ / tài khoản Google-only thì vẫn 200 nhưng không gửi
  mail; token đúng thì đổi được mật khẩu; token dùng lại, hết hạn,
  sai token đều 400; mật khẩu ngắn 422; phiên cũ không gia hạn
  được nữa).
- Test cookie 26.2 + test auth cũ: **20 passed** (tổng nhóm auth
  chạy cùng lúc: 29 passed).
- pytest toàn bộ: **670 passed, 4 failed** trong 9 phút 33 giây.
  4 lỗi là các lỗi đã biết do file `.env` thật còn trong bản copy
  (các test cấu hình SePay/bảo mật), **không phải lỗi code**: khi
  tạm dời `.env` đi, cả 4 test đó cùng 9 test quên mật khẩu mới và
  6 test cookie đều pass — **19/19**. File `.env` đã được khôi phục.
- Ruff check + format: pass.
- Frontend `npm run build` (tsc + vite): pass.
- Migration 0022 kiểm chứng riêng trên SQLite mới: upgrade
  0021→0022 tạo được bảng `password_resets`, head = 0022,
  downgrade về 0021 rồi upgrade lại đều được. Chưa kiểm chứng
  trên PostgreSQL thật (Render sẽ chạy khi deploy).

KHÔNG kiểm chứng live: email đặt lại mật khẩu thật và đăng nhập
sau khi deploy — cần Alan test trên bản deploy.

Hạn chế đã biết: chưa có giới hạn số lần gửi email đặt lại mật khẩu
(rate limiting) — đây là việc còn tồn đọng chung của cả hệ thống,
sẽ làm riêng khi tới mục rate limiting trong README.

## Alan cần làm (theo thứ tự)

1. **Giải nén batch #26.3 này đè lên `trustcheckout-git2`**
   (bỏ qua zip 26.2 cũ), commit + push như mọi lần. Zip này không
   chứa `.env`.
2. Đợi Render deploy lại xong (khoảng 2 phút, báo **Live**) —
   migration 0022 chạy tự động trong lúc deploy.
3. **Đăng nhập lại** trên https://trust-checkout.vercel.app bằng
   `enteinmark@gmail.com` — phải vào được dashboard, không còn bị
   đẩy về trang login nữa. Nếu vẫn lỗi: mở DevTools (F12) → tab
   Network → bấm Đăng nhập lại → chụp dòng `login`, `me`, `refresh`
   gửi cho Muse.
4. **Test quên mật khẩu**: ở trang đăng nhập bấm “Quên mật khẩu?”,
   nhập `enteinmark@gmail.com` → kiểm tra hộp thư (cả Spam) →
   bấm link trong email → đặt mật khẩu mới → đăng nhập lại bằng
   mật khẩu mới phải được.
5. Sau đó việc còn lại của bản demo: checklist cuối trong
   `docs/deploy/DEMO_FREE.md` (giá landing, CSV import, TRS, mua
   thử SePay) và tài khoản `anhhtuan116@gmail.com` vẫn cần bấm
   **Gửi lại email xác minh** để nhận email mới qua Mailjet.
