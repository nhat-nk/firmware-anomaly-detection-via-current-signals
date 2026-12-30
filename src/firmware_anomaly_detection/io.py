"""Đọc một thư mục phiên đo (samples.csv và session.json).

Tệp không đọc đúng được thì bị từ chối bằng SessionError, kèm lý do.
Dữ liệu đọc được nhưng có lỗi (mất mẫu, sai thứ tự thời gian...) là việc của quality.py.
"""

import json
import math
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

COLUMNS = ["boot_id", "seq", "t_us", "shunt_raw", "marker", "flag"]
INTEGER_COLUMNS = [name for name in COLUMNS if name != "boot_id"]

# Mỗi đơn vị của shunt_raw ứng với bao nhiêu micro vôn, theo datasheet của từng cảm biến.
SHUNT_LSB_UV = {"INA226": 2.5}


class SessionError(ValueError):
    """Phiên bị từ chối. Nội dung lỗi nói rõ vì sao."""


@dataclass
class Session:
    info: dict
    samples: pd.DataFrame


def load_session(folder):
    """Đọc thư mục phiên. Trả về Session, hoặc báo SessionError nếu không dùng được."""
    folder = Path(folder)
    info = read_info(folder / "session.json")
    samples = read_samples(folder / "samples.csv")
    samples["current_ma"] = raw_to_ma(
        samples["shunt_raw"], info["shunt_lsb_uv"], info["r_shunt_ohm"]
    )
    return Session(info, samples)


def raw_to_ma(shunt_raw, shunt_lsb_uv, r_shunt_ohm):
    """Đổi giá trị thô sang mA: điện áp trên điện trở đo (µV) chia R (Ω) ra µA."""
    return shunt_raw * shunt_lsb_uv / r_shunt_ohm / 1000


def read_info(path):
    if not path.is_file():
        raise SessionError(f"Không có tệp {path.name}")
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise SessionError(f"{path.name} không phải JSON hợp lệ: {error}") from error
    if not isinstance(info, dict):
        raise SessionError(f"{path.name} phải là một nhóm khóa và giá trị")

    required = ["session_id", "sensor", "time_unit", "shunt_lsb_uv", "r_shunt_ohm", "nominal_period_us"]
    missing = [name for name in required if name not in info]
    if missing:
        raise SessionError(f"{path.name} thiếu: {', '.join(missing)}")

    if info["time_unit"] != "us":
        raise SessionError(f"Đơn vị thời gian phải là us, tệp ghi {info['time_unit']!r}")
    sensor = info["sensor"]
    if not isinstance(sensor, str) or sensor not in SHUNT_LSB_UV:
        raise SessionError(f"Chưa hỗ trợ cảm biến {sensor!r}")
    for name in ["shunt_lsb_uv", "r_shunt_ohm", "nominal_period_us"]:
        value = info[name]
        is_number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if not is_number or not math.isfinite(value) or value <= 0:
            raise SessionError(f"{name} phải là số dương, tệp ghi {value!r}")
    if info["shunt_lsb_uv"] != SHUNT_LSB_UV[sensor]:
        raise SessionError(
            f"Đơn vị của shunt_raw không khớp: {sensor} dùng {SHUNT_LSB_UV[sensor]} µV, "
            f"tệp ghi {info['shunt_lsb_uv']}"
        )
    return info


def read_samples(path):
    if not path.is_file():
        raise SessionError(f"Không có tệp {path.name}")
    try:
        samples = pd.read_csv(
            path, dtype={"boot_id": str}, skip_blank_lines=False, low_memory=False
        )
    except pd.errors.EmptyDataError as error:
        raise SessionError(f"{path.name} rỗng") from error
    except (pd.errors.ParserError, UnicodeDecodeError) as error:
        raise SessionError(f"{path.name} không đọc được: {error}") from error

    # Khi dòng dữ liệu dài hơn tiêu đề, pandas lấy cột đầu làm chỉ số và đẩy lệch các cột còn lại.
    if not isinstance(samples.index, pd.RangeIndex):
        raise SessionError(f"{path.name}: dòng dữ liệu có nhiều cột hơn dòng tiêu đề")
    missing = [name for name in COLUMNS if name not in samples.columns]
    if missing:
        raise SessionError(f"{path.name} thiếu cột: {', '.join(missing)}")
    if samples.empty:
        raise SessionError(f"{path.name} chỉ có dòng tiêu đề, không có mẫu nào")

    blank = samples["boot_id"].isna()
    if blank.any():
        raise SessionError(f"{path.name} dòng {file_line(blank.idxmax())}: boot_id bị trống")
    for name in INTEGER_COLUMNS:
        if samples[name].dtype != "int64":
            bad = first_non_integer(samples[name])
            raise SessionError(
                f"{path.name} dòng {file_line(bad)}: {name} phải là số nguyên, "
                f"đang là {samples[name].iloc[bad]!r}"
            )
    return samples


def file_line(row):
    """Đổi chỉ số dòng trong bảng (từ 0) sang số dòng trong tệp (dòng 1 là tiêu đề)."""
    return int(row) + 2


def first_non_integer(column):
    for row, value in enumerate(column):
        try:
            if float(value) != int(float(value)):
                return row
        except (ValueError, OverflowError):
            return row
    return 0
