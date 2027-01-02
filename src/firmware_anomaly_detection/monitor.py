"""Theo dõi nút IoT ngay trong terminal bằng mô hình đã khóa.

Trực tiếp:  python -m firmware_anomaly_detection.monitor --bo-ghi COM5
Phát lại:   python -m firmware_anomaly_detection.monitor --phat-lai <thư mục phiên> [...] --nhanh 10
Nhấn Ctrl+C để thoát.
"""

import argparse
import os
import sys
import time
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from firmware_anomaly_detection.alarm import ODD_WINDOWS, SPAN_US, count_recent_odd
from firmware_anomaly_detection.io import SHUNT_LSB_UV, load_session, raw_to_ma
from firmware_anomaly_detection.model import load_lock
from firmware_anomaly_detection.quality import is_saturated
from firmware_anomaly_detection.recording import R_SHUNT_OHM, SENSOR
from firmware_anomaly_detection.stream import (
    RECORDER_BAUD,
    Sample,
    SerialLines,
    Temperature,
    parse_recorder_line,
)
from firmware_anomaly_detection.windows import (
    OFF_MA,
    OK,
    WINDOW_US,
    WindowMaker,
    is_real_temperature,
)

GREEN, YELLOW, RED, GREY = "xanh", "vàng", "đỏ", "xám"
LOOKS = {
    GREEN: ("🟢", "\033[92m", "BÌNH THƯỜNG"),
    YELLOW: ("🟡", "\033[93m", "CÓ ĐOẠN LẠ"),
    RED: ("🔴", "\033[91m", "CẢNH BÁO"),
    GREY: ("⚪", "\033[90m", "KHÔNG CÓ SỐ ĐO"),
}
RESET = "\033[0m"
CLEAR = "\033[H\033[2J"
LOG_LINES = 15
SHOW_MEAN_SAMPLES = 900  # dòng hiện trên màn hình là trung bình khoảng 1 giây


class DeviceMonitor:
    """Nhận từng mẫu, cứ đủ 10 giây thì chấm điểm một đoạn. Không phụ thuộc cổng COM hay màn hình."""

    def __init__(self, name, locked, method, skip_after_off_us):
        self.name, self.locked, self.method = name, locked, method
        self.threshold = locked.methods[method].threshold
        self.maker = WindowMaker(skip_after_off_us)
        self.start_us = None
        self.t_us, self.current_ma = [], []
        self.temp_c = float("nan")
        self.windows = []  # (start_us, điểm, dùng được) của 5 phút gần nhất
        self.colour = GREY
        self.reason = "đang thu số đo đầu tiên"
        self.recent_ma = deque(maxlen=SHOW_MEAN_SAMPLES)
        self.log = []  # (t_us lúc hết đoạn, nội dung)

    def add_temperature(self, item):
        # Đóng đoạn cũ trước, để nhiệt độ mới không bị tính cho đoạn đã kết thúc.
        self._finish_windows(item.t_us)
        if is_real_temperature(item.celsius):
            self.temp_c = item.celsius

    def add_sample(self, sample):
        if self.start_us is None:
            self.start_us = sample.t_us
        self._finish_windows(sample.t_us)
        if sample.flag != 0 or is_saturated(sample.shunt_raw):
            return
        current_ma = raw_to_ma(sample.shunt_raw, SHUNT_LSB_UV[SENSOR], R_SHUNT_OHM)
        self.t_us.append(sample.t_us)
        self.current_ma.append(current_ma)
        self.recent_ma.append(current_ma)

    def restart(self):
        """Bộ ghi vừa khởi động lại hoặc bắt đầu phiên khác: đồng hồ của nó chạy lại từ đầu."""
        self.maker.last_off_us = self.start_us = None
        self.t_us, self.current_ma, self.windows = [], [], []
        self.colour, self.reason = GREY, "bộ ghi vừa khởi động lại"

    @property
    def mean_ma(self):
        return sum(self.recent_ma) / len(self.recent_ma) if self.recent_ma else None

    @property
    def is_off(self):
        return self.mean_ma is not None and self.mean_ma < OFF_MA

    def _finish_windows(self, now_us):
        while self.start_us is not None and now_us >= self.start_us + WINDOW_US:
            self._score_window()
            self.start_us += WINDOW_US
            self.t_us, self.current_ma = [], []

    def _score_window(self):
        row = self.maker.make(self.start_us, np.array(self.t_us), np.array(self.current_ma))
        table = pd.DataFrame([row | {"temp_c": self.temp_c}])
        score = float(self.locked.scores(self.method, table)[0])
        usable = row["status"] == OK
        end_us = self.start_us + WINDOW_US
        self.windows = [w for w in self.windows if w[0] >= end_us - SPAN_US]
        self.windows.append((self.start_us, score, usable))
        odd = count_recent_odd(*zip(*self.windows), self.threshold)

        if not usable:
            self.colour = GREY
            self.reason = row["status"]
            self.log.append((end_us, f"{'—':>10}   {row['status']}"))
            return
        self.colour = RED if odd >= ODD_WINDOWS else YELLOW if odd else GREEN
        self.reason = ""
        text = "bình thường"
        if self.colour == RED:
            text = "CẢNH BÁO: có thể không phải firmware gốc"
        elif score > self.threshold:
            text = f"bất thường {odd}/{ODD_WINDOWS}"
        shown = f"{self.locked.readable(self.method, score):.1f}".replace(".", ",")
        self.log.append((end_us, f"điểm {shown:>5}   {text}"))


