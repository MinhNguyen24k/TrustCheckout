# Batch 26.45 — Tính năng cao cấp Khai phá quy trình: bật/tắt, tab lấp lánh + ổ khóa

Đơn giản hóa quyền tính năng cao cấp theo yêu cầu của Alan: không còn
mức 1–4, chỉ còn **kích hoạt / chưa kích hoạt**.

## Thay đổi

- **Backend:** cột `plans.process_mining_level` (mức 1–4) được thay bằng
  boolean `plans.process_mining_premium_enabled`. Bật = mở toàn bộ tính
  năng cao cấp mới (thu dữ liệu tự động, cảnh báo, hành trình theo
  nhóm/phiên, quy trình chuẩn SLA/chi phí/người chịu trách nhiệm, mô
  phỏng, khắc phục giao việc, tác động dark pattern); tắt = khóa toàn bộ
  tính năng mới (backend trả 403 thật). Phần Khai phá quy trình hiện có
  (tổng quan, sơ đồ, điểm nghẽn, nhân sự, tuân thủ, so sánh trước/sau)
  vẫn dùng được ở mọi gói.
- **Migration `0027_plan_process_mining_premium`:** thêm cột boolean,
  chuyển dữ liệu cũ (mức > 1 → bật, mức 1 → tắt; Free tắt,
  Starter/Growth/Enterprise bật), xóa cột mức. Render tự chạy
  `alembic upgrade head` khi deploy. Chưa chạy trên PostgreSQL thật.
- **Admin:** form tạo/sửa gói đổi dropdown mức thành công tắc bật/tắt
  kèm chữ "Đã kích hoạt / Chưa kích hoạt" (VI/EN); bảng gói hiện trạng
  thái tương tự.
- **Frontend:** bỏ mọi chữ "mức / cần mức"; tab Cao cấp, trang giá và
  Gói & Thanh toán hiện "Đã kích hoạt / Chưa kích hoạt" (VI/EN).
- **Tab Cao cấp lấp lánh:** vệt sáng vàng quét nhẹ + biểu tượng tia
  lấp lánh (Sparkles) nhấp nháy vừa phải để bắt mắt; nếu gói chưa kích
  hoạt tính năng cao cấp thì có thêm biểu tượng ổ khóa ngay trên tab
  (kèm nhãn trợ năng "Cao cấp (chưa kích hoạt)"). Hiệu ứng tắt khi
  người dùng bật giảm chuyển động (prefers-reduced-motion).

## Kiểm chứng

- pytest `test_process_premium.py` + `test_process_mining.py` +
  `test_admin_plans.py` + `test_billing.py`: 92 passed, 1 failed là lỗi
  cũ do `.env` SePay local (chạy lại khi dời `.env` sang một bên: pass,
  `.env` đã khôi phục).
- 3 test dùng helper chuyển đổi (batch14 settings, e2e, performance):
  3 passed.
- Migration 0027 trên SQLite tạm: upgrade từ 0026 đúng chuyển đổi
  Free tắt / Starter, Growth, Enterprise bật, cột mức bị xóa;
  downgrade và upgrade lại đều chạy được. Chưa chạy PostgreSQL thật.
- Ruff check sạch (file `tests/test_admin_plans.py` vốn chưa format từ
  trước, không đụng vào).
- Frontend `tsc -b` pass, `vite build` pass (đã xóa `dist`), oxlint
  7 file 0 warnings/errors.
- Chưa kiểm chứng live/trình duyệt.

## Áp dụng

Giải nén đè lên thư mục repo (`trustcheckout-git2`), chạy `git status`
kiểm tra không có `.env`/database, rồi `git add -A`, commit và push.
Zip này gồm 28 file source + `NOTE.md` này; không chứa `.env`,
database, `node_modules`, `dist` hay cache.
