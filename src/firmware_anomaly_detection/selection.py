"""Chọn những mẫu được dùng để phân tích.

Mỗi hàm nhận cả cột dữ liệu (mảng NumPy hoặc cột của bảng pandas) và không dùng vòng lặp.
Hàm chỉ đánh dấu mẫu nào được dùng, không sửa hay xóa dữ liệu gốc.
"""

import numpy as np

from firmware_anomaly_detection.quality import is_saturated


def after_warmup(t_us, warmup_us):
    """Đánh dấu các mẫu nằm sau thời gian khởi động, tính từ mẫu đầu tiên.

    Mẫu nằm đúng ở mốc warmup_us được giữ lại.
    """
    times = np.asarray(t_us)
    return times - times[0] >= warmup_us


def valid_samples(shunt_raw, flag):
    """Đánh dấu các mẫu không vượt thang đo và không bị bộ ghi báo lỗi."""
    return ~is_saturated(shunt_raw) & (flag == 0)


def mean_current(current_ma, keep):
    """Dòng trung bình (mA) của các mẫu được giữ, None nếu không giữ mẫu nào."""
    if not keep.any():
        return None
    return float(current_ma[keep].mean())
