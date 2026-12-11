# TrustCheckout batch 26.62–26.73 (gộp, push một lần)

Giải nén đè lên `trustcheckout-git2`, chạy `git status` và dừng nếu
thấy `.env` hoặc database, rồi commit/push một lần. Chưa push, chưa
deploy, chưa live-verified.

## 26.73 — Tổng quan Quản trị hiện lượt quét thật; Sức khỏe đúng nghĩa Redis

- Quản trị > Tổng quan: bỏ thẻ “Tác vụ kiểm toán: 0” (giao diện
  kiểm toán đầy đủ đang ẩn từ 26.72 nên thẻ này luôn bằng 0 cạnh
  88 phát hiện thật). Thẻ mới là “Lượt quét dark pattern đã hoàn
  thành” / “Completed dark-pattern scans”: đếm hàng
  `DetectionRun` trạng thái completed trên toàn hệ thống, mọi
  nguồn — extension/dán HTML, mã thu dữ liệu tự quét, và phát
  hiện từ audit nếu sau này mở lại kiểm toán đầy đủ. Lượt đang
  chạy/thất bại không tính. Backend/API/database audit và dữ liệu
  cũ giữ nguyên (`audit_jobs` vẫn còn trong API Tổng quan, chỉ UI
  không hiện). Thẻ thống kê giữ sẵn hai dòng cho nhãn nên nhãn dài
  không làm lệch hàng số.
- Quản trị > Sức khỏe & nhật ký: đây là trang vận hành kỹ thuật
  nên KHÔNG đưa lượt quét vào đây. Bỏ hẳn dòng số lượng trùng lặp
  (người dùng/tổ chức/website/tác vụ kiểm toán) ở cả API lẫn UI.
  Thẻ Sức khỏe chỉ còn: Trạng thái chung, API, Cơ sở dữ liệu,
  Redis / hàng đợi kiểm toán, Migration hiện tại, Thời điểm kiểm
  tra (backend gửi `checked_at`). Trạng thái bản địa hóa VI/EN —
  giao diện tiếng Việt không còn chữ degraded/ok/down/disabled,
  không còn “ok ok”. Lỗi kết nối thô chỉ hiện thành một dòng
  “Chi tiết kỹ thuật” nhỏ khi thành phần ĐÃ cấu hình thật sự mất
  kết nối.
- Redis đúng nghĩa, không giả vờ khỏe: Redis chỉ là hàng đợi RQ
  cho worker kiểm toán đầy đủ Playwright. `REDIS_URL` trống/không
  có = worker không bật trong môi trường này (“Không bật trong
  môi trường này”, không kéo trạng thái chung xuống Suy giảm khi
  API + cơ sở dữ liệu bình thường — đúng hình dạng demo Render:
  không Redis, không worker, không Chromium). Đã cấu hình và kết
  nối được = Bình thường. Đã cấu hình nhưng mất kết nối = Mất kết
  nối và toàn hệ thống Suy giảm. Cơ sở dữ liệu mất kết nối vẫn
  Suy giảm. Một quy tắc chung cho cả `/api/v1/health` công khai
  và health Quản trị, nên demo/UptimeRobot không còn bị báo suy
  giảm chỉ vì Redis chủ động không bật (`/health` liveness vốn đã
  luôn 200 khi tiến trình còn chạy).
- Cấu hình: dùng chính `REDIS_URL`, không thêm cờ môi trường mới.
  Mặc định trong code đổi từ `redis://localhost:6379/0` sang trống.
  Docker Compose vẫn tự đặt `redis://redis:6379/0` cho backend và
  worker; `.env.example` vẫn ghi giá trị localhost kèm chú thích
  để trống nghĩa là không bật worker. Audit dispatch thấy
  `REDIS_URL` trống thì chạy inline, không ping gì cả. Worker hàng
  đợi khởi động mà không có URL sẽ dừng với thông báo rõ phải đặt
  `REDIS_URL` (`--job-id` vẫn chạy một job trực tiếp không cần
  Redis).
- KHÔNG migration. Migration hiện tại vẫn `0030_enterprise_copy`.

### Kiểm chứng 26.73

- Backend: `test_health.py` + `test_config.py` 20 passed;
  `test_admin.py` 62 passed. Test mới: health công khai OK khi
  Redis disabled; `REDIS_URL` trống/khoảng trắng là disabled và
  không ping; Redis đã cấu hình ok/down; bảng quy tắc trạng thái
  chung; dispatch trống Redis không ping; health Quản trị không
  còn `counts`, có API + `checked_at`, Redis disabled không làm
  suy giảm, Redis đã cấu hình mất kết nối thì suy giảm; Tổng quan
  đếm đúng 4 lượt completed (browser x2 + tracking + audit),
  không tính running/failed, `audit_jobs` vẫn còn.
