# Batch 26.44 — Tính năng cao cấp mới trong Khai phá quy trình

## Đính chính batch 26.43
- Gỡ hoàn toàn khóa theo gói khỏi tính năng Process Mining hiện có: mọi tab (Tổng quan, Sơ đồ, Điểm nghẽn, Nhân sự, Tuân thủ, So sánh) dùng được ở mọi gói.
- Mức gói (admin chỉnh được) nay chỉ áp cho tính năng MỚI cao cấp: mức 2 thu dữ liệu tự động + cảnh báo; mức 3 thêm hành trình theo nhóm/phiên, quy trình chuẩn/SLA/chi phí/người chịu trách nhiệm, mô phỏng; mức 4 thêm khắc phục giao việc + tác động dark pattern.

## Tính năng mới (tab Cao cấp)
- Thu dữ liệu tự động: khóa gắn website (website phải xác nhận sở hữu), snippet gửi sự kiện về, dedupe, kiểm tra tên miền.
- Cảnh báo điểm nghẽn/SLA/hoàn tiền/rớt bước từ dữ liệu thật + thông báo chuông.
- Hành trình theo thiết bị/nguồn/khu vực/sản phẩm, phiên rớt xem timeline sự kiện (không phải video).
- Quy trình chuẩn: SLA, chi phí, người chịu trách nhiệm từng bước.
- Mô phỏng giảm chờ/bỏ lặp, ước tính thời gian/chi phí từ dữ liệu thật.
- Khắc phục: tạo việc giao người, đặt hạn, thông báo.
- Dark pattern nối bước rớt; doanh thu có thể mất chỉ tính khi có dữ liệu doanh thu thật, ghi rõ ước tính.

## Kiểm chứng
- Backend: test_process_premium 10/10; process mining/admin plans/billing liên quan pass (1 fail cũ do .env SePay local); ruff sạch.
- Frontend: tsc + vite build pass, oxlint 0 lỗi.
- Chưa kiểm chứng live/PostgreSQL thật. Migration 0025+0026 chưa push, Render tự chạy alembic upgrade head khi deploy.
- Giữ nguyên thay đổi 26.35-26.42 chưa push; zip này chứa file của 26.43 (đã sửa ngữ nghĩa) + 26.44, giải nén đè lên bản sao git như thường lệ, không cần áp zip 26.43 riêng.
