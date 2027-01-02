"""Chia dòng điện thành các đoạn 10 giây và tính 5 con số cho mỗi đoạn.

Phân tích dữ liệu đã ghi và chương trình theo dõi trực tiếp dùng chung WindowMaker,
nên cùng một dữ liệu thì hai bên phải ra cùng một kết quả.
"""

import numpy as np
import pandas as pd

from firmware_anomaly_detection.selection import valid_samples

WINDOW_US = 10_000_000
FEATURES = ["mean_ma", "std_ma", "min_ma", "max_ma", "p90_ma"]
# Các con số đổi theo khi cả mức dòng dịch lên hoặc xuống. Độ lệch chuẩn thì không.
LEVEL_FEATURES = ["mean_ma", "min_ma", "max_ma", "p90_ma"]

OFF_MA = 5.0  # dưới mức này coi như nút mất điện, vì lúc nghỉ nút vẫn dùng khoảng 41 mA
OFF_SAMPLES = 10  # cần vài mẫu liên tục mới tính, để một mẫu nhiễu không thành mất điện
SKIP_AFTER_OFF_US = 10_000_000
NOMINAL_PERIOD_US = 1100
MIN_SAMPLES = int(0.9 * WINDOW_US / NOMINAL_PERIOD_US)

OK = "ok"
OFF = "mất điện"
AFTER_OFF = "mới có điện lại"
MISSING = "thiếu mẫu"


def five_numbers(current_ma):
    return [
        float(current_ma.mean()),
        float(current_ma.std()),
        float(current_ma.min()),
        float(current_ma.max()),
        float(np.percentile(current_ma, 90)),
    ]


class WindowMaker:
    """Tính từng đoạn theo thứ tự thời gian và nhớ lần mất điện gần nhất."""

    def __init__(self, skip_after_off_us=SKIP_AFTER_OFF_US):
        self.skip_after_off_us = skip_after_off_us
        self.last_off_us = None

    def make(self, start_us, t_us, current_ma):
        """Một đoạn bắt đầu ở start_us. Chỉ đưa vào các mẫu hợp lệ của đoạn đó."""
        row = {"start_us": int(start_us)} | dict.fromkeys(FEATURES, np.nan)
        previous_off_us = self.last_off_us
        off = current_ma < OFF_MA
        is_off = off.sum() >= OFF_SAMPLES
        if is_off:
            self.last_off_us = int(t_us[off][-1])

        if is_off:
            status = OFF
        elif previous_off_us is not None and start_us < previous_off_us + self.skip_after_off_us:
            status = AFTER_OFF
        elif len(current_ma) < MIN_SAMPLES:
            status = MISSING
        else:
            status = OK
        if len(current_ma) and status != MISSING:
            row |= zip(FEATURES, five_numbers(current_ma))
        return row | {"status": status}


def make_windows(t_us, current_ma, start_us, temperature=None, skip_after_off_us=SKIP_AFTER_OFF_US):
    """Bảng các đoạn đủ 10 giây, kể từ start_us. Phần dư ở cuối thì bỏ."""
    t_us, current_ma = np.asarray(t_us), np.asarray(current_ma)
    maker = WindowMaker(skip_after_off_us)
    edges = np.arange(start_us, t_us[-1] + 2 * NOMINAL_PERIOD_US, WINDOW_US)
    places = np.searchsorted(t_us, edges)
    rows = [
        maker.make(start, t_us[a:b], current_ma[a:b])
        for start, a, b in zip(edges[:-1], places[:-1], places[1:])
    ]
    windows = pd.DataFrame(rows, columns=["start_us", *FEATURES, "status"])
    windows["temp_c"] = [
        latest_temperature(temperature, start + WINDOW_US) for start in windows["start_us"]
    ]
    return windows


def is_real_temperature(celsius):
    """DS18B20 vừa khởi động lại thì trả về đúng 85,0 °C, đó không phải nhiệt độ phòng."""
    return celsius != 85.0


def latest_temperature(temperature, t_us):
    """Nhiệt độ đọc được gần nhất trước t_us, NaN nếu chưa có lần đọc nào."""
    if temperature is None or len(temperature) == 0:
        return np.nan
    place = np.searchsorted(temperature["t_us"].to_numpy(), t_us, side="left") - 1
    return float(temperature["temp_c"].iloc[place]) if place >= 0 else np.nan


def session_windows(session, temperature=None):
    """Các đoạn của một phiên đã đọc bằng load_session, bỏ thời gian đợi bo ấm."""
    samples = session.samples
    keep = valid_samples(samples["shunt_raw"], samples["flag"])
    start_us = samples["t_us"].iloc[0] + session.info.get("warmup_s", 0) * 1_000_000
    return make_windows(
        samples["t_us"][keep], samples["current_ma"][keep], start_us, temperature
    )
