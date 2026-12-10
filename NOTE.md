# Batch 26.54 — Trạng thái kết nối khóa thu dữ liệu ở cả hai phía

## Thay đổi

- Backend premium overview trả `tracking_key.connection_status` với 4 trạng thái:
  - `premium_inactive`: gói chưa kích hoạt Cao cấp.
  - `no_key`: đã kích hoạt nhưng chưa tạo khóa.
  - `awaiting_connection`: đã tạo khóa nhưng chưa nhận dữ liệu nào bằng khóa hiện tại.
  - `connected`: website đã gửi dữ liệu thành công bằng khóa hiện tại.
- Overview trả thêm `key_created_at` và `last_received_at`. Không suy diễn mất kết nối chỉ vì lâu chưa có dữ liệu mới; giao diện ghi thời điểm nhận gần nhất và nói rõ điều đó.
- Tab Cao cấp hiện badge và thông báo trạng thái kết nối ngay phần chính, tiếng Việt/tiếng Anh. “Đã tạo khóa” không còn bị gọi là “thu tự động đang bật” hay “website đã kết nối”.
- Website demo (zip riêng cùng tên cũ) hiện lần lượt: Chưa kết nối → Đang kiểm tra kết nối → Đã kết nối chỉ sau khi TrustCheckout trả 200 cho sự kiện kiểm tra. Lỗi 401/403/mạng hiện rõ chưa kết nối được và lý do dễ hiểu. Ngắt kết nối cập nhật ngay.
- Không có migration.

## Kiểm chứng tại máy

- Backend: `PYTHONPATH=. .venv/bin/pytest tests/test_process_premium.py -q` — 11 passed.
- Ruff trên các file backend/test đã sửa — sạch.
- Frontend: typecheck, build và oxlint đạt (oxlint còn 13 cảnh báo cũ, 0 lỗi).
- Demo: `node --check tracking.js` và script inline của `connect.html` đạt; mô phỏng trạng thái với phản hồi 200/401/403/lỗi mạng và ngắt kết nối đều đúng.
- Hai zip đã kiểm tra không có `.env`, database hoặc khóa thật.

## Alan cần làm

1. Giải nén zip batch này đè vào `trustcheckout-git2`.
2. Chạy `git status`; dừng lại nếu thấy `.env` hoặc database. Sau đó `git add -A`, commit và push.
3. Chờ Render và Vercel deploy xong.
4. Giải nén `trustcheckout-demo-website-deploy.zip` mới đè thư mục website demo, chạy `vercel --prod` trong thư mục đó.
5. Kiểm tra hai phía:
   - Mới tạo khóa nhưng chưa gắn/dán vào website: TrustCheckout hiện “Đã tạo khóa — đang chờ website kết nối”.
   - Dán khóa vào demo và bấm kết nối: demo hiện “Đang kiểm tra kết nối”, chỉ hiện “Đã kết nối” sau khi máy chủ xác nhận.
   - Sau khi kết nối thành công, tải lại tab Cao cấp: hiện “Website đã kết nối” và thời điểm nhận dữ liệu gần nhất.
   - Thử khóa sai nếu muốn: demo phải hiện chưa kết nối được, không giữ nhãn đã kết nối.

Chưa push/deploy/live-verified batch 26.54.
