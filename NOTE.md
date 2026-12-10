# Batch 26.62 + 26.63 + 26.64 (gộp, push một lần)

## 26.62 — Flowchart quy trình thực tế không dính chữ

- Tăng kích thước hộp bước và khoảng cách ngang giữa các hộp trong flowchart quy trình thực tế.
- Tách số liệu trong hộp thành hai dòng ngắn: số hồ sơ tới bước và số hồ sơ không tiếp tục kèm tỷ lệ.
- Tên bước dài tự xuống tối đa hai dòng; badge được rút gọn có kiểm soát, chi tiết đầy đủ vẫn xem khi bấm hộp/cạnh.
- Nhãn cạnh có nền/halo riêng và nằm trong khoảng trống giữa các hộp; cạnh đi ngược/lặp dùng các làn riêng phía dưới, self-loop nằm phía trên, cạnh bỏ qua cột được vẽ vòng phía trên để không cắt qua hộp ở giữa.
- Rút ngắn nhãn số liệu tiếng Việt/tiếng Anh trong hộp.

## 26.63 — Kết quả Cao cấp trong báo cáo

- Khi tạo báo cáo tổng hợp hoặc tóm tắt quản lý, backend kiểm tra gói của tổ chức tại thời điểm tạo.
- Nếu Cao cấp đang kích hoạt, báo cáo lưu thêm snapshot `premium_process_comparison` gồm Thực trạng hiện tại và Giải pháp từ logic so sánh quy trình chuẩn/thực tế hiện có.
- Nếu Cao cấp chưa kích hoạt, báo cáo thường vẫn tạo bình thường và không lưu section, chỉ số tóm tắt hay hàng CSV Cao cấp; toàn bộ báo cáo không bị khóa.
- Snapshot bất biến: báo cáo cũ không tự thêm phần Cao cấp khi nâng cấp sau này; báo cáo đã tạo lúc có Cao cấp vẫn giữ section đã lưu sau khi hạ gói. Báo cáo cũ không có section vẫn xem/xuất được.
- Báo cáo quản lý: kết luận, chỉ số chính, tối đa 5 vấn đề ưu tiên, giải pháp, tác động dự kiến theo kịch bản 20%, người phụ trách.
- Báo cáo nhân viên: flowchart tái dùng component hiện có trên web; bảng quy trình chuẩn/thực tế/chuyển bước; khác biệt, bằng chứng, nguyên nhân khả thi, giải pháp, tác động dự kiến, người phụ trách và cách đo lại.
- Web, PDF, CSV và JSON dùng cùng snapshot đã lưu. PDF dùng bảng/sơ đồ chữ rõ ràng thay vì vẽ flowchart. CSV có hàng dữ liệu Cao cấp thật; bản nhân viên có thêm bước chuẩn/thực tế, chuyển bước, bằng chứng, nguyên nhân và cách đo lại.
- Thiếu quy trình chuẩn, thiếu dữ liệu sự kiện, thiếu cả hai hoặc báo cáo toàn tổ chức chưa chọn website đều ghi rõ thiếu đầu vào; hệ thống không ghép dữ liệu nhiều website và không bịa kết quả.
- Người phụ trách được lưu theo tên/email tại thời điểm tạo báo cáo, không hiển thị UUID thô trên web/PDF/CSV.
- Việt mặc định, Anh đầy đủ, dùng thuật ngữ “không tiếp tục”, số tiền/tỷ lệ/thời lượng được định dạng dễ đọc.
- Không có migration.

## 26.64 — Sửa mẫu CSV tải về ở Quản lý dữ liệu

- Mẫu cũ dùng cột alias `order_id` và `role` (backend vẫn nhận diện được nhưng không phải tên cột chuẩn), thiếu cột `revenue`, chỉ có một đơn thành công, tên người/vai trò không dấu và file không có UTF-8 BOM nên mở bằng Excel trên Windows dễ lỗi font tiếng Việt.
- Mẫu mới dùng cột chuẩn: `event_id,case_id,activity,timestamp,page_url,resource,resource_role,revenue`.
- `revenue` (giá trị đơn) chỉ điền ở dòng `Order Completed`, các dòng khác để trống; chữ hướng dẫn cột trên trang đã bổ sung ý này ở cả tiếng Việt và tiếng Anh.
- Mẫu gồm 3 case ngắn, 31 sự kiện: đơn thành công trọn vòng đời; thanh toán thất bại (`Payment Failed`) rồi thử lại thành công; đơn đã giao rồi yêu cầu hỗ trợ (`Support Requested`) và hoàn tiền (`Refund Completed`).
- Tên người/vai trò mẫu dùng tiếng Việt có dấu; timestamp kèm múi giờ `+07:00`; file tải về có UTF-8 BOM và xuống dòng CRLF để Excel hiển thị đúng tiếng Việt.
- Đã kiểm chứng nội dung mẫu bằng parser/import validation hiện tại: 31/31 dòng hợp lệ, 0 lỗi, 0 trùng `event_id`, `revenue` chỉ xuất hiện ở `Order Completed`.

## Kiểm chứng

- Backend: `tests/test_reports.py`, `tests/test_pdf_export.py`, `tests/test_process_premium.py` — 62 passed. Sau chỉnh nhãn trạng thái CSV cuối cùng đã chạy lại test Premium snapshot liên quan — passed.
- Test mới bao phủ Cao cấp bật/tắt, snapshot cũ sau nâng/hạ gói, thiếu quy trình chuẩn/sự kiện, báo cáo toàn tổ chức, quản lý/nhân viên và JSON/CSV/PDF.
- Ruff các file backend/test đã sửa: passed.
- Frontend typecheck: passed.
- Frontend build: passed.
- Oxlint toàn frontend: 0 errors, 13 warnings có từ trước ở các file không thuộc batch này.
- Đã quét song ngữ các bề mặt báo cáo quản lý/nhân viên, chỉ số tóm tắt, đánh giá section, flowchart, PDF, CSV và JSON snapshot.
- Batch 26.64: frontend typecheck + build passed; oxlint `src/pages/data.tsx` 0 warnings/errors; backend `tests/test_import_validation.py` + `tests/test_data_import.py` 23 passed.
- Chưa render trực quan trong trình duyệt thật; chưa kiểm tra responsive/light-dark của phần báo cáo Cao cấp và flowchart sau deploy. PDF đã kiểm tra bằng trích xuất text trong test, chưa xem trực quan từng trang.

## Cách áp dụng

1. Giải nén zip đè thư mục `trustcheckout-git2`.
2. Chạy `git status`; dừng nếu thấy `.env` hoặc database.
3. `git add -A`, commit và push một lần.
4. Chờ Render + Vercel deploy xong, tạo báo cáo mới cho website có Cao cấp để kiểm tra; báo cáo cũ sẽ không tự có phần Cao cấp.

Chưa push, chưa deploy, chưa live-verified.
