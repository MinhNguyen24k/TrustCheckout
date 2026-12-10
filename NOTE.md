# Batch 26.62 — Flowchart quy trình thực tế không dính chữ

## Thay đổi
- Tăng kích thước hộp bước và khoảng cách ngang giữa các hộp trong flowchart quy trình thực tế.
- Tách số liệu trong hộp thành hai dòng ngắn: số hồ sơ tới bước và số hồ sơ không tiếp tục kèm tỷ lệ.
- Tên bước dài tự xuống tối đa hai dòng; badge được rút gọn có kiểm soát, chi tiết đầy đủ vẫn xem khi bấm hộp/cạnh.
- Nhãn cạnh có nền/halo riêng và nằm trong khoảng trống giữa các hộp; cạnh đi ngược/lặp dùng các làn riêng phía dưới, self-loop nằm phía trên, cạnh bỏ qua cột được vẽ vòng phía trên để không cắt qua hộp ở giữa.
- Rút ngắn nhãn số liệu tiếng Việt/tiếng Anh trong hộp.
- Không đổi backend, logic phân tích hay website demo.

## Kiểm chứng
- Frontend typecheck: passed.
- Frontend build: passed.
- Oxlint hai file đã sửa: 0 warnings/errors.
- Đã render SSR component với dữ liệu mẫu tương tự ảnh Alan để kiểm tra cấu trúc/tọa độ nhãn; chưa chụp/render trực quan trong trình duyệt thật, cần kiểm tra responsive và light/dark sau deploy.

## Cách áp dụng
1. Giải nén zip đè thư mục `trustcheckout-git2`.
2. Chạy `git status`; dừng nếu thấy `.env` hoặc database.
3. Commit và push một lần, chờ Vercel deploy rồi kiểm tra tab Cao cấp.

Chưa push, chưa deploy, chưa live-verified.
