# Batch 26.59 — So sánh quy trình chuẩn và thực tế

## Thay đổi
- Tab Cao cấp chỉ còn phần Chuẩn bị dữ liệu gọn (kết nối website + khai báo/upload CSV quy trình chuẩn) và 2 mục phân tích chính: Thực trạng hiện tại; Giải pháp.
- Bỏ các accordion/mục riêng: Phân tích ngay, Tác động dark pattern, Hành trình theo nhóm & phiên rớt, Mô phỏng cải tiến, Khắc phục & giao việc, cấu hình quy trình chuẩn riêng. Logic cảnh báo/dark pattern/SLA/chi phí/người phụ trách/giao việc được tích hợp phía sau vào 2 mục chính khi phù hợp.
- Backend thêm GET process-comparison: quy trình chuẩn cạnh quy trình thực tế từ sự kiện thật, khác biệt (bỏ bước, ngoài chuẩn, ngược/lặp, vượt SLA, điểm nghẽn, dark pattern trùng bước rớt), bằng chứng, nguyên nhân khả thi dạng giả thuyết, giải pháp, dự đoán tác động theo kịch bản giảm 20% vấn đề, ưu tiên/người phụ trách. Không migration.
- CSV quy trình chuẩn: activity,sla_minutes,cost_per_case,owner_email. Có xem trước và kiểm tra lỗi trước khi áp dụng/lưu.

## Kiểm chứng local
- Backend: pytest tests/test_process_premium.py -q: 15 passed. Ruff các file backend đã sửa: passed.
- Frontend: typecheck, build, oxlint các file đã sửa: passed, 0 warnings/errors.
- Song ngữ: quét mã nguồn bề mặt Cao cấp vi/en; chưa render trực quan trong trình duyệt thật, chưa push/deploy/live-verified.

## Alan push một lần
1. Giải nén zip này đè vào trustcheckout-git2.
2. Chạy git status; dừng lại nếu thấy .env hoặc database.
3. git add -A; commit; push một lần.
4. Chờ Render backend và Vercel frontend deploy xong, mở Khai phá quy trình -> Cao cấp kiểm tra Chuẩn bị dữ liệu, Thực trạng hiện tại, Giải pháp.
5. Demo website dùng zip riêng, redeploy project Vercel techshop-demo-trustcheckout; không trộn demo vào repo TrustCheckout.