def render(monitor, clock, connected=True, colours=True):
    """Nội dung màn hình. clock đổi t_us của bộ ghi sang giờ để hiện."""
    colour = monitor.colour if connected and not monitor.is_off else GREY
    icon, paint, state = LOOKS[colour]
    if colour == GREY:
        state = "MẤT KẾT NỐI" if not connected else "MẤT ĐIỆN" if monitor.is_off else state
    mean = "—" if monitor.mean_ma is None else f"{monitor.mean_ma:.0f} mA"
    temp = "—" if np.isnan(monitor.temp_c) else f"{monitor.temp_c:.1f} °C".replace(".", ",")
    start, end = (paint, RESET) if colours else ("", "")
    lines = [
        f"{'THIẾT BỊ':<12} {'TRẠNG THÁI':<19} {'DÒNG TB':<9} NHIỆT ĐỘ",
        f"{monitor.name:<12} {icon} {start}{state:<16}{end} {mean:<9} {temp}",
    ]
    if colour == GREY and connected and monitor.reason:
        lines.append(f"{'':<12} {monitor.reason}")
    lines += ["", f"NHẬT KÝ · {monitor.method}, điểm trên 1,0 là bất thường"]
    lines += [f"{clock(t_us):%H:%M:%S}   {text}" for t_us, text in monitor.log[-LOG_LINES:]]
    return "\n".join(lines)


def feed(monitor, lines, boot_id):
    """Đưa các dòng chữ của bộ ghi vào monitor. Trả về (boot_id, t_us cuối) để lần sau so tiếp."""
    last_us = None
    for line in lines:
        item = parse_recorder_line(line)
        if isinstance(item, Sample):
            if boot_id not in (None, item.boot_id):
                monitor.restart()
            boot_id, last_us = item.boot_id, item.t_us
            monitor.add_sample(item)
        elif isinstance(item, Temperature):
            monitor.add_temperature(item)
    return boot_id, last_us


def show(text):
    sys.stdout.write(CLEAR + text + "\n")
    sys.stdout.flush()


def watch_live(monitor, port):
    """Đọc cổng COM và vẽ lại màn hình mỗi nửa giây."""
    boot_id = None
    last_us, seen = 0, time.monotonic()
    now = datetime.now()
    shown = 0.0

    def clock(t_us):
        return now - timedelta(microseconds=last_us - t_us)

    while port.error is None:
        boot_id, newest_us = feed(monitor, port.read(), boot_id)
        if newest_us is not None:
            last_us, seen, now = newest_us, time.monotonic(), datetime.now()
        if time.monotonic() - shown >= 0.5:
            shown = time.monotonic()
            show(render(monitor, clock, connected=shown - seen < 3))
    show(render(monitor, clock, connected=False))
    print(f"Mất kết nối với bộ ghi: {port.error}")


