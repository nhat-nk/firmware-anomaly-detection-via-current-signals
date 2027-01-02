"""Test chương trình theo dõi: phải ra đúng kết quả như khi phân tích dữ liệu đã ghi."""

from datetime import datetime, timedelta

import numpy as np
import pytest
from fake_node import measured, plan, recorder_lines, write_session

from firmware_anomaly_detection.alarm import session_result
from firmware_anomaly_detection.measured import load_measured
from firmware_anomaly_detection.model import train_and_lock
from firmware_anomaly_detection.monitor import (
    GREEN,
    GREY,
    RED,
    DeviceMonitor,
    feed,
    render,
)
from firmware_anomaly_detection.schedule import THRESHOLD
from firmware_anomaly_detection.stream import Temperature
from firmware_anomaly_detection.windows import make_windows


@pytest.fixture(scope="module")
def locked():
    train = [measured(plan(f"h{n}", mode=f"T{n % 2 + 1}"), seed=n) for n in range(4)]
    threshold = [
        measured(plan(f"n{n}", mode=f"T{n + 1}", part=2, purpose=THRESHOLD, record_s=600), seed=10 + n)
        for n in range(2)
    ]
    return train_and_lock(train, threshold)


def clock(t_us):
    return datetime(2027, 1, 3, 14, 0) + timedelta(microseconds=int(t_us))


def watch(locked, t_us, current_ma, method="z-score", skip_us=10_000_000):
    monitor = DeviceMonitor("Nút IoT", locked, method, skip_us)
    feed(monitor, recorder_lines(t_us, current_ma), None)
    return monitor


@pytest.mark.parametrize("method", ["z-score", "Isolation Forest", "LOF", "One-Class SVM"])
def test_live_scores_equal_offline_scores(locked, method):
    session = measured(plan(firmware="B2_day", record_s=122), seed=5)
    session.current_ma[30_000:35_000] = 0  # thêm một lần mất điện
    unit = 2.5 / 0.1121 / 1000
    session.current_ma = np.round(session.current_ma / unit) * unit  # bo 2 chỉ gửi số nguyên
    monitor = watch(locked, session.t_us, session.current_ma, method)
    windows = session.windows()
    offline = locked.scores(method, windows)
    live = [score for _, score, _ in monitor.windows]
    assert live == pytest.approx(offline[-len(live):].tolist())
    assert len(monitor.log) == len(windows) == 12
    assert "mất điện" in monitor.log[3][1] and "mới có điện lại" in monitor.log[4][1]

    alarmed, after_s, _ = session_result(windows, offline, locked.methods[method].threshold)
    alarms = [t_us for t_us, text in monitor.log if "CẢNH BÁO" in text]
    assert bool(alarms) == alarmed
    if alarmed:
        assert alarms[0] / 1e6 == after_s


def test_original_firmware_then_strange_firmware_on_screen(locked):
    normal = measured(plan(record_s=61), seed=1)
    monitor = watch(locked, normal.t_us, normal.current_ma)
    assert monitor.colour == GREEN
    screen = render(monitor, clock, colours=False)
    assert "BÌNH THƯỜNG" in screen and "14:01:00" in screen and "bình thường" in screen

    strange = measured(plan(firmware="B1_nang", record_s=61), seed=2)
    monitor = watch(locked, strange.t_us, strange.current_ma)
    assert monitor.colour == RED
    screen = render(monitor, clock, colours=False)
    assert "bất thường 1/3" in screen and "bất thường 2/3" in screen
    assert "CẢNH BÁO: có thể không phải firmware gốc" in screen


def test_power_off_and_lost_connection_are_grey(locked):
    t_us = np.arange(0, 25_000_000, 1100)
    monitor = watch(locked, t_us, np.zeros(len(t_us)))
    assert monitor.colour == GREY
    assert "MẤT ĐIỆN" in render(monitor, clock, colours=False)
    assert "MẤT KẾT NỐI" in render(monitor, clock, connected=False, colours=False)


def test_waiting_longer_after_power_returns(locked):
    session = measured(plan(record_s=61), seed=1)
    session.current_ma[:2000] = 0
    monitor = watch(locked, session.t_us, session.current_ma, skip_us=300_000_000)
    assert sum("mới có điện lại" in text for _, text in monitor.log) == 5


def test_recorder_restart_begins_again(locked):
    session = measured(plan(record_s=31), seed=1)
    monitor = DeviceMonitor("Nút IoT", locked, "z-score", 10_000_000)
    lines = recorder_lines(session.t_us, session.current_ma)
    boot, _ = feed(monitor, lines, None)
    feed(monitor, [line.replace("ab12cd34", "ffffffff") for line in lines], boot)
    assert len(monitor.log) == 6


def test_sensor_restart_value_is_ignored_live_and_offline(locked, tmp_path):
    chosen = plan(record_s=32)
    folder = write_session(tmp_path / "phien", chosen)
    start_us = load_measured(folder).start_us
    readings = [(1, 27.0), (12, 85.0), (22, 27.5)]
    lines = [f"{start_us + second * 1_000_000},{celsius}" for second, celsius in readings]
    (folder / "temperature.csv").write_text("\n".join(["t_us,temp_c", *lines]) + "\n")
    assert load_measured(folder).windows()["temp_c"].tolist() == [27.0, 27.0, 27.5]

    monitor = DeviceMonitor("Nút IoT", locked, "z-score", 0)
    for second, celsius in readings[:2]:
        monitor.add_temperature(Temperature(second * 1_000_000, celsius))
    assert monitor.temp_c == 27.0


def test_offline_windows_start_at_the_same_sample():
    # Cả hai bên đều bắt đầu đoạn đầu tiên ở mẫu đầu tiên.
    session = measured(plan(record_s=21), seed=1)
    windows = make_windows(session.t_us, session.current_ma, session.t_us[0])
    assert windows["start_us"].tolist() == [0, 10_000_000]