- Ruff các file backend/test đã sửa: passed. Frontend typecheck +
  build: passed. Oxlint `admin.tsx` + `types.ts`: 0 warnings,
  0 errors.
- Quét song ngữ hai bề mặt đã sửa (thẻ Tổng quan, thẻ Sức khỏe)
  VI/EN; màu badge dùng token success/warning/destructive/
  secondary có sẵn nên theo sáng/tối; lưới thẻ vẫn 1/2/4 cột theo
  bề rộng. CHƯA render trực quan trong trình duyệt thật, chưa
  live-verified.

### Alan làm tay cho 26.73

1. Giải nén zip này đè `C:\D_Disk\Thuongmaidientu\deploy\trustcheckout-git2`.
   Zip gộp 26.62–26.73: nếu Alan đã push 26.62–26.72 rồi,
   `git status` sẽ chỉ còn hiện khác biệt thật của 26.73 (và
   NOTE.md).
2. Trong thư mục đó chạy `git status`; dừng lại nếu thấy `.env`
   hoặc database. Không thấy thì `git add -A`, commit (ví dụ
   `git commit -m "Batch 26.73 admin scans and health"`), rồi
   `git push`.
3. Redis trên Render: nếu service `trustcheckout-api` KHÔNG có
   biến `REDIS_URL` thì không phải làm gì. Nếu có `REDIS_URL`
   trỏ về localhost thì xóa biến đó (hoặc để trống) — còn để
   localhost thì hệ thống hiểu là Redis đã cấu hình nhưng mất kết
   nối và vẫn báo Suy giảm, đúng như thiết kế.
4. Chờ Render + Vercel deploy xong. Không có migration mới;
   `alembic upgrade head` trong startCommand vẫn là no-op ở 0030.
5. Kiểm tra live: Quản trị > Tổng quan không còn thẻ Tác vụ kiểm
   toán, có thẻ Lượt quét dark pattern đã hoàn thành với số thật
   cạnh thẻ Phát hiện; Sức khỏe & nhật ký hiện Trạng thái Bình
   thường, API Đang hoạt động, Cơ sở dữ liệu Bình thường, Redis /
   hàng đợi kiểm toán Không bật trong môi trường này, Migration
   `0030_enterprise_copy`, Thời điểm kiểm tra vừa xong, không còn
   dòng số lượng và không còn chữ degraded/down/ConnectionError.
   Đổi sang tiếng Anh và chế độ tối kiểm tra lại hai thẻ; thu hẹp
   cửa sổ xem thẻ Tổng quan không vỡ bố cục.

## 26.72 — Ẩn Lịch sử audit trên trang Kiểm toán website

- Trang Kiểm toán website không còn khối “Lịch sử audit” và khối
  “Báo cáo audit” đầy đủ. Hiện không còn nút tạo audit đầy đủ trên
  trang này nên hai khối đó chỉ hiện số 0 với người dùng mới; ẩn
  chúng đi thay vì để một bảng trống gây nhầm.
- Giữ nguyên toàn bộ phần còn lại của trang: giải thích phương pháp
  dark pattern, chọn website, quét trang đang mở bằng extension
  Chrome / dán HTML, kết quả quét, Lịch sử quét trình duyệt và Báo
  cáo quét trình duyệt.
- Mô tả trang đổi theo (VI/EN): “Quét trang đang mở bằng extension
  Chrome hoặc dán HTML, rồi xem lịch sử quét trình duyệt và báo
  cáo.” / “Scan the open page with the Chrome extension or pasted
  HTML, then review browser scan history and reports.”
- Chỉ ẩn UI: backend, API, database và dữ liệu audit cũ KHÔNG đổi.
  `auditApi.create/list/report/cancel` trong `Frontend/src/lib/
  api.ts` vẫn còn nguyên để khôi phục lại sau này chỉ bằng UI.
  Các query/mutation/import chỉ phục vụ khối audit đầy đủ đã được
  dọn khỏi `audits.tsx` (kèm 29 chuỗi VI/EN chỉ dùng cho khối đó và
  helper `formatSize`); không đụng tới logic quét trình duyệt.
- Câu trả lời FAQ ở landing về vượt giới hạn lượt quét cũng đổi
  theo: “lịch sử audit” thành “lịch sử quét trình duyệt” (VI/EN),
  vì lịch sử audit đầy đủ không còn xem được trên trang Kiểm toán.
  Số đếm module “Audits” ở trang Tổng quan vẫn giữ nguyên; thẻ
  Tác vụ kiểm toán ở Quản trị được thay bằng lượt quét dark
  pattern đã hoàn thành ở 26.73.