def replay_items(folder):
    """Mẫu và nhiệt độ của một phiên đã ghi, theo đúng thứ tự thời gian, bỏ lúc đợi bo ấm."""
    session = load_session(folder)
    samples = session.samples
    start_us = samples["t_us"].iloc[0] + session.info["warmup_s"] * 1_000_000
    items = [
        Sample(boot, seq, t_us, raw, flag)
        for boot, seq, t_us, raw, flag in samples.loc[
            samples["t_us"] >= start_us, ["boot_id", "seq", "t_us", "shunt_raw", "flag"]
        ].itertuples(index=False)
    ]
    path = Path(folder) / "temperature.csv"
    if path.is_file():
        rows = pd.read_csv(path).itertuples(index=False)
        # Lần đọc trước khi bắt đầu vẫn được giữ, để đoạn đầu tiên đã có nhiệt độ.
        items += [Temperature(int(t_us), temp) for t_us, temp in rows]
    return session.info, sorted(items, key=lambda item: item.t_us)


def replay(monitor, folder, speed):
    info, items = replay_items(folder)
    first_us = next(item.t_us for item in items if isinstance(item, Sample))
    started = datetime.fromisoformat(info["started_at"]) + timedelta(seconds=info["warmup_s"])
    begin, shown = time.monotonic(), 0.0

    def clock(t_us):
        return started + timedelta(microseconds=int(t_us) - int(first_us))

    monitor.restart()
    monitor.reason = "đang thu số đo đầu tiên"
    for item in items:
        wait_s = (item.t_us - first_us) / 1e6 / speed - (time.monotonic() - begin)
        if wait_s > 0.05:
            time.sleep(wait_s)
        if isinstance(item, Sample):
            monitor.add_sample(item)
        else:
            monitor.add_temperature(item)
        if time.monotonic() - shown >= 0.5:
            shown = time.monotonic()
            show(f"PHÁT LẠI {info['session_id']}, nhanh {speed:g} lần\n\n{render(monitor, clock)}")
    show(f"PHÁT LẠI {info['session_id']}, đã hết\n\n{render(monitor, clock)}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Theo dõi nút IoT bằng mô hình đã khóa.")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--bo-ghi", metavar="COM", help="cổng COM của bo 2")
    source.add_argument("--phat-lai", type=Path, nargs="+", help="các thư mục phiên đã ghi")
    parser.add_argument("--khoa", type=Path, default=Path("../workspace/07_DATA/mo_hinh_khoa"))
    parser.add_argument("--phuong-phap", default="z-score")
    parser.add_argument("--nhanh", type=float, default=1, help="phát lại nhanh mấy lần")
    parser.add_argument(
        "--doi-am", type=float, default=10, metavar="GIÂY",
        help="nút có điện lại thì đợi bao lâu mới chấm điểm, khi demo nên để 300",
    )
    options = parser.parse_args()
    locked = load_lock(options.khoa)
    if options.phuong_phap not in locked.methods:
        sys.exit(f"Chọn một trong: {', '.join(locked.methods)}")
    os.system("")  # bật mã màu cho cửa sổ lệnh cũ của Windows
    monitor = DeviceMonitor(
        "Nút IoT", locked, options.phuong_phap, int(options.doi_am * 1_000_000)
    )
    try:
        if options.phat_lai:
            for folder in options.phat_lai:
                replay(monitor, folder, options.nhanh)
        else:
            watch_live(monitor, SerialLines(options.bo_ghi, RECORDER_BAUD))
    except KeyboardInterrupt:
        print("\nĐã thoát.")


if __name__ == "__main__":
    main()
