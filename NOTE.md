# Batch 26.53 — Premium tự quét dark pattern khi gắn mã thu dữ liệu

## Thay đổi
- Đoạn mã thu dữ liệu (snippet) giờ gửi kèm ảnh chụp DOM đã làm sạch của trang đang mở (bỏ script/style, bỏ giá trị ô nhập, giữ trạng thái tick chọn, không gửi lại khóa), mỗi URL một lần mỗi phiên. Website của chính người dùng không cần extension nữa; extension vẫn dùng cho trang chưa gắn mã hoặc quét thủ công.
- Backend xác thực khóa + tên miền + gói Cao cấp như thu sự kiện hiện tại, chạy detection engine hiện có, tạo phát hiện chờ xác nhận (nguồn "Tự quét từ mã thu dữ liệu"). Quét lại không tạo trùng và không đổi trạng thái đã xác nhận/từ chối. Lỗi quét không làm hỏng thu sự kiện; không tạo sự kiện giả trong Process Mining. Không có migration.
- Chữ giao diện Cao cấp/kết nối nói rõ: gắn mã một lần là thu sự kiện + tự quét dark pattern.

## Cách áp dụng
1. Giải nén zip này đè vào thư mục `trustcheckout-git2` (giữ nguyên cấu trúc Backend/Frontend).
2. Kiểm tra `git status`: chỉ có 7 file code dưới đây + NOTE.md; không có `.env`, không có file database. Nếu thấy `.env` thì dừng lại, đừng commit.
3. Commit và push lên GitHub như thường lệ, chờ Render (backend) và Vercel (frontend) deploy xong.
4. Cập nhật website demo: giải nén `trustcheckout-demo-website-deploy.zip` (bản mới) đè thư mục demo, chạy `vercel --prod` trong thư mục đó.
5. Mở trang kết nối của demo, dán khóa (khóa hiện tại vẫn dùng được, không cần tạo mới trừ khi muốn), bấm "Kết nối, gửi sự kiện và quét dark pattern". Nhật ký sẽ hiện từng trang đã quét và số phát hiện mới/đã có.
6. Vào TrustCheckout mục Dark Pattern: xác nhận các phát hiện tự quét. Sau đó quay lại Khai phá quy trình → Cao cấp → Phân tích lại để xem dark pattern trùng bước rớt khách.

## File trong zip
- Backend/app/services/process_premium_service.py
- Backend/app/schemas/process_premium.py
- Backend/app/api/v1/process_premium.py
- Backend/tests/test_process_premium.py
- Frontend/src/components/ProcessMiningPremium.tsx
- Frontend/src/pages/process-mining.tsx
- Frontend/src/pages/findings.tsx
- NOTE.md

## Đã kiểm chứng tại máy
- pytest: test_process_premium + test_detection_rules = 64 passed (có test mới: tự quét tạo phát hiện chờ xác nhận, quét lại không trùng, trạng thái đã xác nhận giữ nguyên, snapshot sai tên miền không chặn sự kiện, snapshot-only, gói tắt bị chặn 403).
- Ruff sạch; frontend typecheck + build + oxlint đạt; đoạn mã snippet kiểm tra cú pháp JS đạt.
- Website demo: giữ giao diện Shopee, engine quét đủ 15/15 rule, 7/7 loại; không nhúng khóa thật.

## Chưa kiểm chứng live
- Chưa push/deploy bản này; chưa kết nối demo thật với backend mới. Cần Alan push, chờ deploy, cập nhật demo bằng vercel --prod rồi kết nối lại để xác nhận nhật ký quét trả 200 và phát hiện hiện trong mục Dark Pattern.
