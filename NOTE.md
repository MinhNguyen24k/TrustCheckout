# Batch 26.46–26.52 gộp — Process Mining Cao cấp tinh gọn

Áp một lần lên bản đã push commit 9684800 (batch 26.45). Zip này lấy bản mới nhất của từng file từ các batch 26.46 đến 26.52, thay cho việc giải nén 7 zip lẻ theo thứ tự. Nếu đã áp/push một phần các batch lẻ thì không áp lại zip gộp này.

Kiểm chứng đã ghi trong từng batch: pytest process_premium/process_mining đạt (batch 26.52: 28 passed), ruff sạch, tsc + vite build + oxlint pass. Chưa kiểm chứng live/trình duyệt sau push. Không có migration mới trong 26.46–26.52.

---

## Nguồn: trustcheckout-batch26-46-premium-load-fix.zip

# Batch 26.46 — Sửa lỗi tải tab Cao cấp

Nguyên nhân: batch 26.45 đổi service trả `premium_enabled` nhưng file schema `Backend/app/schemas/process_premium.py` bị sót khỏi zip, nên backend live vẫn đòi trường `level` cũ và endpoint overview lỗi 500, frontend hiện lỗi đỏ.

Sửa:
- Đưa `Backend/app/schemas/process_premium.py` (đã đổi sang `premium_enabled`) vào zip.
- Frontend tương thích backend cũ trả `level`, và coi 403 (chưa kích hoạt) là trạng thái chưa kích hoạt/nâng cấp thay vì lỗi tải dữ liệu. Lỗi thật khác vẫn báo rõ.

Kiểm chứng: pytest test_process_premium 10 passed; ruff sạch; tsc + vite build pass; oxlint api.ts 0 lỗi. Chưa kiểm chứng live sau push.


---

## Nguồn: trustcheckout-batch26-47-process-mining-speed.zip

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


---

## Nguồn: trustcheckout-batch26-48-premium-display-fix.zip

# Batch 26.48 — Sửa hiển thị/logic tab Cao cấp Khai phá quy trình

## Nguyên nhân
- Hành trình theo nhóm áp dụng tách phiên 30 phút cho toàn bộ vòng đời đơn. Các bước xác nhận/đóng gói/giao hàng/hoàn tiền/hỗ trợ cách nhau nhiều giờ/ngày nên một đơn bị tách thành nhiều phiên; đoạn giao thành công bị xếp là phiên rớt và tổng phiên bị thổi phồng.
- Quy trình chuẩn mặc định lấy thứ tự hoạt động theo dữ liệu/tần suất nên Order Shipped có thể đứng trước Order Packed/Order Confirmed; ô hoạt động hiện tên kỹ thuật tiếng Anh.

## Đã sửa
- Chỉ tính phiên hành trình từ sự kiện mua hàng; loại bước sau mua khỏi tách phiên/phiên rớt.
- Phiên có Order Completed được coi là hoàn tất, kể cả dữ liệu nguồn thiếu bước trung gian.
- Quy trình chuẩn mặc định theo thứ tự: Xem sản phẩm → Thêm vào giỏ hàng → Bắt đầu thanh toán → Khởi tạo thanh toán → Hoàn tất đơn hàng → Xác nhận đơn → Đóng gói → Đang giao hàng → Giao thành công. Bước nhánh không tự đưa vào quy trình chuẩn.
- Tên hoạt động hiển thị theo VI/EN; giá trị lưu vẫn là tên chuẩn để backend nhận diện.
- Ghi chú hành trình VI/EN giải thích rõ phạm vi tính phiên.

## Kiểm chứng
- `PYTHONPATH=. .venv/bin/pytest tests/test_process_premium.py -q`: 10 passed.
- Ruff file backend/test đã sửa: sạch.
- Frontend `npx tsc -b`, `npx vite build`, `npx oxlint src/components/ProcessMiningPremium.tsx`: pass, 0 warnings/errors; `dist` đã xóa.
- Chưa kiểm chứng live sau push.

Áp zip này sau các batch 26.46–26.47 nếu chưa áp.


---

## Nguồn: trustcheckout-batch26-49-premium-simple.zip

# Batch 26.49 — Đơn giản hóa tab Cao cấp Khai phá quy trình

Áp sau các batch 26.46–26.48 nếu chưa áp.

- Không bắt xác nhận quyền sở hữu website trước khi tạo khóa hoặc nhận sự kiện thu dữ liệu tự động.
- Vẫn kiểm tra khóa bí mật, gói cao cấp đang bật, Origin/Referer nếu có và bắt buộc `page_url` thuộc đúng tên miền website đã khai báo hoặc tên miền con.
- Giới hạn: khóa nằm trong đoạn mã gắn website nên nếu bị lộ, người khác có thể giả mạo yêu cầu; hãy tạo khóa mới hoặc thu hồi khóa cũ khi nghi ngờ lộ.
- Tab Cao cấp mở đầu chỉ hiện tóm tắt ngắn; từng tính năng thu gọn, bấm để mở một mục tại một thời điểm. Dữ liệu cảnh báo/hành trình/tác động dark pattern chỉ tải khi mở mục tương ứng.
- Giữ đủ chức năng, VI/EN và trạng thái Đã kích hoạt/Chưa kích hoạt.

Kiểm chứng: pytest `test_process_premium.py` 10 passed; Ruff sạch; `tsc -b`, Vite build và oxlint pass. Chưa kiểm chứng live/trình duyệt sau push.


---

## Nguồn: trustcheckout-batch26-50-premium-one-action.zip

# Batch 26.50 — Tab Cao cấp một thao tác

