# Batch 26.37 — Process Mining chia tab ngang

- Trang Khai phá quy trình chia thành 6 tab hàng ngang: Tổng quan, Sơ đồ quy trình, Điểm nghẽn & lặp lại, Nhân sự & bàn giao, Tuân thủ & đơn hàng, So sánh trước/sau.
- Chọn website/bộ dữ liệu vẫn ở trên cùng; tab đang chọn được làm nổi bật; thanh tab cuộn ngang trên màn hình hẹp, không tràn trang.
- Giữ nguyên mọi dữ liệu và chức năng: Tổng quan gồm chỉ số, kết luận/khuyến nghị và dark pattern trùng bước; Sơ đồ gồm sơ đồ thực tế, biến thể, biểu đồ chấm; Điểm nghẽn gồm nút thắt, thời gian xử lý đơn, lặp lại; Nhân sự gồm tải việc và bàn giao; Tuân thủ gồm đơn bất thường, độ phù hợp và từng đơn; So sánh giữ nguyên.
- Sửa tiêu đề sơ đồ bị ngược ngôn ngữ (VI/EN).
- Không sửa backend, không migration. Giữ nguyên thay đổi batch 26.35 và 26.36 chưa push (file này đã gồm phần 26.36).
- Kiểm chứng: tsc -b pass, vite build pass (dist đã xóa), oxlint 0 warnings/errors. Chưa kiểm chứng live/trình duyệt.
- Giải nén đè lên thư mục repo, kiểm tra git status không có .env/database rồi commit/push.
