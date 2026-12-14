# Batch 26.86–26.87 — Sửa phiên đăng nhập + xóa báo cáo

Giải nén đè vào trustcheckout-git2, git status, git add -A, commit, push.
Chờ Render deploy xong (migration 0033 tự chạy khi khởi động) và
Vercel deploy xong, rồi Ctrl+F5 mọi tab TrustCheckout đang mở và
đăng nhập lại một lần.

26.86 — Phiên đăng nhập bị kẹt "Authentication required": refresh
token xoay vòng, phản hồi gia hạn bị mất hoặc tab khác gia hạn trước
thì trình duyệt giữ token cũ đã bị hủy. Nay token vừa xoay vòng
trong 120 giây được gia hạn tiếp (migration 0033 ghi lý do hủy
phiên); đăng xuất / đăng xuất mọi nơi / đặt lại mật khẩu vẫn hủy
ngay. Phiên thật sự hết thì tự về trang đăng nhập, thông báo tiếng
Việt.

26.87 — Xóa báo cáo: mỗi dòng báo cáo có nút Xóa cạnh Xem chi tiết,
có hộp xác nhận. Chỉ chủ sở hữu / quản trị viên tổ chức xóa được,
backend kiểm tra quyền và ghi nhật ký hoạt động report.deleted.
Xóa là vĩnh viễn, không khôi phục được nội dung bản lưu.

Kiểm chứng local: 33 test auth + test xóa báo cáo passed, Ruff sạch,
frontend typecheck/build passed. Chưa kiểm chứng live sau deploy.
