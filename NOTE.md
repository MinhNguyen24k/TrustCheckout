# Batch 26.35 — Bỏ nhãn Sample

- Bỏ nhãn "Sample" trên thẻ gói ở trang giá (landing) và trang Gói & Thanh toán.
- Bỏ copy `sample` không còn dùng trong landingCopy/billing.
- Admin: đổi chữ "Gói mẫu/Sample plans" thành "Gói mặc định/Built-in plans" trong ghi chú không xóa được gói mặc định.
- Không sửa backend/migration; cờ is_sample trong dữ liệu giữ nguyên (chỉ không hiển thị nhãn).

Kiểm chứng: tsc -b pass, vite build pass (dist đã xóa), oxlint 4 file 0 warnings/errors. Chưa kiểm chứng live/trình duyệt.

Giải nén đè lên trustcheckout-git2, git add -A, commit, push.
