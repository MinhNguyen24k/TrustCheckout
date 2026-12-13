# Batch 26.77 + 26.78 (gộp, một lần push)

Zip này gộp **26.77** (trung vị thời gian phiên chỉ tính phiên có
từ 2 sự kiện) và **26.78** (nối Cao cấp vào Rủi ro + Khuyến nghị).
Nếu bạn đã push 26.77 rồi thì giải nén đè vẫn an toàn — các file
26.77 giống hệt bản đã push. Có **migration 0031** (mở rộng loại
nguồn khuyến nghị `premium_issue`); Render chạy migration khi
deploy như các batch trước, không cần thao tác tay thêm.

## 26.78 làm gì

- **Khuyến nghị:** tổ chức có Cao cấp, khi bấm “Tạo khuyến nghị”,
  được thêm tối đa **5 bản nháp** từ vấn đề Thực trạng hiện tại
  ưu tiên nhất (điểm ưu tiên từ 40). Mỗi dòng có huy hiệu “Cao cấp”,
  bằng chứng đầy đủ, kịch bản giả định giảm 20% ghi rõ là kịch bản
  (không cộng dồn các bước lồng nhau), người phụ trách lấy từ quy
  trình chuẩn nếu còn là thành viên. BPS-1.0 giữ nguyên công thức;
  ánh xạ mới: I = 0,7·điểm ưu tiên Cao cấp + 0,3·điểm tiền
  (tiền kịch bản / giá trị đơn trung bình, trần 100) khi có dữ liệu
  tiền, R = TRS mới nhất, F = đơn bị ảnh hưởng / tổng đơn,
  C cố định theo loại vấn đề.
- **Rủi ro:** tổ chức Cao cấp có thêm thẻ “Đánh giá bổ sung Cao
  cấp” (số vấn đề lệch quy trình, bước vượt SLA, đơn bỏ qua bước
  chuẩn, bước ngoài chuẩn, chuyển đổi ngược/lặp, vấn đề ưu tiên
  nhất). Phần này **không tính vào điểm TRS** để điểm vẫn so sánh
  được giữa mọi gói.
- **Gói Free giữ nguyên tuyệt đối:** TRS, BPS, số khuyến nghị tạo
  ra không đổi; Rủi ro/Khuyến nghị không bị khóa sau Cao cấp.
- Chưa khai báo quy trình chuẩn hoặc chưa có dữ liệu sự kiện:
  khuyến nghị thường vẫn tạo, thông báo nói rõ vì sao chưa có
  dòng Cao cấp. Việc khắc phục Cao cấp đang mở cho cùng điểm
  nghẽn sẽ chặn dòng trùng.

## Cảnh báo trước khi bấm trên live (techshop Enterprise)

Lần đầu bấm “Tạo khuyến nghị” sau khi deploy, techshop sẽ có thêm
tới 5 bản nháp Cao cấp mới. **Đừng bấm lần đầu ngay trên máy quay**
nếu chưa muốn số liệu đổi; bấm thử trước, xem các dòng mới, và nếu
muốn BPS mới nhất thì xóa bản nháp cũ trước khi tạo lại. Tính lại
điểm rủi ro sẽ hiện thẻ bổ sung Cao cấp.

## Push và kiểm tra

1. Giải nén đè lên `trustcheckout-git2`, `git status` (không có
   `.env`/database), `git add -A`, commit
   “Batch 26.77+26.78: median session + premium risk/recommendations”,
   `git push`.
2. Chờ Render deploy xong (migration 0031) và Vercel xong.
3. Kiểm tra: Khuyến nghị ở techshop → Tạo khuyến nghị → thấy dòng
   huy hiệu Cao cấp + thông báo đã gồm khuyến nghị Cao cấp;
   Rủi ro → Tính điểm → thẻ Đánh giá bổ sung Cao cấp, điểm TRS
   không đổi vì phần bổ sung; tổ chức Free tạo khuyến nghị và tính
   rủi ro như cũ, không có thẻ Cao cấp; thử tiếng Anh và giao diện
   tối; Hành trình trung vị phiên khác 0 kèm dòng cơ sở (26.77).

Câu nói khi bảo vệ: “Cao cấp không thay điểm TRS; nó bổ sung đánh
giá lệch quy trình và đưa tối đa năm vấn đề ưu tiên nhất vào danh
sách khuyến nghị chấm BPS, chỉ cho tổ chức có Cao cấp, còn gói
Free giữ nguyên.”

Kiểm chứng local: test mới 26.78 đạt 3/3; bộ liên quan
(recommendations/risk/premium/reports/journey) 137 đạt, 1 fail cũ
không liên quan (`test_funnel_cross_org_and_wrong_scope_is_404`,
tạo website thứ hai trái quy tắc 1 website/tổ chức); Ruff sạch;
frontend typecheck + build đạt. Chưa kiểm tra trình duyệt thật/live.
