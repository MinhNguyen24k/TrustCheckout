# Batch 26.41 — Thông báo giao việc khuyến nghị (email + trong web)

Alan phát hiện giao việc khuyến nghị mà người được giao không thấy
thông báo, và ô Người phụ trách chỉ hiện "Chưa giao".

## Thay đổi

- **Email**: khi assignee thay đổi sang người mới, gửi email cho
  người được giao gồm tên khuyến nghị, website, hạn hoàn thành
  (nếu có) và liên kết trang Khuyến nghị. Mẫu thư VI/EN mới
  `recommendation_assigned`. Không gửi khi bỏ giao hoặc giao lại
  cùng người. Best-effort sau khi commit: email lỗi không làm hỏng
  thao tác giao việc. Đây là thư giao việc trực tiếp nên không phụ
  thuộc công tắc thông báo của tổ chức.
- **Thông báo trong web**: bảng mới `user_notifications`
  (migration `0024_user_notifications`), API
  `GET /api/v1/notifications`, `POST /notifications/{id}/read`,
  `POST /notifications/read-all`. Chuông trên thanh trên cùng hiện
  số chưa đọc, danh sách thông báo, bấm để mở trang Khuyến nghị và
  đánh dấu đã đọc; có "Đánh dấu tất cả đã đọc". Thông báo tạo
  trong cùng giao dịch với thao tác giao việc.
- **Ô Người phụ trách**: thay dropdown Radix trong hộp thoại chi
  tiết (không hiện danh sách thành viên) bằng ô chọn gốc của trình
  duyệt, hiện tên (email) — vai trò của từng thành viên tổ chức,
  kèm trạng thái đang tải / lỗi tải danh sách.
- Sửa một assertion test cũ (batch 26.31 đã dịch tiêu đề finding
  sang tiếng Việt nhưng test còn kỳ vọng tiêu đề tiếng Anh).

## Kiểm chứng

- `pytest tests/test_recommendations.py tests/test_recommendation_service.py tests/test_email.py` — 60 passed (gồm test mới: giao người mới có email + thông báo trong web + đánh dấu đã đọc; giao lại cùng người/bỏ giao không gửi; SMTP lỗi không hỏng giao việc).
- Migration chạy `alembic upgrade head` trên SQLite tạm tới `0024_user_notifications`, bảng/cột đúng. Chưa chạy trên PostgreSQL thật; Render tự chạy `alembic upgrade head` khi deploy.
- Ruff sạch. Frontend `tsc -b` + `vite build` pass (dist đã xóa), oxlint 0 errors (1 warning cũ ở i18n.tsx).
- Chưa kiểm chứng live/trình duyệt.

Giữ nguyên các batch 26.35–26.40 chưa push; một số file frontend
trong zip này đã gồm phần thay đổi của các batch đó.
