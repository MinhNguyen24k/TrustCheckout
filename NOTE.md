# Batch 26.55–26.58 gộp — Cao cấp: Bước 1 cố định, tác động sơ bộ, bỏ mục Cảnh báo quy trình trùng lặp

## Nội dung
- 26.55: Mục Tác động dark pattern hiện số phát hiện theo trạng thái; phát hiện không gắn được bước không còn hiện số 0 gây hiểu nhầm; mapping bước chỉ xét đường dẫn URL.
- 26.56: “Bước 1 — Thu dữ liệu tự động” cố định trên cùng, luôn hiện trước “Bước 2 — Cao cấp” và Phân tích ngay.
- 26.57: Phát hiện dark pattern chờ xác nhận được đánh giá tác động ngay, ghi rõ “Chờ xác nhận — đánh giá sơ bộ”; đã bác bỏ/báo sai vẫn bị loại.
- 26.58: Bỏ mục hiển thị “Cảnh báo quy trình” trùng lặp khỏi phần chi tiết. Backend vẫn tính/lưu cảnh báo theo ngưỡng và Phân tích ngay vẫn dùng cảnh báo cho kết luận/việc cần làm.
- Không migration.

## Cách áp dụng
1. Giải nén zip này đè lên thư mục `trustcheckout-git2`.
2. Chạy `git status`; dừng lại nếu thấy `.env` hoặc file database.
3. Commit và push một lần.
4. Chờ Render + Vercel deploy xong, mở Khai phá quy trình → Cao cấp và kiểm tra Bước 1 ở trên cùng, Phân tích ngay vẫn hiện kết luận cảnh báo quan trọng, phần chi tiết không còn mục Cảnh báo quy trình.

## Kiểm chứng tại máy
- Frontend typecheck, build và oxlint trên file đã sửa: đạt, 0 cảnh báo/lỗi.
- Backend không đổi trong 26.58; các kiểm chứng backend của 26.55–26.57 đã đạt ở batch trước.
- Chưa push/deploy/live-verified.
