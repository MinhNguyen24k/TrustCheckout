# TrustCheckout batch 26.74 — Ẩn dòng Redis khi hàng đợi kiểm toán không cấu hình

Batch lẻ, chỉ Frontend, không migration, không sửa backend. Batch
26.73 đã live (Tổng quan hiện 43 lượt quét dark pattern đã hoàn
thành; Sức khỏe Bình thường, migration 0030_enterprise_copy), nên
zip này chỉ chứa file thay đổi của 26.74 cộng NOTE này.

## Đã sửa

- Quản trị > Sức khỏe & nhật ký: khi backend báo Redis
  `disabled` (không cấu hình `REDIS_URL` — đúng trạng thái bản
  demo Render), thẻ Sức khỏe hệ thống KHÔNG hiện dòng
  “Redis / hàng đợi kiểm toán: Không bật trong môi trường này”
  nữa. Thẻ chỉ còn Trạng thái, API, Cơ sở dữ liệu, Migration hiện
  tại và Thời điểm kiểm tra; nhật ký thao tác quản trị ở dưới giữ
  nguyên.
- Không giấu sự cố thật: Redis ĐÃ cấu hình thì dòng này luôn hiện
  — Bình thường khi kết nối được, Mất kết nối kèm dòng “Chi tiết
  kỹ thuật” nhỏ khi mất kết nối, và trạng thái chung vẫn Suy giảm
  như batch 26.73. Ngữ nghĩa health ở backend/API không đổi một
  chữ.
- Chuỗi nhãn “Không bật trong môi trường này” / bản tiếng Anh vẫn
  giữ trong bảng nhãn trạng thái dùng chung (phòng khi thành phần
  khác báo disabled sau này), chỉ là dòng Redis không còn render
  ở trạng thái đó. Tiếng Việt/tiếng Anh, sáng/tối, responsive
  theo bố cục sẵn có — chỉ bớt một dòng.

File duy nhất: `Frontend/src/pages/admin.tsx`.

## Kiểm chứng local

- Frontend typecheck (`tsc -b`): đạt.
- Oxlint `src/pages/admin.tsx`: 0 warnings, 0 errors.
- Frontend build (Vite): đạt.
- Backend không đụng tới nên không chạy lại pytest; chưa xem trực
  quan trong trình duyệt thật, chưa live-verified.

## Alan làm tay

1. Giải nén zip đè lên
   `C:\D_Disk\Thuongmaidientu\deploy\trustcheckout-git2`.
2. Chạy `git status`; dừng lại nếu thấy `.env` hoặc database.
   Bình thường chỉ thấy `Frontend/src/pages/admin.tsx` và
   `NOTE.md` thay đổi.
3. `git add -A`,
   `git commit -m "Batch 26.74 hide disabled Redis health row"`,
   `git push`.
4. Chỉ Frontend thay đổi nên chỉ cần chờ Vercel deploy xong
   (Render không cần làm gì, không migration).
5. Kiểm tra live: Quản trị > Sức khỏe & nhật ký không còn dòng
   Redis / hàng đợi kiểm toán; Trạng thái Bình thường, API Đang
   hoạt động, Cơ sở dữ liệu Bình thường, Migration
   `0030_enterprise_copy`, Thời điểm kiểm tra mới, và nhật ký
   thao tác quản trị vẫn nằm ngay dưới. Đổi tiếng Anh + chế độ tối
   xem thẻ không vỡ bố cục.