- Chỉ Frontend, không migration.

## 26.71 — Thẻ giá ngắn gọn, trọng tâm, cốt lõi

- Thẻ giá không còn liệt kê lại 8 tính năng chung trên mọi gói.
  Mỗi thẻ chỉ còn giới hạn (số tổ chức, lượt quét trình duyệt/
  tháng) + dòng cốt lõi theo gói:
  - Free: kiểm toán website & phát hiện dark pattern; hành trình
    khách hàng.
  - Starter: mọi tính năng Free + khối Khai phá quy trình cao cấp.
  - Growth: mọi tính năng Starter + khối Khai phá quy trình cao cấp.
  - Enterprise: mọi tính năng Growth + hỗ trợ ưu tiên & giới hạn
    tùy chỉnh.
- Khối Cao cấp chỉ còn tiêu đề “Khai phá quy trình cao cấp” /
  “Premium process mining” và tối đa 3 dòng ngắn: thu thập tự
  động & cảnh báo bất thường; so sánh chuẩn – thực tế; tác động
  dark pattern & giải pháp. Không ghi trạng thái kích hoạt. Gói
  Free không hiện khối Cao cấp.
- Mô tả gói rút gọn: Starter “Cho shop nhỏ mới bắt đầu.”, Growth
  “Cho store đang phát triển.”, Enterprise “Cho doanh nghiệp
  lớn.” (VI/EN). Free giữ “Gói Free — dùng miễn phí.” / “Free
  plan.”
- Sửa lỗi hiển thị: dòng “Gói Free · không cần thẻ thanh toán”
  chỉ hiện một lần dưới lưới bảng giá ở landing, không lặp dưới
  từng thẻ; trang Gói trong app không có dòng này.
- Chỉ Frontend, không migration. Không đổi quyền lợi/giới hạn
  gói, không bịa tính năng.

## 26.70 — Thẻ giá ngắn hơn, bỏ chữ trạng thái Cao cấp

- Bỏ chữ “Đã kích hoạt / Chưa kích hoạt” trên thẻ giá; gói trả
  phí chỉ còn tiêu đề Cao cấp + 6 dòng ngắn, gói Free không hiện
  khối Cao cấp. Các bullet tính năng chung được bản địa hóa/rút
  gọn sang tiếng Việt. (Đã được thay thế một phần bởi 26.71:
  khối Cao cấp còn 3 dòng, thẻ giá dùng cấu trúc kế thừa theo
  gói thay vì liệt kê lại tính năng chung.)

## 26.69 — Bỏ chữ “dùng thử 14 ngày”, ghi rõ gói Free

- Backend không có trial thật: đăng ký được gói Free mặc định
  (không có subscription trial, không hết hạn, không tự trừ tiền),
  nên toàn bộ chữ “dùng thử 14 ngày / 14-day free trial” bị gỡ
  khỏi landing và trang đăng ký. Không còn chữ “14 ngày / 14-day /
  trial / dùng thử” nào trong text hiển thị của Frontend (chỉ còn
  tên key code `trialNote` / `ctaTrial`, không phải text người dùng
  thấy).
- `Frontend/src/lib/landingCopy.ts` VI/EN: `priceP` thành “Bắt đầu
  với gói Free. Thanh toán bằng chuyển khoản ngân hàng qua SePay —
  gói trả phí chỉ kích hoạt sau khi webhook xác nhận giao dịch thành
  công.” / “Start with the Free plan. Pay by bank transfer via
  SePay — paid plans activate only after the payment webhook
  confirms the transaction.”; `trialNote` thành “Gói Free · không
  cần thẻ thanh toán” / “Free plan · no card required”; `priceCta`
  và `ctaTrial` thành “Bắt đầu miễn phí” / “Start free”; `signupH`
  thành “Tạo tài khoản Free” / “Create your Free account”;
  `signupSub` thành “Dùng các tính năng cơ bản miễn phí. Nâng cấp
  khi cần tính năng Cao cấp và thêm lượt quét.” / “Use the core
  features free. Upgrade when you need Premium features and more
  scans.”
- Mô tả Free ở `planDisplay.ts` bỏ “Dùng thử”, thành “Gói Free —
  dùng miễn phí.”. Không bịa thêm quyền lợi Free: giới hạn Free vẫn
  là 1 tổ chức sở hữu, 1 website/tổ chức, 5 lượt quét trình duyệt/
  tháng, Cao cấp chưa kích hoạt (các giới hạn này đã hiển thị sẵn
  trên thẻ giá).

