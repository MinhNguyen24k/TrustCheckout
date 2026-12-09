# Batch 26.36 — Process Mining polish

- Sơ đồ quy trình: "traces/events" -> "chuỗi/sự kiện" (EN giữ nguyên), nhãn chờ trên cạnh và chi tiết bước/đường nối dùng định dạng thời gian dễ đọc.
- Biểu đồ chấm: tên hoạt động ở chú thích và tooltip theo ngôn ngữ giao diện; trục thời gian định dạng ngày/giờ/phút.
- Bảng nhân sự: vai trò Warehouse/Sales/Delivery/Support dịch thành Kho/Kinh doanh/Giao hàng/Hỗ trợ (và ngược lại khi EN); vai trò lạ giữ nguyên.
- Thời gian: định dạng ngày/giờ/phút/giây (vd 10031m -> 6 ngày 23 giờ) cho đơn bất thường, nút thắt, thời gian xử lý đơn, so sánh trước/sau, timeline.
- Bảng nút thắt: trung vị/trung bình/nhỏ nhất/lớn nhất hiển thị dạng thời gian dễ đọc, bỏ số thập phân dài; độ phù hợp hiển thị phần trăm 1 chữ số thập phân.
- Tiêu đề dark pattern đã xác nhận dịch tiếng Việt khi khớp chính xác; sửa vài chuỗi EN còn tiếng Việt và ngược lại.
- Không sửa backend, không migration. Không chồng file với batch 26.35.

Kiểm chứng: tsc -b pass, vite build pass (dist đã xóa), oxlint 5 file 0 warnings/errors. Chưa kiểm chứng live/trình duyệt.
