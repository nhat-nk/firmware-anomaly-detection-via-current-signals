"""Hiệu chỉnh dòng điện theo nhiệt độ phòng, chỉ học từ firmware A."""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from firmware_anomaly_detection.measured import session_means
from firmware_anomaly_detection.windows import LEVEL_FEATURES

MIN_RANGE_C = 3.0  # chênh ít hơn mức này thì không đủ căn cứ để hiệu chỉnh


@dataclass(frozen=True)
class TemperatureEffect:
    slope_ma_per_c: float
    reference_c: float
    range_c: float

    @property
    def usable(self):
        return self.range_c >= MIN_RANGE_C

    def correct(self, windows):
        """Đổi các con số về mức dòng ở nhiệt độ reference_c. Độ lệch chuẩn giữ nguyên."""
        shift = self.slope_ma_per_c * (windows["temp_c"] - self.reference_c)
        # Chưa đọc được nhiệt độ thì để nguyên, không đoán.
        return windows.assign(
            **{name: windows[name] - shift.fillna(0) for name in LEVEL_FEATURES}
        )


def fit_temperature(sessions):
    """Tăng 1 °C thì dòng đổi bao nhiêu mA, tính từ trung bình của từng phiên A.

    T1 và T2 dùng dòng khác nhau, nên trừ trung bình của từng chế độ trước khi tính.
    """
    table = pd.DataFrame(
        [(s.info["mode"], *session_means(s)) for s in sessions], columns=["mode", "ma", "temp"]
    ).dropna()
    if table.empty:
        return TemperatureEffect(0.0, 0.0, 0.0)
    range_c = float(table["temp"].max() - table["temp"].min())
    change = table[["ma", "temp"]] - table.groupby("mode")[["ma", "temp"]].transform("mean")
    spread = float((change["temp"] ** 2).sum())
    slope = float((change["ma"] * change["temp"]).sum() / spread) if spread > 0 else 0.0
    return TemperatureEffect(slope, float(np.mean(table["temp"])), range_c)
