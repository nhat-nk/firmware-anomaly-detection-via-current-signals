"""Đọc các phiên đã đo để phân tích: dòng điện, nhiệt độ phòng và thông tin phiên."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from firmware_anomaly_detection.io import load_session
from firmware_anomaly_detection.selection import valid_samples
from firmware_anomaly_detection.windows import OK, is_real_temperature, make_windows

NO_TEMPERATURE = pd.DataFrame({"t_us": [], "temp_c": []})


@dataclass
class Measured:
    """Phần đã ghi của một phiên, không gồm thời gian đợi bo ấm."""

    info: dict
    t_us: np.ndarray
    current_ma: np.ndarray
    start_us: int
    temperature: pd.DataFrame

    @property
    def session_id(self):
        return self.info["session_id"]

    def windows(self):
        return make_windows(self.t_us, self.current_ma, self.start_us, self.temperature)


def load_measured(folder):
    folder = Path(folder)
    session = load_session(folder)
    samples = session.samples
    start_us = int(samples["t_us"].iloc[0]) + session.info["warmup_s"] * 1_000_000
    keep = valid_samples(samples["shunt_raw"], samples["flag"]) & (samples["t_us"] >= start_us)
    path = folder / "temperature.csv"
    temperature = pd.read_csv(path) if path.is_file() else NO_TEMPERATURE
    temperature = temperature[is_real_temperature(temperature["temp_c"])].reset_index(drop=True)
    return Measured(
        session.info,
        samples["t_us"][keep].to_numpy(),
        samples["current_ma"][keep].to_numpy(),
        start_us,
        temperature,
    )


def load_plans(data, plans):
    """Đọc mọi phiên trong plans. Thiếu phiên nào thì báo lỗi, không âm thầm bỏ qua."""
    missing = [plan.session_id for plan in plans if not (Path(data) / plan.session_id).is_dir()]
    if missing:
        raise FileNotFoundError(f"Chưa có dữ liệu của: {', '.join(missing)}")
    return [load_measured(Path(data) / plan.session_id) for plan in plans]


def session_means(measured):
    """(dòng trung bình, nhiệt độ trung bình) của các đoạn dùng được trong một phiên."""
    windows = measured.windows()
    good = windows[windows["status"] == OK]
    return good["mean_ma"].mean(), good["temp_c"].mean()
