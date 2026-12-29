# Phát hiện firmware bất thường qua tín hiệu dòng điện

[English](README.md) | **Tiếng Việt** | [简体中文](README.zh-CN.md)

Phát hiện firmware của thiết bị nhúng thay đổi hành vi bằng cách phân tích dòng điện cấp cho thiết bị, đo từ bên ngoài. Phương pháp không cần cài phần mềm giám sát, không cần cổng gỡ lỗi và không cần đọc bộ nhớ của thiết bị được theo dõi.

> **Trạng thái: giai đoạn đầu.** Repository hiện có khung dự án Python và test môi trường. Chưa có số đo và chưa có kết quả phát hiện nào. Các phần dưới đây mô tả thiết kế dự kiến.

## Tổng quan

Khi firmware làm việc khác đi, dòng điện tiêu thụ thường cũng khác đi. Dự án tìm hiểu xem có thể phát hiện khác biệt đó một cách đáng tin cậy hay không:

> Dòng điện cấp nguồn có cho biết firmware đã thay đổi hành vi trong các phiên đo mới, trong khi vẫn chấp nhận biến động bình thường do tải hợp lệ không?

Trọng tâm là **phân tích dữ liệu và phát hiện bất thường**. Phần cứng là bộ đo chi phí thấp, ghép từ các module có sẵn.

## Thiết kế hệ thống

```mermaid
flowchart LR
    PSU["Nguồn 5 V"] --> SENSOR["Cảm biến dòng INA226"]
    SENSOR --> DUT["ESP32-S3: thiết bị được theo dõi"]
    SENSOR -- "I2C" --> LOGGER["ESP32-S3: bộ ghi"]
    LOGGER -- "USB nối tiếp" --> PC["Máy tính: xử lý và phân tích"]
    PC --> OUT["Cảnh báo và báo cáo"]
```

| Giai đoạn | Mục đích |
|---|---|
| Thu dữ liệu | Một bo ghi riêng lấy mẫu dòng điện, nên thiết bị được theo dõi không phải tự đo chính nó |
| Kiểm tra chất lượng | Tìm mẫu bị mất, lỗi thời gian, cảm biến bão hòa và bộ ghi khởi động lại trước khi phân tích |
| Trích xuất đặc trưng | Tóm tắt tín hiệu dòng điện theo từng cửa sổ thời gian cố định |
| Phát hiện | Chấm điểm từng cửa sổ so với mô hình của hành vi bình thường |

## Phương pháp phát hiện

Cả hai phương pháp chỉ học từ firmware bình thường và được so sánh trên cùng dữ liệu.

| Phương pháp | Vai trò |
|---|---|
| Điểm z bền vững (trung vị và MAD) | Phương pháp thống kê đơn giản, dùng làm mốc so sánh |
| Isolation Forest | Phương pháp học máy |

Dữ liệu huấn luyện, hiệu chỉnh và kiểm tra lấy từ các phiên đo và các ngày khác nhau, nên các cửa sổ của cùng một phiên không bao giờ nằm ở hai tập. Chỉ số chính là số cảnh báo giả mỗi giờ và tỷ lệ phát hiện theo phiên.

## Lộ trình

- [x] Khung dự án, khóa phiên bản thư viện, test môi trường
- [ ] Đọc phiên đo và kiểm tra chất lượng dữ liệu
- [ ] Biểu đồ và báo cáo chất lượng của phiên đo
- [ ] Firmware bộ ghi và firmware thử nghiệm
- [ ] Thu dữ liệu và đánh giá
- [ ] Demo trực tiếp

## Bắt đầu

Cần Windows và Python 3.14. Chạy các lệnh sau tại thư mục gốc của repository:

```powershell
py -3.14 -m venv ..\local\venv
..\local\venv\Scripts\python.exe -m pip install -r requirements.lock -e .
..\local\venv\Scripts\python.exe -m pytest
```

Xem [docs/SETUP.md](docs/SETUP.md) để biết chi tiết và cách xử lý lỗi.

## Cấu trúc repository

```text
src/firmware_anomaly_detection/   Mã nguồn Python
tests/                            Test tự động
docs/                             Hướng dẫn cài đặt
requirements.lock                 Phiên bản chính xác của thư viện
```

## Phạm vi và giới hạn

- Chỉ thí nghiệm trên bo do tác giả sở hữu, với firmware thử nghiệm viết riêng cho dự án. Không dùng mã độc thật.
- Trong thí nghiệm, firmware thử nghiệm còn phát tín hiệu đánh dấu thời gian để kiểm tra phép đo. Tín hiệu này không dùng làm đặc trưng phát hiện.
- Hệ thống phát hiện **thay đổi hành vi**, không kết luận thay đổi đó có độc hại hay không.
- Đây là dự án nghiên cứu của sinh viên, không phải sản phẩm bảo mật.

## Giấy phép

Phát hành theo [giấy phép MIT](LICENSE).
