# TrustCheckout batch 26.62–26.67 (gộp, push một lần)

Giải nén đè lên `trustcheckout-git2`, chạy `git status` và dừng nếu
thấy `.env` hoặc database, rồi commit/push một lần. Chưa push, chưa
deploy, chưa live-verified.

## 26.67 — Người tạo tổ chức được lưu bình thường, chỉ Chủ tổ chức thay đổi

- Thêm snapshot người tạo `organizations.created_by_name` /
  `created_by_email` (migration `0028_org_creator_snapshot`).
  Tổ chức mới (tự đăng ký hoặc admin tạo hộ kèm gói) ghi snapshot
  ngay khi tạo; khi xóa tài khoản người tạo, snapshot được làm mới
  trước khi FK `created_by_id` bị null.
- Quản trị > Tổ chức và nhóm Gói & thanh toán: tổ chức vẫn nằm dưới
  nhóm người tạo gốc, kèm nhãn “đã xóa tài khoản” / “account
  deleted” VI/EN. Cấp thêm Chủ tổ chức không đổi người tạo lịch sử
  và không chuyển tổ chức sang nhóm người được cấp.
- Migration backfill snapshot cho tổ chức mà người tạo còn tồn tại.
  Render chạy `alembic upgrade head` trong startCommand nên migration
  tự chạy khi deploy; chạy tay bằng
  `cd Backend && alembic upgrade head` nếu cần.
- Giới hạn legacy: tổ chức mà người tạo đã bị xóa TRƯỚC migration
  này (như Demo Company) không khôi phục được từ log — hệ thống
  không có log tạo tổ chức; `admin.user_deleted` chỉ ghi người bị
  xóa, `admin.organization_owner_granted` chỉ ghi Chủ mới, không
  log nào xác định duy nhất tổ chức + người tạo gốc. Các tổ chức đó
  giữ “Không rõ người tạo” một cách trung thực, không suy đoán từ
  Owner hiện tại.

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

## Kiểm chứng (26.67)

- Backend `test_admin.py` + `test_organizations.py`: 70 passed,
  gồm test mới: cấp Owner khác → xóa creator → Admin vẫn thấy
  tên/email creator + `account_deleted`; org legacy không snapshot
  vẫn unknown.
- Migration `0028` chạy `alembic upgrade head` trên SQLite tạm:
  passed tới head. Chưa chạy trên PostgreSQL/Render thật.
- Ruff check + format các file backend/test/migration đã sửa: passed.
- Frontend typecheck + build: passed. Oxlint `admin.tsx` +
  `types.ts`: 0 warnings/errors.
- Quét song ngữ: nhóm người tạo ở tab Tổ chức + Gói & thanh toán,
  dòng Người tạo trong chi tiết tổ chức ở cả hai tab, nhãn
  “đã xóa tài khoản” / “account deleted”. Chưa render trực quan
  trong trình duyệt thật.
