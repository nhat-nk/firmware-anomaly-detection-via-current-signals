# Cài môi trường và chạy test

Dành cho Windows, Python 3.14. Mở Terminal tại thư mục repository này (thư mục có tệp `pyproject.toml`) rồi chạy lần lượt.

| Bước | Lệnh | Đạt khi |
|---|---|---|
| 1. Kiểm tra Python | `py -3.14 --version` | Hiện `Python 3.14.x` |
| 2. Tạo môi trường riêng | `py -3.14 -m venv .venv` | Không báo lỗi, có thư mục `.venv` |
| 3. Cài thư viện | `.venv\Scripts\python.exe -m pip install -r requirements.lock -e .` | Dòng gần cuối bắt đầu bằng `Successfully installed` |
| 4. Chạy test | `.venv\Scripts\python.exe -m pytest` | Dòng cuối ghi `passed`, không có `failed` |

Bước 1 đến 3 chỉ làm một lần trên mỗi máy. Bước 3 tải khoảng 90 MB.

## Vì sao làm vậy

- **Môi trường riêng (virtual environment)** là một bản Python dành cho dự án này. Thư viện cài vào đó không ảnh hưởng dự án khác. Lệnh gọi thẳng `python.exe` của môi trường nên không cần bước kích hoạt.
- **`requirements.lock`** ghi phiên bản chính xác của mọi thư viện. Hai máy cài từ cùng tệp sẽ có cùng phiên bản, nên khi kết quả khác nhau có thể loại trừ nguyên nhân này.
- **`-e .`** cài chính mã trong `src/` ở chế độ sửa được: sửa mã xong chạy lại ngay, không phải cài lại.

## Bộ test hiện có kiểm tra gì

`tests/test_environment.py` kiểm tra phiên bản Python, từng thư viện khớp `requirements.lock`, và vài thư viện chính chạy được một phép tính nhỏ. Test đạt chỉ nói môi trường đúng, chưa nói gì về dữ liệu đo hay khả năng phát hiện firmware.

## Khi có lỗi

- **`py` không nhận ra** hoặc không có bản 3.14: cài Python 3.14 từ [python.org](https://www.python.org/downloads/), mở lại Terminal.
- **Môi trường hỏng:** xóa thư mục `.venv` rồi làm lại từ bước 2. Thư mục này chỉ chứa tệp tạo lại được.
- **Cài thư viện báo không tìm thấy tệp hoặc đường dẫn quá dài:** Windows mặc định giới hạn đường dẫn khoảng 260 ký tự. Đặt repository ở nơi có đường dẫn ngắn, nên dưới 125 ký tự.

## Đổi thư viện

Sửa danh sách trong `pyproject.toml`, rồi tạo lại danh sách phiên bản bằng [uv](https://docs.astral.sh/uv/):

```text
uv pip compile pyproject.toml --extra dev --python-version 3.14 --python-platform x86_64-pc-windows-msvc --no-header --no-annotate
```

Chép kết quả vào `requirements.lock`, giữ hai dòng ghi chú đầu tệp, cài lại ở cả hai máy.
