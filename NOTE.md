# Batch 26.81–26.85 (gộp, đẩy một lần)

Dùng zip này thay cho các zip 26.81–26.83 và 26.81–26.84 trước đó.
Giải nén đè vào thư mục trustcheckout-git2, rồi git status, git add -A,
commit, git push. Chờ cả Vercel và Render deploy xong rồi Ctrl+F5.

## 26.85 — Sửa điểm ưu tiên Cao cấp hiển thị sai
Nguyên nhân: backend chấm priority_score trên thang 0–100, nhưng frontend
nhân 100 với mọi điểm <= 1. Điểm thật 0,77 (1/91 đơn bỏ qua Đang giao
hàng) hiển thị thành 77, 0,74 thành 74, 0,63 thành 63, trong khi nhãn
Thấp của backend là đúng. Đã bỏ phép nhân 100; điểm dưới 10 hiển thị
một chữ số thập phân (0,8 / 0,7 / 0,6). Chỉ frontend, không migration.
Typecheck và build frontend đều passed.

## 26.84 — Sửa lỗi đăng nhập/đợi một lúc phải thử lại
Access token 15 phút; backend Render Free thức dậy chậm hơn timeout
15 giây cũ nên gia hạn phiên bị timeout. Đã sửa: đăng nhập/gia hạn chờ
tối đa 60 giây, lỗi tạm thời tự thử lại tối đa 3 lần, gia hạn chủ động
mỗi 12 phút và khi quay lại tab, khóa gia hạn giữa các tab, dữ liệu
trang lỗi tạm thời tự thử lại, đăng nhập chậm hiện thông báo máy chủ
đang khởi động lại. Chỉ frontend, không migration.

## 26.81–26.83
- Ẩn mã kỹ thuật UUID/None trong chi tiết khuyến nghị.
- Ô nhập ngày tiếng Việt dd/mm/yyyy.
- Đổi nhãn Bản nháp thành Chờ xử lý (To do).
