# Batch 26.79 — Sửa lỗi 500 Khuyến nghị (gộp 26.77 + 26.78 + 26.79)

## Nguyên nhân (đã chứng minh)
Cột `recommendations.source_type` tạo ở migration 0007 là VARCHAR(10)
(SQLAlchemy lấy độ dài theo giá trị dài nhất lúc đó: "bottleneck").
Batch 26.78 thêm nguồn "premium_issue" (13 ký tự), migration 0031 chỉ
đổi CHECK constraint nên PostgreSQL thật chặn insert với lỗi
"value too long for type character varying(10)". SQLite bỏ qua độ dài
VARCHAR nên test local vẫn xanh. Render chạy `alembic upgrade head`
trước khi mở cổng nên /health vẫn OK, chỉ thao tác tạo khuyến nghị
Cao cấp mới 500.

## Đã sửa
- Migration 0032: nới cột lên VARCHAR(20) (cứu database đã chạy 0031).
- Migration 0031 sửa tại chỗ cho cài đặt mới.
- Model khai báo length=20 tường minh.
- Danh sách khuyến nghị không còn 500 vì dữ liệu cũ: components/
  evidence rỗng, thiếu hoặc sai dạng đều hiển thị an toàn.

## Push
1. Giải nén đè lên thư mục trustcheckout-git2.
2. git status (không có .env/database), git add -A,
   commit "Batch 26.79: widen source_type, fix premium recommendations 500",
   git push.
3. Chờ Render deploy xong (migration 0032 tự chạy) và Vercel xong.

## Kiểm tra live
- Trang Khuyến nghị techshop hiện lại danh sách cũ, không còn banner đỏ.
- Bấm Tạo khuyến nghị: thêm tối đa 5 bản nháp huy hiệu Cao cấp.
- Trang Rủi ro: thẻ Đánh giá bổ sung Cao cấp.
- Hành trình: trung vị phiên khác 0 kèm dòng cơ sở (26.77).

## Nếu vẫn lỗi
Render > trustcheckout-api > Logs, chụp đoạn log quanh thời điểm bấm
Tạo khuyến nghị, gồm dòng ERROR/Traceback và dòng cuối của traceback
(tên exception + file:dòng). Không chụp biến môi trường/secret.
