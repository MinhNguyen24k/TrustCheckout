# Batch 26.47 — Tăng tốc tải Khai phá quy trình

Nguyên nhân: trang gọi 6 endpoint (dfg, variants, bottlenecks,
conformance, insights, case-times); mỗi endpoint đều tính lại toàn
bộ Process Mining. Ngoài ra biểu đồ chấm tải sự kiện thô theo trang
100 dòng ngay khi mở trang, dù đang ở tab Tổng quan.

Thay đổi:
- Thêm endpoint `process-mining/summary`: tính một lần, trả đủ 6
  phần với cùng số liệu. Các endpoint cũ giữ nguyên để tương thích.
- Trang chỉ gọi 1 request summary thay vì 6 request.
- Sự kiện thô của biểu đồ chấm chỉ tải khi mở tab Sơ đồ quy trình;
  dòng thời gian đơn chỉ tải ở tab Tuân thủ & đơn hàng.
- `Frontend/src/lib/api.ts` là bản tích lũy, gồm cả sửa batch 26.46
  chưa push; áp zip này sau/cùng 26.46 không làm mất sửa đó.

Kiểm chứng:
- pytest `tests/test_process_mining.py`: 18 passed.
- Đo cục bộ 700 sự kiện: 1 lần tính 0,056 giây; 6 lần tính
  0,417 giây (chưa gồm truy vấn database/mạng/Render).
- Ruff sạch; `tsc -b`, `vite build`, oxlint 2 file frontend pass.
- Chưa kiểm chứng live sau push.
