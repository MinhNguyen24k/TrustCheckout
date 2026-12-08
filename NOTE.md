# Batch 26.18 — SePay Live: nhận diện tài khoản ảo VA của BIDV

Khi chuyển SePay sang Live với tài khoản BIDV cá nhân, khách chuyển tiền vào
số tài khoản ảo (VA, bắt đầu bằng 96247), không chuyển vào số tài khoản chính.
Webhook của SePay khi đó gửi `accountNumber` là số tài khoản chính và
`subAccount` là số VA. Code cũ chỉ so `accountNumber` với
`SEPAY_ACCOUNT_NUMBER` (số VA hiện trên QR) nên giao dịch thật sẽ bị từ chối
"Order not found" và gói không được kích hoạt.

Batch này chấp nhận khớp một trong hai trường `accountNumber` hoặc
`subAccount`. Thêm test `test_webhook_bidv_virtual_account`.
Không migration, không đổi giao diện.

Kiểm chứng: pytest tests/test_sepay.py -k webhook: 13 passed.
