# Batch 26.59–26.60 (gộp, push một lần)

## 26.59 — So sánh quy trình chuẩn và thực tế
- Tab Cao cấp: phần Chuẩn bị dữ liệu gọn (kết nối website bằng mã thu dữ liệu + khai báo/upload CSV quy trình chuẩn).
- Backend thêm endpoint process-comparison dùng quy trình chuẩn đã lưu, sự kiện thật và dark-pattern findings; phân tích bỏ bước chuẩn, bước ngoài chuẩn, đi ngược/lặp, vượt SLA, điểm nghẽn và dark pattern trùng bước rớt; gom dark pattern theo bước để không cộng trùng doanh thu có thể mất.
- CSV quy trình chuẩn: activity,sla_minutes,cost_per_case,owner_email, có xem trước và kiểm tra lỗi trước khi áp dụng/lưu.
- Không migration, không khóa Khai phá quy trình thường, không đổi logic thu dữ liệu/tự quét dark pattern/đánh giá sơ bộ.

## 26.60 — Hai tab ngang Thực trạng hiện tại / Giải pháp
- Dưới phần Chuẩn bị dữ liệu là thanh tab ngang gồm đúng “Thực trạng hiện tại” và “Giải pháp” (Current state / Solutions), mặc định mở Thực trạng hiện tại.
- Nhấn tab nào chỉ hiện nội dung tab đó; chuyển tab không gọi lại API so sánh và không mất dữ liệu đã tải.
- Tab hỗ trợ bàn phím (mũi tên trái/phải, Home/End) và aria tab/tabpanel; chữ hướng dẫn vi/en đã đổi từ “mục bên dưới” sang cách nói theo tab.
- Không đổi backend/logic phân tích/demo website.

## Kiểm chứng (máy Muse)
- 26.59: backend pytest tests/test_process_premium.py — 15 passed; Ruff file backend đã sửa — passed.
- 26.60: frontend typecheck, build và oxlint ProcessMiningPremium.tsx — passed, 0 warnings/errors.
- Song ngữ vi/en đã quét trong mã nguồn bề mặt Cao cấp (khóa vi/en khớp nhau); chưa render trực quan trong trình duyệt thật nên responsive/light-dark cần kiểm tra sau deploy.
- Chưa push, chưa deploy, chưa live-verified.

## Alan push
1. Giải nén zip này đè thư mục trustcheckout-git2.
2. Chạy git status; dừng lại nếu thấy .env hoặc database.
3. Commit và push một lần; chờ Render + Vercel deploy rồi kiểm tra tab Cao cấp.
