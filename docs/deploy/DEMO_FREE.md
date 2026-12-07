# Deploy bản demo miễn phí — Vercel (frontend) + Render (backend + Postgres)

> Bản demo chạy thật 100% miễn phí, không cần thẻ. Frontend lên Vercel
> (không bao giờ ngủ), backend + database Postgres lên Render (gói free).
> Đọc hết một lượt trước khi làm, vì thứ tự các bước có ý nghĩa: phải
> deploy backend trên Render TRƯỚC, rồi mới deploy frontend trên Vercel
> (frontend cần biết URL của backend lúc build).

## Kiến trúc

```
Người dùng
   │  https://<tên-app>.vercel.app
   ▼
Vercel (free) — Frontend React (file tĩnh, không ngủ)
   │  VITE_API_URL = https://trustcheckout-api.onrender.com
   ▼
Render (free) — Backend FastAPI, 1 service duy nhất
   │  DATABASE_URL (Render tự nối từ Postgres)
   ▼
Render (free) — PostgreSQL
   ▲
UptimeRobot (free) — ping /health mỗi 5 phút để backend không ngủ
   ▲
SePay webhook ──► https://trustcheckout-api.onrender.com/api/v1/billing/sepay/webhook
```

## 0. Tài khoản cần chuẩn bị (đều miễn phí, không cần thẻ)

| Tài khoản | Dùng để làm gì | Đăng ký ở đâu |
| --- | --- | --- |
| GitHub | Chứa code (repo **private**). Render và Vercel đều deploy từ repo Git, không nhận file zip. | github.com |
| Render | Backend FastAPI + database Postgres | render.com (đăng nhập bằng GitHub cho nhanh) |
| Vercel | Frontend React | vercel.com (đăng nhập bằng GitHub cho nhanh) |
| UptimeRobot | Ping giữ backend không ngủ | uptimerobot.com |
| Gmail (đã có) | Gửi email xác minh tài khoản (bắt buộc, xem bước 6) | — |

## 1. Đưa code lên repo GitHub private

Làm trên máy của bạn, trong thư mục project `trustcheckout-phase1`:

```bash
git init
git add .
git status        # KIỂM TRA: không được có .env trong danh sách
                  # (.gitignore đã chặn .env, Frontend/.env, storage/,
                  # node_modules/, dist/ — nếu thấy .env thì DỪNG LẠI)
git commit -m "TrustCheckout — SePay only, deploy demo free"
```

Tạo repo **Private** trên GitHub (tên gợi ý: `trustcheckout`), rồi:

```bash
git remote add origin https://github.com/<tên-tài-khoản>/trustcheckout.git
git branch -M main
git push -u origin main
```

> ⚠️ Không bao giờ chạy `git add -f .env` và không bao giờ paste khóa
> bí mật (SECRET_KEY, SEPAY_WEBHOOK_SECRET, mật khẩu Gmail) vào chat,
> file, hay commit. Mọi bí mật chỉ nhập trên dashboard của Render
> (bước 2), Render giữ và không hiện lại.

## 2. Deploy backend + database lên Render

