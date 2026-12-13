# Batch 26.80 — Việt hóa tên bước, ngày giờ, thời lượng; in đậm Cao cấp

Chỉ Frontend, không migration, không đổi logic/điểm số. Deploy chỉ cần Vercel (push vẫn kích hoạt cả hai, Render không đổi gì).

## Đã sửa
- Tên hoạt động dùng chung một bản đồ (`Frontend/src/lib/activityLabels.ts`): Risk (thẻ bổ sung, bước tiếp theo, chuyển đổi chậm nhất), Khuyến nghị, Báo cáo, Process Mining. "Order Confirmed" → "Xác nhận đơn", "Order Packed → Order Delivered" → "Đóng gói → Giao thành công". Hoạt động tùy chỉnh của người dùng giữ nguyên. Tiếng Anh giữ nguyên.
- Thời lượng dễ đọc bằng bộ định dạng chung: 5535,8 phút → "3 ngày 20 giờ" (EN "3d 20h"). Áp dụng cho chuyển đổi chậm nhất ở Risk và bằng chứng điểm nghẽn ở Khuyến nghị. Khối giây của Hành trình giữ nguyên theo quyết định 26.77 cho nhất quán.
- Ngày giờ toàn hệ thống: tiếng Việt luôn dd/MM/yyyy, HH:mm:ss (24 giờ), ví dụ 13/12/2026, 21:07:25; tiếng Anh MM/dd/yyyy, h:mm:ss AM/PM. Không còn phụ thuộc định dạng trình duyệt. Múi giờ tổ chức vẫn được tôn trọng. Chỉ hiển thị, không đổi dữ liệu gửi lên.
- Chữ "Cao cấp"/"Premium" in đậm: huy hiệu trong bảng Khuyến nghị, tiền tố tiêu đề khuyến nghị Cao cấp, tiêu đề thẻ Đánh giá bổ sung Cao cấp, nhãn tab Cao cấp, tiêu đề phần Cao cấp trong Báo cáo web.

## Kiểm chứng
- typecheck + build đạt. Rà soát: không còn định dạng ngày mặc định trình duyệt trong mã.
- Chưa kiểm tra trình duyệt thật/dark mode bằng mắt — Alan kiểm tra sau deploy.

## Push và kiểm tra
1. Giải nén đè lên trustcheckout-git2, git status, git add -A, commit "Batch 26.80: Vietnamese dates, activity labels, human durations, bold Premium", git push.
2. Chờ Vercel deploy xong, Ctrl+F5.
3. Kiểm tra: Risk thẻ bổ sung hiện "Xác nhận đơn", chuyển đổi chậm nhất "Đóng gói → Giao thành công (3 ngày 20 giờ)", lịch sử ngày 13/12/2026, 21:07:25; Khuyến nghị huy hiệu và tiền tố Cao cấp in đậm; thử tiếng Anh và giao diện tối.
