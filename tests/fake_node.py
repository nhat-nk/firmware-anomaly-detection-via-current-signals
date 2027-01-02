"""Nút IoT GIẢ LẬP để kiểm tra chương trình khi chưa có mạch.

Mọi con số ở đây là giả định. Kết quả chạy trên dữ liệu này không phải kết quả của đề tài.
"""

import json
from dataclasses import asdict

import numpy as np
import pandas as pd

from firmware_anomaly_detection.measured import Measured
from firmware_anomaly_detection.recording import R_SHUNT_OHM
from firmware_anomaly_detection.schedule import Plan

PERIOD_US = 1103
UNIT_MA = 2.5 / R_SHUNT_OHM / 1000
IDLE_MA, WORK_MA, SEND_MA = 41.0, 28.0, 67.0
HIDDEN_PERCENT = {"B1_nhe": 2, "B1_nang": 50, "B_bi_mat": 25}
EXTRA_SEND_S = {"B2_thua": 60, "B2_day": 5}


def current(plan, seconds, seed=0, temp_c=27.0):
    """Trả về (t_us, current_ma) của một phiên dài seconds giây."""
    random = np.random.default_rng(seed)
    t_us = np.arange(0, int(seconds * 1e6), PERIOD_US, dtype=np.int64)
    t = t_us / 1e6
    ma = IDLE_MA + random.normal(0, 0.15) + 0.05 * (temp_c - 27)
    ma = ma + random.normal(0, 1.0, len(t)) + 1.2 * np.sin(2 * np.pi * 50 * t)
    ma += WORK_MA * (t % 2 < (0.1 if plan.mode == "T1" else 0.4))
    hidden = HIDDEN_PERCENT.get(plan.firmware, 0) / 100
    ma += WORK_MA * ((t + 0.13) % 0.5 < 0.5 * hidden)
    sends, at = [], random.uniform(0, 8)
    while at < seconds:
        sends.append(at)
        at += random.uniform(8, 12)
    extra = EXTRA_SEND_S.get(plan.firmware)
    if extra:
        sends += list(np.arange(random.uniform(0, extra), seconds, extra))
    for start in sends:
        a, b = np.searchsorted(t, [start, start + random.uniform(0.18, 0.22)])
        ma[a:b] += SEND_MA + random.normal(0, 15, b - a)
    return t_us, ma


def plan(name="phien", firmware="A", mode="T1", board=1, part=1, purpose="huấn luyện", record_s=300,
         warmup_s=0, event=""):
    return Plan(name, part, board, firmware, mode, purpose, warmup_s, record_s, event)


def measured(chosen, seed=0, temp_c=27.0, restarts=()):
    """Phiên giả lập ở dạng đã đọc vào bộ nhớ."""
    t_us, ma = current(chosen, chosen.record_s, seed, temp_c)
    return Measured(session_info(chosen, restarts), t_us, ma, 0, temperatures(t_us, temp_c))


def temperatures(t_us, temp_c):
    times = np.arange(0, t_us[-1], 10_000_000, dtype=np.int64)
    return pd.DataFrame({"t_us": times, "temp_c": np.full(len(times), float(temp_c))})


def session_info(chosen, restarts=()):
    return asdict(chosen) | {
        "sensor": "INA226",
        "time_unit": "us",
        "shunt_lsb_uv": 2.5,
        "r_shunt_ohm": R_SHUNT_OHM,
        "nominal_period_us": 1100,
        "started_at": "2027-01-01T08:00:00+07:00",
        "complete": True,
        "restarts": list(restarts),
        "node_modes": [chosen.mode],
        "node_versions": ["1.0.1" if chosen.firmware == "A_phay" else "1.0.0"],
        "node_packets": 30,
        "strange_packets": 30 if chosen.firmware.startswith("B2") else 0,
    }


def write_session(folder, chosen, seed=0, temp_c=27.0):
    """Viết phiên giả lập ra đĩa, cùng dạng với tệp mà chương trình đo tạo ra."""
    folder.mkdir(parents=True)
    t_us, ma = current(chosen, chosen.warmup_s + chosen.record_s, seed, temp_c)
    pd.DataFrame(
        {
            "boot_id": "ab12cd34",
            "seq": np.arange(len(t_us)),
            "t_us": t_us,
            "shunt_raw": np.round(ma / UNIT_MA).astype(int),
            "marker": 0,
            "flag": 0,
        }
    ).to_csv(folder / "samples.csv", index=False)
    temperatures(t_us, temp_c).to_csv(folder / "temperature.csv", index=False)
    sent_us = np.arange(t_us[0] + 5_000_000, t_us[-1], 10_000_000)
    pd.DataFrame({"t_us": sent_us}).to_csv(folder / "node.csv", index=False)
    info = json.dumps(session_info(chosen), ensure_ascii=False)
    (folder / "session.json").write_text(info, encoding="utf-8")
    return folder


def recorder_lines(t_us, current_ma, first_seq=0):
    """Các dòng chữ mà bo 2 gửi về."""
    raw = np.round(np.asarray(current_ma) / UNIT_MA).astype(int)
    return [f"ab12cd34,{first_seq + n},{t},{value},0,0" for n, (t, value) in enumerate(zip(t_us, raw))]


def packet_line(uptime_s, mode=1, boot=5, reason=1, version="1.0.0", temp_x10=284, seq=0):
    """Một dòng mà trạm thu gửi về."""
    return f"N,1000,{version},{mode},{boot},{reason},0,{seq},{int(uptime_s * 1000)},{temp_x10},610,0,0,-40"