1. Vào [dashboard.render.com](https://dashboard.render.com) → **New → Blueprint** → chọn repo `trustcheckout`.
2. Render đọc file `render.yaml` ở gốc repo và hiện danh sách biến cần
   nhập (những biến `sync: false`). Điền như sau:

   | Biến | Điền gì |
   | --- | --- |
   | `SECRET_KEY` | Bấm **Generate** — Render tự sinh một chuỗi ngẫu nhiên và giữ nó. Đây là khóa ký JWT, chỉ backend đọc, bạn không cần nhớ giá trị. |
   | `CORS_ORIGINS` | Tạm thời để `["http://localhost:5173"]`. Sau bước 3 sẽ sửa thành URL Vercel thật. |
   | `FRONTEND_BASE_URL` | Tạm thời để `http://localhost:5173`. Sau bước 3 sẽ sửa thành URL Vercel thật. |
   | `SEPAY_WEBHOOK_SECRET` | Secret Key của webhook đã tạo trong dashboard SePay (Test mode). **Phải trùng khớp tuyệt đối** — sai một ký tự là mọi webhook bị từ chối (mã 97). |
   | `SEPAY_BANK_CODE` | Mã BIN ngân hàng, ví dụ `970418` (BIDV). |
   | `SEPAY_BANK_NAME` | `BIDV` |
   | `SEPAY_ACCOUNT_NUMBER` | Số tài khoản nhận tiền (Test mode: tài khoản test đã tạo ở SePay). |
   | `SEPAY_ACCOUNT_HOLDER` | Tên chủ tài khoản, ví dụ `PHAM DUC F`. |
   | `SMTP_USERNAME` | Địa chỉ Gmail của bạn (xem bước 6). |
   | `SMTP_PASSWORD` | Mật khẩu ứng dụng Gmail 16 ký tự (xem bước 6). |
   | `SMTP_FROM` | Cùng địa chỉ Gmail trên. |
   | `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | **Để trống** — đăng nhập Google đang ở trạng thái Not implemented. |

   Các biến còn lại Render tự điền: `DATABASE_URL` (tự nối từ database
   Postgres mới tạo), `PYTHON_VERSION=3.12`, `ENV=prod`,
   `EMAIL_ENABLED=true`, `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`.
3. Bấm **Apply**. Render tạo database Postgres + web service
   `trustcheckout-api`, cài đặt (`pip install -e .`), chạy migration
   (`alembic upgrade head`) rồi mới cho service lên sóng. Lần deploy
   đầu mất vài phút, cứ để chạy.
4. Khi xong, backend có địa chỉ dạng:

   ```
   https://trustcheckout-api.onrender.com
   ```

   Kiểm tra ngay: mở `https://trustcheckout-api.onrender.com/health`
   trên trình duyệt — phải trả về `200` (dạng `{"status": "ok", ...}`).
   Nếu lỗi, xem log trong tab **Logs** của service trên Render.

> 📅 **Ghi lại ngày tạo database.** Database Postgres miễn phí của Render
> **bị xóa sau 90 ngày** kể từ ngày tạo, kèm toàn bộ dữ liệu. Với đồ án
> thì chỉ cần tạo database trong vòng 90 ngày trước buổi bảo vệ là đủ;
> nếu cần giữ dữ liệu lâu hơn thì xuất backup trước hạn.

## 3. Deploy frontend lên Vercel

1. Vào [vercel.com](https://vercel.com) → **Add New → Project** → chọn
   repo `trustcheckout` (Import).
2. Cài đặt project:
   - **Framework Preset:** Vite (Vercel tự nhận diện).
   - **Root Directory:** `Frontend` (bấm Edit và chọn thư mục `Frontend` —
     bắt buộc, vì repo chứa cả backend).
   - **Build Command / Output Directory:** để mặc định
     (`npm run build` / `dist`).
3. Mục **Environment Variables**, thêm một biến duy nhất:

   | Biến | Giá trị |
   | --- | --- |
   | `VITE_API_URL` | `https://trustcheckout-api.onrender.com` (URL backend ở bước 2, **không** có `/` ở cuối, **không** có `/api/v1` — code tự thêm `/api/v1`) |

   > ⚠️ `VITE_API_URL` là biến **lúc build** (build-time): nó được "nướng"
   > vào file JS khi build. Nếu sau này đổi URL backend thì phải bấm
   > **Redeploy** trên Vercel để build lại.
4. Bấm **Deploy**. Khi xong, frontend có địa chỉ dạng:

   ```
   https://trustcheckout.vercel.app
   ```

   (tên có thể khác tùy Vercel gợi ý — dùng đúng URL Vercel cấp cho bạn
   ở các bước sau).

## 4. Nối CORS: cho backend chấp nhận frontend Vercel

1. Quay lại Render → service `trustcheckout-api` → tab **Environment**.
2. Sửa hai biến:
   - `CORS_ORIGINS` thành `["https://<tên-app>.vercel.app"]`
     (đúng URL Vercel ở bước 3, có `https://`, không có `/` ở cuối).
   - `FRONTEND_BASE_URL` thành `https://<tên-app>.vercel.app`.
3. Bấm **Save Changes** — Render tự deploy lại service (mất 1–2 phút).
   Trong lúc này trang Vercel sẽ báo lỗi kết nối, là bình thường.

## 5. UptimeRobot — giữ backend không ngủ

Service miễn phí của Render **ngủ sau 15 phút không có traffic**; lần
gọi đầu sau khi ngủ phải chờ 30–60 giây mới tỉnh. Cách giữ nó thức:

1. Vào [uptimerobot.com](https://uptimerobot.com) → đăng ký gói Free →
   **Add New Monitor**.
2. Điền:
   - **Monitor Type:** HTTP(s)
   - **Friendly Name:** `TrustCheckout API`
   - **URL:** `https://trustcheckout-api.onrender.com/health`
   - **Monitoring Interval:** 5 minutes (mặc định của gói Free)
   - **Alert Contacts:** email của bạn (để nhận báo khi service sập).
3. Bấm **Create Monitor**. Từ giờ cứ 5 phút UptimeRobot ping `/health`
   một lần nên backend không bao giờ ngủ.

## 6. Email xác minh — BẮT BUỘC, dùng Gmail SMTP

Trên bản demo, tài khoản mới **chỉ đăng nhập được sau khi bấm link xác
minh trong email**. Không có SMTP thì email không bao giờ tới và không
có cách nào khác để xác minh (đường tắt dev bị cấm khi `ENV=prod`).
Vì vậy phải cấu hình Gmail SMTP:

1. Vào [myaccount.google.com](https://myaccount.google.com) → **Bảo mật**
   → bật **Xác minh 2 bước** (2-Step Verification) cho tài khoản Gmail.
2. Vẫn trong mục Bảo mật → **Mật khẩu ứng dụng** (App passwords) →
   tạo một mật khẩu mới (đặt tên ví dụ `TrustCheckout Render`) →
   Google hiện một mật khẩu 16 ký tự (dạng `xxxx xxxx xxxx xxxx`).
   **Đây là bí mật** — chỉ nhập lên dashboard Render, không ghi vào
   file hay chat.
3. Trên Render → service `trustcheckout-api` → tab **Environment**,
   điền 3 biến đã để sẵn ở bước 2:
   - `SMTP_USERNAME` = địa chỉ Gmail của bạn.
   - `SMTP_PASSWORD` = mật khẩu ứng dụng 16 ký tự (nhập liền, bỏ dấu
     cách cũng được).
   - `SMTP_FROM` = cùng địa chỉ Gmail trên.
   - (`SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=587`,
     `EMAIL_ENABLED=true` đã có sẵn trong `render.yaml`.)
4. Lưu lại — Render tự deploy lại. Sau đó đăng ký thử một tài khoản
   mới trên trang Vercel: email xác minh phải tới hộp thư Gmail trong
   vòng 1 phút (kiểm tra cả mục Spam nếu không thấy).

## 7. Đổi webhook SePay sang URL Render

Webhook hiện tại trong dashboard SePay đang trỏ tới URL tunnel
cloudflared tạm (đổi mỗi lần chạy, máy tắt là mất). Đổi sang URL ổn
định của Render:

1. Vào [my.sepay.vn](https://my.sepay.vn), bật **Test mode** →
   **Tích hợp Webhook** → mở webhook đã tạo ("thanh toán").
2. Sửa **URL** thành:

   ```
   https://trustcheckout-api.onrender.com/api/v1/billing/sepay/webhook
   ```

   Giữ nguyên các cài đặt khác (Tiền vào, JSON, HMAC-SHA256, secret
   cũ — secret này phải trùng với `SEPAY_WEBHOOK_SECRET` trên Render).
3. Bấm lưu. SePay sẽ ping thử URL ngay lúc lưu — backend phải đang
   chạy (trả 2xx) thì mới lưu được.
4. Kiểm chứng đầu-cuối: trên trang Vercel, đăng nhập → Billing →
   mua gói Starter bằng SePay → trang chuyển khoản hiện thông tin
   BIDV/mã thanh toán → vào SePay **Mô phỏng giao dịch** chuyển đúng
   số tiền và mã đó → trang chuyển khoản phải chuyển sang "Đã thanh
   toán — gói đã được kích hoạt" và Billing hiện **Starter Active**.

## 8. Checklist kiểm chứng sau khi deploy xong

Làm lần lượt, tick khi xong:

- [ ] `https://trustcheckout-api.onrender.com/health` trả `200`.
- [ ] Mở trang Vercel: landing hiện đúng thiết kế mới, bấm qua VI/EN và
      sáng/tối đều bình thường.
- [ ] Bảng giá trên landing hiện **giá thật 4 gói** khi chưa đăng nhập
      (không còn dòng "Đăng nhập để xem giá").
- [ ] Đăng ký tài khoản mới → nhận email xác minh → bấm link → đăng
      nhập được.
- [ ] Tạo organization, thêm website, import file CSV demo
      (`Backend/tests/fixtures/demo_events.csv` — 10 case, 30 event) →
      funnel hiện `[10, 7, 5, 3, 2]`, tính TRS và tạo khuyến nghị được.
- [ ] Mua gói Starter bằng SePay (bước 7, mục 4) → gói Active.
- [ ] UptimeRobot hiện monitor màu xanh (Up).

## 9. Giới hạn của bản demo miễn phí — phải biết trước

| Giới hạn | Ảnh hưởng | Cách xử lý |
| --- | --- | --- |
| Backend ngủ sau 15 phút không có traffic | Lần gọi đầu chờ 30–60 giây | UptimeRobot ping mỗi 5 phút (bước 5) |
| Database Postgres miễn phí bị xóa sau 90 ngày | Mất toàn bộ dữ liệu sau 90 ngày | Ghi lại ngày tạo DB; tạo DB trong vòng 90 ngày trước buổi bảo vệ |
| Chỉ 1 service (750 giờ/tháng) — **không có worker** | Audit chạy **inline** trong request thay vì chạy nền | Audit website demo **TRƯỚC** buổi bảo vệ, đừng crawl site lớn ngay trước mặt hội đồng |
| Không có Redis | Như trên (audit inline là đường lui có sẵn trong code) | Không cần làm gì |
| Không có ổ cứng bền (persistent disk) | File CSV upload và snapshot audit **mất khi redeploy/restart** | Sau mỗi lần redeploy thì import lại CSV demo |
| RAM 512 MB | Đủ cho demo; không chạy được MCP server | MCP không nằm trong bản demo |
| Không có worker/MCP | Hai tính năng đó không chạy trên bản demo | Demo trên máy local nếu cần trình bày MCP |

## 10. Rollback — deploy lỗi thì quay lại bản cũ

- **Cách 1 (nhanh nhất):** Render dashboard → service
  `trustcheckout-api` → tab **Deploys** → chọn bản deploy cũ còn tốt →
  **Redeploy**. Database không bị đụng tới.
- **Cách 2:** `git revert` commit lỗi trên máy → `git push` → Render
  tự deploy lại (Blueprint bật auto-deploy theo mặc định).

Lưu ý: `startCommand` chạy `alembic upgrade head` trước khi mở cổng mỗi lần service khởi động (gói free không hỗ trợ `preDeployCommand`), nên migration chỉ đi lên. Nếu bản lỗi đã chạy migration mới thì rollback
code không tự rollback database — với bản demo thì tạo lại database mới
từ Blueprint là cách sạch nhất.

## 11. Checklist ngày demo / bảo vệ

- [ ] Mở trang Vercel **trước giờ demo 2 phút**, bấm qua một vòng
      (landing → đăng nhập → overview) để backend tỉnh hẳn.
- [ ] Kiểm tra UptimeRobot đang xanh.
- [ ] Đăng nhập sẵn bằng tài khoản demo đã xác minh (đừng đăng ký tài
      khoản mới ngay trước mặt hội đồng).
- [ ] Website demo đã được audit **từ trước** (kết quả, findings, TRS,
      khuyến nghị đều có sẵn trong database).
- [ ] Gói SePay đã Active từ trước (mua và mô phỏng xong từ bước 7).
- [ ] Chuẩn bị sẵn file CSV demo (`Backend/tests/fixtures/demo_events.csv`)
      để import lại nếu cần.
- [ ] Phương án dự phòng nếu mất mạng: chạy local
      (`npm run dev` + `uvicorn`, xem README mục Quick start) và trình
      bày trên máy của bạn.