## 26.68 — Ẩn gói dịch vụ (xử lý gói test Siêu Khuyến Mãi 2.000đ)

- Thêm cờ `plans.is_hidden` (migration `0029_plan_is_hidden`,
  mặc định không ẩn). Gói đã ẩn biến mất khỏi mọi danh sách mua:
  trang giá công khai (`GET /billing/public/plans`), trang gói
  trong app (`GET /billing/plans`), chatbot công khai (không còn
  báo giá gói đã ẩn, hỏi tên gói đã ẩn thì trả lời "không còn
  bán"), và không thể mua mới (422, kể cả gia hạn cùng gói) hay
  gán mới (422 — gán trực tiếp, tạo tổ chức kèm gói, chuyển gói
  đăng ký đang hoạt động sang gói đã ẩn).
- Gói đăng ký hiện có trên gói đã ẩn vẫn dùng đến hết hạn hoặc
  hủy, rồi trở về Free; vẫn xem được trong lịch sử gói đăng ký /
  đơn thanh toán. Đơn SePay đã tạo TRƯỚC khi ẩn vẫn được webhook
  kích hoạt bình thường (khách đã chuyển khoản).
- Quản trị > Gói dịch vụ vẫn thấy gói đã ẩn kèm nhãn "Đã ẩn" /
  "Hidden", với nút Ẩn gói / Hiện lại gói có xác nhận VI/EN; hiện
  lại thì gói bán/gán được như cũ. Ghi admin action log
  (`admin.plan_hidden` / `admin.plan_unhidden`); ẩn/hiện lại khi
  đã ở trạng thái đó không ghi log trùng. Không thể ẩn gói Free
  (409 — gói mặc định). Gói đã ẩn không được đề xuất "đáng giá
  nhất" và không xuất hiện trong các ô chọn gói để gán mới (ô sửa
  gói đăng ký vẫn giữ gói hiện tại nếu nó đã ẩn, chỉ sửa được
  ngày hết hạn / kỳ).
- Guard xóa gói KHÔNG đổi: gói seeded và gói có gói đăng ký hay
  đơn thanh toán vẫn không xóa được (409) — ẩn gói là cách duy
  nhất để gỡ gói test Siêu Khuyến Mãi khỏi trang giá/mua mà vẫn
  giữ lịch sử. Không xóa subscription hay payment order nào.
- Thẻ giá mô tả rõ Cao cấp: dưới dòng “Khai phá quy trình cao cấp:
  Đã kích hoạt” ở cả landing và trang Gói trong app, thêm các dòng
  con VI/EN đã triển khai thật — thu thập tự động từ mã theo dõi;
  so sánh quy trình chuẩn/thực tế bằng flowchart; cảnh báo bất
  thường; tác động dark pattern tới bước khách không tiếp tục;
  Thực trạng hiện tại và Giải pháp; báo cáo Cao cấp trong báo cáo
  quản lý/nhân viên. Gói Free chỉ ghi “Chưa kích hoạt”, không liệt
  kê các tính năng đó. Cao cấp là một công tắc bật/tắt theo gói,
  không có cấp độ Cao cấp khác nhau theo gói nên mọi gói bật Cao
  cấp hiện cùng các dòng này. Dòng con dùng chữ nhỏ, màu muted nên
  thẻ không quá dài và vẫn đọc được ở chế độ sáng/tối.
- Bỏ nhãn mẫu ở Enterprise: mô tả thành “For larger businesses
  with custom needs.” (VI: “Cho doanh nghiệp lớn với nhu cầu
  riêng.”), tính năng “Priority support (sample)” thành “Hỗ trợ ưu
  tiên” (thẻ giá tiếng Anh map lại thành “Priority support”).
  Migration `0030_enterprise_copy` chỉ sửa đúng hai chuỗi đó trên
  hàng Enterprise có sẵn, giữ nguyên mọi sửa đổi khác của admin.

## Các batch trước trong zip này

- 26.62: flowchart quy trình thực tế không còn dính/chồng chữ.
- 26.63: báo cáo có phần Cao cấp Thực trạng hiện tại + Giải pháp
  khi tổ chức đang kích hoạt Cao cấp lúc tạo báo cáo.
- 26.64: mẫu CSV vòng đời đơn dùng cột chuẩn `case_id` /
  `resource_role` + `revenue`.
- 26.65: Chủ tổ chức cấp thêm Chủ tổ chức trong Cài đặt; lỗi xóa
  người dùng Owner duy nhất được bản địa hóa.
