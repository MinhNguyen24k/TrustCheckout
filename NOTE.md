# Batch 26.81 + 26.82 + 26.83 (gộp, push một lần)

- 26.81: ẩn mã UUID/None trong chi tiết khuyến nghị.
- 26.82: ô ngày dd/mm/yyyy (VI) / mm/dd/yyyy (EN), cả ô sửa gói đăng ký ở Quản trị.
- 26.83: đổi nhãn trạng thái khuyến nghị "Bản nháp" → "Chờ xử lý" (EN: Draft → To do) trên bảng, cửa sổ chi tiết, lịch sử, báo cáo web/PDF, nhật ký hoạt động, mô tả quyền ở Cài đặt, thông điệp xóa/dọn. "Chờ duyệt" giữ nguyên. Giá trị nội bộ `draft` không đổi, không migration, không đổi API/logic; báo cáo cũ hiển thị nhãn mới vì nhãn tra tại thời điểm vẽ/xuất. Email/thông báo không chứa nhãn này.

Kiểm chứng: typecheck + build đạt; test xuất PDF 17 đạt; Ruff sạch; rà soát không còn "Bản nháp" trong mã giao diện/backend.

Alan: giải nén đè trustcheckout-git2 → git status → git add -A → commit → git push → chờ Vercel và Render (backend chỉ đổi chữ trong PDF/nhật ký) → Ctrl+F5 → bảng Khuyến nghị hiện huy hiệu "Chờ xử lý", mở chi tiết kiểm tra lịch sử và ô hạn dd/mm/yyyy, thử tiếng Anh "To do", xuất thử PDF báo cáo.
