"""Tạo thêm phiên từ phiên đo thật bằng cách đổi nhiệt độ, nhiễu và độ trôi của dòng.

Mức thay đổi lấy từ chính các phiên A đã đo, không tự đặt theo ý muốn.
Cùng một phiên và cùng một số thứ tự thì lần nào cũng tạo ra đúng một kết quả.
"""

import zlib
from dataclasses import dataclass, replace

import numpy as np
import pandas as pd

from firmware_anomaly_detection.measured import session_means
from firmware_anomaly_detection.repeat import between_sessions
from firmware_anomaly_detection.schedule import LONG_S, THRESHOLD, TRAIN
from firmware_anomaly_detection.windows import OFF_MA

# Từ 3 buổi đo tạo thành 15 ngày, đã tính cả bản đo thật.
DAYS = {1: 7, 2: 3, 3: 5}
DAY_SHIFT_C = 3.0  # nhiệt độ phòng của bản tạo thêm lệch tối đa 3 °C
# Dao động của module INA226 khi đo một điện trở 56 Ω: 2,2 đơn vị, đổi ra mA (01/01/2027).
SENSOR_NOISE_MA = 2.2 * 0.0223


@dataclass(frozen=True)
class AugmentSettings:
    slope_ma_per_c: float  # 0 nếu chưa đủ căn cứ về ảnh hưởng của nhiệt độ
    session_ma: float  # dòng trung bình của các phiên A cùng chế độ lệch nhau bao nhiêu
    reference_c: float  # nhiệt độ mà mode_ma được tính
    mode_ma: dict  # dòng trung bình của A ở từng chế độ


def learn_settings(sessions, effect):
    """sessions là các phiên A đo thật của buổi 1 và 2."""
    slope = effect.slope_ma_per_c if effect.usable else 0.0
    table = pd.DataFrame(
        [(s.info["mode"], level_ma(s, slope, effect.reference_c)) for s in sessions],
        columns=["mode", "ma"],
    )
    mode_ma = table.groupby("mode")["ma"].mean().to_dict()
    return AugmentSettings(slope, between_sessions(table), effect.reference_c, mode_ma)


def level_ma(session, slope_ma_per_c, reference_c):
    """Dòng trung bình của một phiên, đã trừ phần do nhiệt độ nếu có hệ số nhiệt độ."""
    mean_ma, temp_c = session_means(session)
    if slope_ma_per_c and not np.isnan(temp_c):
        mean_ma -= slope_ma_per_c * (temp_c - reference_c)
    return mean_ma


def own_shift(measured, settings):
    """Phiên A này vốn đã lệch bao nhiêu so với trung bình các phiên A cùng chế độ.

    Bản tạo thêm bỏ độ lệch này đi rồi mới nhận độ lệch mới, nếu không thì các bản sẽ
    dao động rộng hơn phiên đo thật. Phiên kiểm tra thì để nguyên, vì không tách được
    độ lệch giữa các phiên với tác động của firmware.
    """
    if measured.info["purpose"] not in (TRAIN, THRESHOLD):
        return 0.0
    level = level_ma(measured, settings.slope_ma_per_c, settings.reference_c)
    return level - settings.mode_ma[measured.info["mode"]]


def make_copy(measured, number, settings):
    """Bản thứ number của một phiên. Bản 0 là chính phiên đo thật."""
    if number == 0:
        return measured
    random = np.random.default_rng(zlib.crc32(f"{measured.session_id}:{number}".encode()))
    warmer_c = random.uniform(-DAY_SHIFT_C, DAY_SHIFT_C)
    shift_ma = settings.slope_ma_per_c * warmer_c + random.normal(0, settings.session_ma)
    shift_ma -= own_shift(measured, settings)
    # Phiên càng dài thì dòng trôi càng nhiều, tính theo phiên dài 30 phút.
    drift_ma = random.normal(0, settings.session_ma) * measured.info["record_s"] / LONG_S

    size = len(measured.current_ma)
    change = shift_ma + drift_ma * np.linspace(-0.5, 0.5, size)
    change += random.normal(0, SENSOR_NOISE_MA, size)
    is_on = measured.current_ma >= OFF_MA  # lúc mất điện thì dòng vẫn phải gần 0
    temperature = measured.temperature.assign(temp_c=measured.temperature["temp_c"] + warmer_c)
    return replace(
        measured, current_ma=measured.current_ma + change * is_on, temperature=temperature
    )


def all_copies(measured, settings):
    """Mọi bản của một phiên, kể cả bản đo thật đứng đầu."""
    return [make_copy(measured, n, settings) for n in range(DAYS[measured.info["part"]])]
