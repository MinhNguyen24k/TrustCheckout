# Batch 26.76 — Xóa khuyến nghị cũ

Batch lẻ trên nền 26.75 đã live. Không có migration. Có sửa cả Backend
và Frontend nên phải chờ cả Render và Vercel.

## Vấn đề

Trang Khuyến nghị tích lũy các dòng **Đã hủy** bên cạnh bản nháp thay
thế, và bấm **Tạo khuyến nghị** trả "0 đã tạo mới · 6 đã bỏ qua" vì 6
bản nháp đang mở đã phủ hết mọi nguồn. Trước batch này không có cách
nào xóa một khuyến nghị.

## Quy tắc xóa

**Xóa từng dòng** — nút **Xóa** đỏ cạnh "Xem chi tiết", có hộp xác nhận:

- Xóa được: **Bản nháp**, **Đã hủy**, **Đã từ chối**.
- Không hiện nút và backend trả 409: **Chờ duyệt**, **Đã duyệt**,
  **Đang thực hiện**, **Đã hoàn thành**. Việc đang chờ/đã duyệt/đang làm
  phải hủy hoặc từ chối qua vòng đời trước; khuyến nghị đã hoàn thành
  được giữ làm bằng chứng công việc đã xong.
- Xóa một **Bản nháp** sẽ giải phóng nguồn của nó: bấm **Tạo khuyến
  nghị** lại sẽ tạo bản mới từ dữ liệu và điểm BPS hiện tại. Đây là
  cách cập nhật một bản nháp cũ.

**Xóa khuyến nghị cũ (n)** — nút ở đầu trang, chỉ hiện khi thật sự có
dòng cũ, số đếm lấy chính xác từ API chứ không đếm trang đang hiện:

- Xóa mọi khuyến nghị **Đã hủy + Đã từ chối** của đúng website đang
  chọn, một lần bấm.
- Không bao giờ xóa hàng loạt Bản nháp hay Đã hoàn thành.
- Hộp xác nhận nêu đúng số lượng từng trạng thái, những gì được giữ,
  không hoàn tác được, và nói rõ việc dọn này **không tự tạo khuyến
  nghị mới** vì các bản nháp đang mở vẫn còn — muốn có bản mới thì xóa
  bản nháp tương ứng rồi tạo lại.

**Quyền:** quyền mới `recommendation.delete`, chỉ **Chủ tổ chức** và
**Quản trị viên** của tổ chức. Người xem và vai trò Chuyên viên phân
tích cũ không thấy nút và backend trả 403. Mã của tổ chức khác hoặc
website khác trả 404.

**Dữ liệu đi kèm:** lịch sử trạng thái và thông báo giao việc bị xóa
cùng khuyến nghị, để chuông không trỏ tới dòng đã mất. Nhật ký hoạt
động của tổ chức ghi lại ai xóa khuyến nghị nào (tiêu đề, trạng thái,
nguồn) hoặc dọn bao nhiêu dòng cũ, trong cùng giao dịch. Báo cáo đã
tạo là bản chụp JSON nên không bị thay đổi.

Thông báo thành công nay lưu dạng dữ liệu nên đổi VI/EN sẽ dịch lại cả
thông báo đang hiện; lỗi xóa được viết lại bằng ngôn ngữ giao diện,
không hiện mã trạng thái thô. Bảng quyền trong Cài đặt có thêm dòng
quyền xóa khuyến nghị.

## Kiểm chứng local

- Backend: 4 test mới (`test_recommendation_delete.py`) — xóa được
  nháp/đã hủy/đã từ chối, 409 cho bốn trạng thái được bảo vệ, lịch sử
  và thông báo bị xóa kèm, nhật ký đúng; dọn hàng loạt chỉ đúng dòng cũ
  của website đang chọn (website khác nguyên vẹn, chạy lại là 0);
  Người xem/Chuyên viên 403, Quản trị viên xóa được, khác website/khác
  tổ chức 404; xóa bản nháp rồi tạo lại ra đúng nguồn đó với mã mới.
- Tổng 51 test khuyến nghị + 18 test cài đặt/tổ chức đạt; Ruff check và
  format sạch.
- Frontend: typecheck, Vite build đạt; oxlint trang Khuyến nghị và lib
  0 cảnh báo/0 lỗi (một cảnh báo cũ trong settings.tsx không liên quan);
  136 khóa chuỗi tiếng Việt khớp đúng 136 khóa tiếng Anh.
- Chưa xem trực quan trong trình duyệt thật, chưa push/deploy/live.

## Alan làm tay

1. Giải nén zip đè `C:\D_Disk\Thuongmaidientu\deploy\trustcheckout-git2`.
2. `git status` — dừng nếu thấy `.env` hoặc database; bình thường chỉ
   thấy các file Backend/Frontend của batch này và `NOTE.md`.
3. `git add -A`, `git commit -m "Batch 26.76 delete old recommendations"`,
   `git push`.
4. Chờ cả Render (backend) và Vercel (frontend) deploy xong. Không có
   migration nên không phải chạy lệnh cơ sở dữ liệu.
5. Kiểm tra live ở trang Khuyến nghị của TechShop:
   - Nút **Xóa khuyến nghị cũ (n)** hiện ở đầu trang với đúng số dòng
     Đã hủy/Đã từ chối; bấm, đọc hộp xác nhận, đồng ý — các dòng Đã hủy
     biến mất, 6 bản nháp và dòng việc khắc phục Cao cấp đã duyệt vẫn còn.
   - Dòng đã duyệt/đang thực hiện/đã hoàn thành không có nút Xóa.
   - Xóa thử một **Bản nháp**, rồi bấm **Tạo khuyến nghị**: phải tạo lại
     đúng 1 khuyến nghị cho nguồn đó, các nguồn còn lại vẫn bị bỏ qua.
   - Vào Cài đặt > Nhật ký hoạt động xem hai dòng xóa/dọn mới.
   - Đổi tiếng Anh, chế độ tối và thu hẹp cửa sổ: nút, hộp xác nhận và
     thông báo không vỡ bố cục, thông báo đang hiện đổi ngôn ngữ theo.