Áp sau các batch 26.46–26.49 (file trong zip này là bản tích lũy của
`Frontend/src/components/ProcessMiningPremium.tsx`).

## Thay đổi
- Luồng chính chỉ một thao tác: đã có dữ liệu thì bấm **Phân tích ngay**,
  hệ thống tự rà soát cảnh báo (ngưỡng mặc định), tính hành trình khách,
  mô phỏng mặc định giảm 20% thời gian chờ ở chuyển đổi nghẽn nhất và
  đối chiếu tác động dark pattern, rồi hiện 4 kết luận dễ hiểu kèm bước
  tiếp theo (VI/EN). Không phải điền biểu mẫu hay cấu hình trước.
- Chưa có dữ liệu: hướng dẫn ngắn chọn một trong hai cách — nhập CSV ở
  Quản lý dữ liệu, hoặc tạo mã thu dữ liệu gắn vào website — rồi quay lại
  bấm Phân tích ngay.
- SLA / chi phí / người chịu trách nhiệm / giao việc khắc phục và chi tiết
  từng mục nằm trong **Tùy chọn nâng cao (không bắt buộc)**, mặc định thu
  gọn; bỏ qua vẫn phân tích đầy đủ.
- Gói chưa kích hoạt: hiện giải thích + nút nâng cấp, không gọi endpoint
  bị khóa. Số liệu đều từ dữ liệu thật; mô phỏng và doanh thu có thể mất
  ghi rõ là ước tính, dark pattern chỉ là trùng vị trí quan sát được.

## Kiểm chứng
- pytest `tests/test_process_premium.py`: 10 passed; ruff sạch.
- Frontend `tsc -b`, `vite build`, oxlint file đã sửa: pass, 0 warnings/errors;
  `dist` đã xóa. Không có thay đổi backend/migration.
- Chưa kiểm chứng live/trình duyệt sau push.

## File
- `Frontend/src/components/ProcessMiningPremium.tsx`
- `NOTE.md`


---

## Nguồn: trustcheckout-batch26-51-premium-fast-simple.zip

# Batch 26.51 — Premium nhanh, tiện, chính xác

Áp sau các batch 26.46–26.50 nếu chưa áp; các file trong zip là bản tích lũy.

- Cốt lõi Cao cấp chỉ gồm thu dữ liệu tự động, cảnh báo bất thường, tác động dark pattern lên bước rớt, kết luận và tối đa 3 việc tiếp theo kèm bằng chứng số liệu thật.
- Khác biệt rõ với Process Mining thường: phần thường xem dữ liệu đã nhập; Cao cấp tự thu dữ liệu mới, tự cảnh báo khi bất thường và lượng hóa tác động dark pattern/doanh thu có thể mất khi có dữ liệu doanh thu thật.
- Màn hình chính chỉ còn trạng thái dữ liệu, nút **Phân tích ngay**, kết luận quan trọng nhất và việc tiếp theo. Phân tích một chạm chỉ chạy cảnh báo + tác động dark pattern.
- Hành trình nhóm/phiên, mô phỏng, giao việc và SLA/chi phí/người phụ trách chỉ nằm trong **Xem chi tiết → Công cụ bổ sung**, từng mục thu gọn; không bắt cấu hình.
- Thiếu doanh thu hoặc dữ liệu thì ghi rõ chưa đủ dữ liệu, không suy diễn.
- Sửa độ chính xác: hoàn tiền chỉ tính trên đơn đã hoàn tất; rớt bước tính theo phiên mua hàng đúng thứ tự phễu; cảnh báo cũ không còn đúng điều kiện được đóng khi phân tích lại; doanh thu trung bình tính một lần cho mỗi đơn; đơn chỉ tính rớt sau bước nếu chưa hoàn tất từ bước đó trở đi; tiết kiệm mô phỏng không vượt tổng chờ của chuyển đổi đang xét.
- Overview bổ sung trạng thái dữ liệu thật: số sự kiện, số đơn/phiên gốc và thời điểm sự kiện mới nhất.

Kiểm chứng: pytest `test_process_premium.py` 10 passed; Ruff sạch; `tsc -b`, Vite build và oxlint pass 0 warnings/errors; `dist` đã xóa. Chưa kiểm chứng live/trình duyệt sau push. Không migration.


---

## Nguồn: trustcheckout-batch26-52-process-mining-difference.zip

# Batch 26.52 — Làm rõ khác biệt Process Mining thường và Cao cấp

Áp sau các batch 26.46–26.51 nếu chưa áp (file trong zip là bản tích lũy).

- Mô tả đầu trang nói rõ: phần thường xem dữ liệu đã nhập (CSV) — sơ đồ, điểm nghẽn, nhân sự, tuân thủ; tab Cao cấp dữ liệu tự chảy về từ website của người dùng, cảnh báo bất thường, việc cần làm ngay (VI/EN).
- Tổng quan thường đổi thành "Tóm tắt từ dữ liệu đã nhập", ghi rõ nguồn dữ liệu; bỏ khối dark pattern và khuyến nghị dark pattern lặp lại ở Tổng quan — phần đó chỉ còn ở tab Cao cấp.
- Ghi chú thu dữ liệu tự động: gắn mã vào website của chính người dùng đã chứng minh quyền quản trị, không cần xác thực riêng; hệ thống kiểm tra khóa và tên miền khớp website đã khai báo.

Kiểm chứng: pytest test_process_premium + test_process_mining 28 passed; ruff sạch; tsc + vite build + oxlint pass. Chưa kiểm chứng live/trình duyệt sau push. Không migration.
