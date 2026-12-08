# Batch 26.15 — Nhật ký admin hiển thị tên đối tượng thay cho ID

## Vấn đề
Alan: cột "Đối tượng" trong Nhật ký thao tác quản trị hiện `user
(be6225de)` — đó là loại đối tượng (user) + 8 ký tự đầu của UUID,
không phải tên, đọc không hiểu là ai.

## Thay đổi
- `Backend/app/services/admin_service.py` — `list_admin_actions` giờ
  trả thêm `entity_label` và `entity_sublabel` cho mỗi dòng:
  - user → tên (dòng chính) + email (dòng nhỏ bên dưới).
  - organization → tên tổ chức.
  - plan → tên gói (kèm mã gói nếu khác tên).
  - subscription → mã gói + tên tổ chức.
  - Loại khác hoặc không tra được tên → giữ nguyên dạng cũ
    `loại (8 ký tự đầu của id)`.
  - Tên ưu tiên lấy từ `detail` đã ghi lúc thực hiện thao tác (kể cả
    khi đối tượng đã bị xoá sau đó, nhật ký vẫn đúng như lúc ghi);
    nếu `detail` không có tên thì tra dòng hiện tại trong DB.
- `Frontend/src/lib/types.ts` — `AdminActionLogEntry` thêm
  `entity_label`, `entity_sublabel`.
- `Frontend/src/pages/admin.tsx` — cột Đối tượng hiển thị tên +
  dòng phụ nhỏ bên dưới (cùng kiểu với cột người thực hiện trong
  nhật ký của trang Cài đặt); khi không có tên thì hiển thị dạng cũ.
- `Backend/tests/test_admin.py` — thêm test: cấp quyền admin cho một
  user thì dòng nhật ký ghi tên + email của user đó; xoá user đó xong
  thì dòng cấp quyền vẫn hiện email (lấy từ `detail` đã ghi), dòng tạo
  user vẫn giữ nguyên tên. Mở rộng test plan_updated: `entity_label`
  là "Starter".

## Ví dụ sau khi đổi
- Trước: `user (be6225de)`
- Sau: `Test User` (dòng dưới: email của user đó); gói thì hiện
  `Starter`, tổ chức thì hiện tên tổ chức.

## Không đổi
- Không thêm migration: tên tính lúc đọc nhật ký từ `detail` có sẵn
  và các bảng hiện có, không đổi model hay bảng nào.
- Các nhật ký cũ tự động hiển thị tên theo cùng quy tắc (tên lấy từ
  `detail` đã ghi từ trước).

## Kiểm chứng
- Backend `pytest tests/test_admin.py`: 54 passed (gồm test mới).
- `ruff check` + `ruff format --check` trên 2 file backend đổi: pass.
- Frontend `tsc -b` + `npm run build`: pass; `oxlint` trên 2 file
  đổi: 0 lỗi, 0 cảnh báo.
- Chưa kiểm chứng live trên Render (cần push + deploy rồi mở trang
  Admin → Nhật ký thao tác quản trị).

## Cách đẩy
1. Giải nén đè lên `C:\D_Disk\Thuongmaidientu\deploy\trustcheckout-git2`.
2. `git status` → thấy 4 file trên đổi.
3. `git add -A`, `git commit -m "Admin log shows target names"`,
   `git push`.
4. Render tự deploy backend, Vercel tự deploy frontend. Xong mở trang
   Admin → Nhật ký thao tác quản trị xem tên đối tượng.