- 26.66: quản trị nền tảng cấp Chủ tổ chức bằng email; lỗi đỏ/thông
  báo Quản trị đổi theo ngôn ngữ giao diện.
- 26.67: snapshot người tạo tổ chức; tổ chức vẫn nằm dưới nhóm
  người tạo gốc kèm nhãn "đã xóa tài khoản" khi creator bị xóa.

## Kiểm chứng

- Backend `test_plan_hidden.py` (mới, 7 test) + `test_admin_plans.py`
  + `test_billing.py` + `test_chatbots.py` + `test_gemini_chatbot.py`:
  140 passed. Test mới bao phủ: ẩn gói đã có subscription (gói biến
  mất khỏi danh sách mua, subscription vẫn active, xóa vẫn 409, có
  log `admin.plan_hidden`); mua/gán/tạo tổ chức kèm gói/chuyển gói
  sang gói đã ẩn đều 422; hiện lại gói (bán lại được, log
  `admin.plan_unhidden`, ẩn trùng không ghi log trùng); ẩn Free 409,
  gói lạ 404; người không phải platform admin 403, chưa đăng nhập
  401; chatbot không báo giá gói seeded đã ẩn ("3 gói", hỏi tên gói
  thì "không còn bán"); hủy subscription trên gói đã ẩn vẫn được,
  tổ chức về Free, hàng lịch sử còn nguyên; Enterprise không còn
  nhãn "(sample)" trong mô tả/tính năng ở API public.
- `test_billing.py::test_public_plans_exposes_only_public_fields`
  được cập nhật cho field mới `is_hidden` (danh sách công khai
  không bao giờ chứa gói đã ẩn nên luôn False ở đó; cùng shape này
  mang gói hiện tại — có thể đã ẩn — trong view subscription).
- Lưu ý môi trường test: `Backend/.env` trong bản làm việc này có
  sẵn cấu hình SePay nên `test_create_order_without_sepay_settings_is_503`
  chỉ pass khi chạy với các biến `SEPAY_*` rỗng (đã chạy như vậy
  trong 140 test trên). Đây là trạng thái có sẵn của bản làm việc,
  không phải do batch này gây ra; `.env` KHÔNG có trong zip.
- Migration `0029` + `0030` chạy `alembic upgrade head` /
  downgrade / upgrade lại trên SQLite tạm: passed, kiểm tra trực
  tiếp hàng Enterprise đổi đúng hai chuỗi và khôi phục đúng khi
  downgrade. Chưa chạy trên PostgreSQL/Render thật.
- Ruff check + format các file backend/test/migration đã sửa: passed.
- Frontend typecheck + build: passed. Oxlint toàn frontend:
  0 errors, 13 warnings có từ trước (không file nào thuộc batch này).
- Quét song ngữ: bảng Gói dịch vụ (nhãn "Đã ẩn", nút Ẩn/Hiện lại,
  hộp xác nhận, thông báo, lỗi đã map qua `localizeAdminError` /
  `localizeAdminNotice`), ô chọn gói gán mới, câu trả lời giá của
  chatbot VI/EN, các dòng con Cao cấp trên thẻ giá landing + trang
  Gói, text Free mới ở landing/trang đăng ký (VI/EN). Chưa render
  trực quan trong trình duyệt thật; chưa kiểm tra responsive/
  light-dark của thẻ giá sau deploy.

## Cách áp dụng (gói Siêu Khuyến Mãi)

1. Giải nén zip đè thư mục `trustcheckout-git2`.
2. Chạy `git status`; dừng nếu thấy `.env` hoặc database.
3. `git add -A`, commit và push một lần.
4. Chạy migration trên Render (`alembic upgrade head` tự chạy theo
   startCommand; chạy tay bằng `cd Backend && alembic upgrade head`
   nếu cần).
5. Sau deploy: vào Quản trị > Gói dịch vụ, bấm Ẩn gói ở gói
   "Siêu Khuyến Mãi". Kiểm tra: trang giá không còn gói đó, khách
   đang có gói vẫn dùng đến hết hạn, Admin vẫn thấy gói kèm nhãn
   "Đã ẩn". Kiểm tra landing + trang đăng ký không còn chữ dùng thử
   14 ngày.
6. Kiểm tra trang Kiểm toán website: không còn khối Lịch sử audit
   / Báo cáo audit đầy đủ; quét trình duyệt, lịch sử quét trình
   duyệt và báo cáo quét vẫn dùng bình thường.

Chưa push, chưa deploy, chưa live-verified.
