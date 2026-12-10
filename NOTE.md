# Batch 26.59–26.61 (gộp, push một lần)

## 26.59 — So sánh quy trình chuẩn và thực tế
- Tab Cao cấp: phần Chuẩn bị dữ liệu gọn (kết nối website bằng mã thu dữ liệu + khai báo/upload CSV quy trình chuẩn).
- Backend thêm endpoint process-comparison dùng quy trình chuẩn đã lưu, sự kiện thật và dark-pattern findings; phân tích bỏ bước chuẩn, bước ngoài chuẩn, đi ngược/lặp, vượt SLA, điểm nghẽn và dark pattern trùng bước khách không tiếp tục; gom dark pattern theo bước để không cộng trùng doanh thu có thể mất.
- CSV quy trình chuẩn: activity,sla_minutes,cost_per_case,owner_email, có xem trước và kiểm tra lỗi trước khi áp dụng/lưu.
- Không migration, không khóa Khai phá quy trình thường, không đổi logic thu dữ liệu/tự quét dark pattern/đánh giá sơ bộ.

## 26.60 — Hai tab ngang Thực trạng hiện tại / Giải pháp
- Dưới phần Chuẩn bị dữ liệu là thanh tab ngang gồm đúng “Thực trạng hiện tại” và “Giải pháp” (Current state / Solutions), mặc định mở Thực trạng hiện tại.
- Nhấn tab nào chỉ hiện nội dung tab đó; chuyển tab không gọi lại API so sánh và không mất dữ liệu đã tải.
- Tab hỗ trợ bàn phím và aria tab/tabpanel.

## 26.61 — Thuật ngữ “không tiếp tục”
- Thay “khách rớt / bước rớt / tỷ lệ rớt” và các cách nói tương đương (“rời bỏ”, “bỏ dở”, “bỏ đi”, “điểm rơi”) bằng “không tiếp tục” trên Cao cấp, Khai phá quy trình, Hành trình khách hàng, Rủi ro, Khuyến nghị, Báo cáo/PDF, trang giới thiệu và văn bản backend sinh cho báo cáo/chatbot.
- Ví dụ: “bước khách không tiếp tục”, “tỷ lệ không tiếp tục sau bước”, “số hồ sơ không tiếp tục sau bước”, “bước khách không tiếp tục nhiều nhất”.
- Giữ “bỏ giỏ hàng” ở ngữ cảnh giỏ hàng; tiếng Anh vẫn dùng drop-off tự nhiên. Không đổi tên biến/API/field nội bộ.
- Website demo cũng đã sửa chữ tương ứng và đóng gói zip riêng để redeploy.

## Bổ sung trình bày sơ đồ (cùng batch)
- Quy trình chuẩn là flowchart tuyến tính hộp bước nối mũi tên, kèm SLA/chi phí/người phụ trách trong hộp.
- Quy trình thực tế là flowchart đồ thị có hướng từ transitions thật: nhánh, bước ngoài chuẩn, cạnh đi ngược/lặp (kể cả self-loop), số lượt và chờ trung vị trên cạnh; hộp bước hiện số hồ sơ tới/không tiếp tục và nhãn dark pattern/vượt SLA/ngoài chuẩn kèm chú giải. Bấm hộp/cạnh để xem chi tiết. Bỏ danh sách transitions dạng thẻ dài.

## Kiểm chứng (máy Muse)
- Backend: pytest tests/test_recommendation_service.py tests/test_recommendations.py tests/test_reports.py tests/test_pdf_export.py tests/test_chatbots.py — 129 passed; Ruff các file backend/test đã sửa — passed; sales knowledge base JSON hợp lệ.
- Frontend: typecheck, build và oxlint các file đã sửa — passed, 0 warnings/errors.
- Demo: node --check tracking.js passed; zip demo integrity passed.
- Chưa render trực quan trong trình duyệt thật; responsive/light-dark cần kiểm tra sau deploy.
- Chưa push, chưa deploy, chưa live-verified.

## Alan push
1. Giải nén zip này đè thư mục trustcheckout-git2.
2. Chạy git status; dừng lại nếu thấy .env hoặc database.
3. Commit và push một lần; chờ Render + Vercel deploy rồi kiểm tra tab Cao cấp.
