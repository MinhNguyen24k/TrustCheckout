# Batch 26.40 — Hiện rõ cách xác định dark pattern

## Thay đổi
- Thêm component dùng chung `Frontend/src/components/DarkPatternMethod.tsx`:
  mục "Cách xác định dark pattern" / "How dark patterns are determined".
- Hiện ở đầu trang Kiểm toán website (`audits.tsx`) và trang Phát hiện
  Dark Pattern (`findings.tsx`), trước khi người dùng quét/xem phát hiện.
- Nội dung (VI/EN đầy đủ, theo ngôn ngữ giao diện):
  - Quét mã HTML của trang đang hiển thị (nội dung + cấu trúc: ô tích
    sẵn, lựa chọn chọn sẵn); phần tử ẩn không bị quét.
  - Ảnh chụp màn hình chỉ lưu làm bằng chứng, không phân tích ảnh.
  - 15 quy tắc thuộc 7 loại (Khan hiếm, Gấp gáp, Lén lút, Ép buộc hành
    động, Đánh lạc hướng, Bằng chứng xã hội, Cản trở) kèm ví dụ điều
    kiện gắn cờ, ví dụ "chỉ còn 1–10 sản phẩm", đếm ngược, tích sẵn,
    phí phát sinh lúc thanh toán.
  - Mỗi phát hiện lưu câu chữ khớp, vị trí, lý do gắn cờ, độ tin cậy.
  - Giới hạn: kết quả là tín hiệu nghi ngờ, có thể báo nhầm (kho thật
    chỉ còn 4 sản phẩm) hoặc bỏ sót khi diễn đạt khác; người dùng xem
    bằng chứng rồi xác nhận / bác bỏ / báo sai.
- Không sửa backend, không migration. Giữ nguyên thay đổi 26.35–26.39
  chưa push (file audits.tsx/findings.tsx trong zip này là bản hiện tại
  của thư mục làm việc).

## Kiểm chứng
- `npx tsc -b` pass; `npx vite build` pass (dist đã xóa);
  oxlint 3 file: 0 warnings/errors.
- Chưa kiểm chứng live/trình duyệt.

## Áp dụng
Giải nén đè lên thư mục repo (trustcheckout-git2), kiểm tra git status
không có .env/database, commit rồi push như thường lệ.
