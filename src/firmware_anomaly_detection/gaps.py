"""Tìm khoảng trống trong dãy mẫu: mất mẫu ("lost") và lấy mẫu trễ ("late")."""

from typing import NamedTuple


class Gap(NamedTuple):
    row: int  # chỉ số (từ 0) của dòng ngay SAU khoảng trống
    kind: str  # "lost" hoặc "late"
    missing: int  # số mẫu bị mất, bằng 0 nếu kind là "late"


def find_gaps(seq, t_us, period_us, tolerance_us):
    """Trả về danh sách Gap, theo thứ tự xuất hiện.

    seq, t_us     hai danh sách số nguyên cùng độ dài
    period_us     khoảng cách bình thường giữa hai mẫu
    tolerance_us  được phép trễ thêm bao nhiêu mà chưa tính là lỗi

    So từng dòng với dòng ngay trước nó:

    - seq nhảy số                                  -> "lost"
    - seq liền nhau, nhưng cách nhau lâu hơn
      period_us + tolerance_us                     -> "late"
    - seq không đổi hoặc giảm                      -> bỏ qua, quality.py sẽ báo
    """
    found = []
    for i in range(1, len(seq)):
        seq_step = seq[i] - seq[i - 1]
        time_step = t_us[i] - t_us[i - 1]
        if seq_step > 1:
            found.append(Gap(i, "lost", seq_step - 1))
        elif seq_step == 1 and time_step > period_us + tolerance_us:
            found.append(Gap(i, "late", 0))
    return found
