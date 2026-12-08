# Batch 26.7 — Sửa lỗi 500 khi đăng nhập bằng Google (thiếu thư viện `requests`)

## Triệu chứng

Sau khi bật đăng nhập Google (Client ID đã có trên Vercel và Render),
bấm nút "Đăng nhập bằng Google" thì trang login báo đỏ
"Internal server error" thay vì đăng nhập được.

## Nguyên nhân

Backend xác minh ID token của Google bằng `google-auth`, nhưng hàm đó
dùng `google.auth.transport.requests` — và thư viện `requests` không
hề có trong `pyproject.toml`. `google-auth` không khai báo `requests`
là dependency bắt buộc, còn phần còn lại của backend chỉ dùng `httpx`
nên từ trước tới giờ không có gì kéo `requests` về. Kết quả: ngay lần
đầu gọi `verify_google_id_token`, lệnh import `requests` đã nổ
`ImportError`, mà code chỉ bắt `ValueError` nên lỗi này thành 500
trần trụi.

Vì sao test không bắt được: các test Google login đều mock hẳn
`verify_google_id_token` nên hàm thật không bao giờ chạy trong test.

Đã xác minh bằng cách gọi thử `POST /api/v1/auth/google` với token
giả lên bản deploy: trả về 500 (trong khi token giả mà code chạy đúng
thì phải trả 401). Chạy lại hàm thật ở local cũng ra đúng
`ImportError` đó. Sau khi sửa, token giả trả về 401 như thiết kế.

## Thay đổi

### `Backend/pyproject.toml`

- Thêm `"requests>=2.32"` vào dependencies, kèm ghi chú giải thích
  vì sao cần. Render build bằng `pip install -e .` nên lần deploy
  tới sẽ tự cài thêm thư viện này. Không có lockfile hay
  requirements.txt để cập nhật thêm.

### `Backend/app/services/auth_service.py` — `login_with_google()`

- Ngoài `ValueError`, giờ còn bắt `google.auth.exceptions`:
  - `TransportError` (không lấy được chứng chỉ của Google do lỗi
    mạng) → **503** "Google verification is temporarily
    unavailable; please try again." — lỗi tạm thời, không phải lỗi
    của người dùng, nên không trả 401 và không để thành 500.
  - `GoogleAuthError` (sai issuer...) → **401** như token sai.

### `Backend/tests/test_auth.py` — 3 test mới

- `test_google_transport_importable`: import thật
  `google.auth.transport.requests` phải thành công, không cần mạng.
  Test này fail trước bản sửa (ImportError) và pass sau bản sửa —
  đúng lỗi đã gặp trên production.
- `test_google_login_transport_error_is_503`: mock verify ném
  `TransportError` → endpoint trả 503.
- `test_google_login_wrong_issuer_is_401`: mock verify ném
  `GoogleAuthError` → endpoint trả 401.

## Cách nhận

1. Giải nén đè lên `trustcheckout-git2`, commit, push như mọi batch.
2. Render tự deploy lại (build cài thêm `requests`), đợi Live.
3. Không cần động gì thêm trên Vercel hay Google Cloud — Client ID
   và test users đã xong từ trước.
4. Vào https://trust-checkout.vercel.app/login, bấm "Đăng nhập bằng
   Google", chọn tài khoản `enteinmark@gmail.com` (đã có trong danh
   sách người dùng thử nghiệm). Lần đầu đăng nhập bằng Google với
   email đã có tài khoản thì tài khoản cũ được liên kết luôn, không
   tạo tài khoản mới.

## Kiểm chứng

- `tests/test_auth.py`: 17 passed (gồm 3 test mới).
- Hàm `verify_google_id_token` thật với token giả: trước sửa ra
  `ImportError` (→ 500), sau sửa ra `ValueError` (→ 401).
- Full backend suite: **678 passed** in 8m39s (chạy với `.env` tạm
  dời đi để tránh 4 lỗi đã biết do `.env` thật gây ra; `.env` đã
  được trả lại chỗ cũ sau khi chạy).
- Ruff check + format: pass.
- Chưa kiểm chứng live: cần Alan push + bấm đăng nhập Google thật
  trên bản deploy.
