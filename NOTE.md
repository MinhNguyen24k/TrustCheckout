# Batch 26.26 — Làm nổi bật khung tổ chức trong chi tiết người dùng

Gộp cả batch 26.20–26.25 (cùng file admin.tsx), chỉ cần dùng bản này.

- Người dùng đã có tổ chức: khung "Tổ chức của người dùng" được viền
  nhấn màu chính + nền nhạt để admin gán gói ngay tại đó.
- Chưa có tổ chức nào: khung "Tạo tổ chức & gán gói" được nhấn tương tự.
- Chỉ đổi trình bày, không đổi logic, không migration, không sửa backend.

Kiểm chứng: tsc pass, vite build pass, oxlint 0 warnings/0 errors.
Chưa kiểm chứng trực tiếp trên trình duyệt/live.

Giải nén đè lên thư mục repo, kiểm tra git status không có .env/database,
rồi commit và push.
