# Batch 26.86 — Sửa phiên đăng nhập bị kẹt "Authentication required"

Giải nén đè vào trustcheckout-git2, git status, git add -A, commit, push.
Chờ Render deploy xong (có migration 0033 tự chạy khi khởi động như các
batch trước) và Vercel deploy xong, rồi Ctrl+F5 mọi tab TrustCheckout
đang mở và đăng nhập lại một lần.

Nguyên nhân: refresh token xoay vòng — mỗi lần gia hạn, token cũ bị
hủy và cookie mới được gửi về. Nếu phản hồi gia hạn bị mất (timeout,
backend khởi động lại lúc deploy) hoặc một tab khác gia hạn trước,
trình duyệt còn giữ token cũ đã bị hủy nên mọi trang báo
Authentication required, bấm Thử lại cũng không qua được.

Đã sửa:
- Backend ghi lý do hủy phiên (migration 0033, cột revoked_reason).
  Token vừa bị hủy do xoay vòng trong 120 giây được gia hạn tiếp
  thay vì bị từ chối. Đăng xuất, đăng xuất mọi nơi và đặt lại mật
  khẩu vẫn hủy ngay, không có thời gian ân hạn.
- Frontend: gia hạn bị từ chối thì kiểm tra lại phiên một lần nữa
  (tab khác có thể vừa gia hạn xong); phiên thật sự hết thì tự về
  trang đăng nhập thay vì hiện thẻ lỗi ở mọi trang; thông báo hết
  phiên hiển thị tiếng Việt.

Kiểm chứng local: 33 test auth passed (gồm test ân hạn 120 giây và
test hết ân hạn bị từ chối, đăng xuất không ân hạn), Ruff sạch,
migration render SQL PostgreSQL đúng, frontend typecheck/build passed.
Chưa kiểm chứng live sau deploy.
