"""Test việc chọn phiên kế tiếp, lưu trữ và vòng đọc cổng COM."""

import os

import numpy as np
import pytest
from fake_node import packet_line, plan, recorder_lines, write_session

from firmware_anomaly_detection.measure import (
    confirm,
    instructions,
    next_plan,
    record,
    sha256,
    store,
)
from firmware_anomaly_detection.measured import load_measured
from firmware_anomaly_detection.schedule import make_schedule


class FakePort:
    """Cổng COM giả: mỗi lần đọc trả về một nhóm dòng."""

    def __init__(self, batches, error=None):
        self.batches, self.final_error, self.error, self.sent = list(batches), error, None, ""

    def read(self, timeout=0):
        if self.batches:
            return self.batches.pop(0)
        self.error = self.final_error
        return ["# i2c_errors=0 late=1 dropped=0 temp_errors=0"] if "s" in self.sent else []

    def write(self, text):
        self.sent += text


def power_batches(current_ma, t_us):
    lines = recorder_lines(t_us, current_ma)
    return [lines[n : n + 900] for n in range(0, len(lines), 900)]


def test_next_plan_follows_the_schedule(tmp_path):
    plans = make_schedule()
    assert next_plan(plans, tmp_path) == plans[0]
    (tmp_path / plans[0].session_id).mkdir()
    assert next_plan(plans, tmp_path) == plans[1]
    for chosen in plans[1:]:
        (tmp_path / chosen.session_id).mkdir()
    assert next_plan(plans, tmp_path) is None


def test_stored_session_is_identical_and_read_only(tmp_path):
    source = write_session(tmp_path / "tam", plan(record_s=12))
    before = sha256(source / "samples.csv")
    store(source, tmp_path / "raw" / "phien")
    stored = tmp_path / "raw" / "phien" / "samples.csv"
    assert sha256(stored) == before == sha256(source / "samples.csv")
    assert before in (stored.parent / "sha256.txt").read_text()
    assert not stored.stat().st_mode & 0o222
    for path in stored.parent.iterdir():
        os.chmod(path, 0o600)  # để pytest dọn được thư mục tạm trên Windows


def test_whole_session_through_serial_ports(tmp_path):
    t_us = np.arange(0, 20_000_000, 1100)
    recorder = FakePort(power_batches(np.where(t_us < 2_000_000, 0.0, 41.0), t_us))
    receiver = FakePort([[]] * 12 + [[packet_line(9)]])
    record(plan(warmup_s=2, record_s=10), tmp_path / "phien", recorder, receiver, "2027-01-01")
    session = load_measured(tmp_path / "phien")
    assert session.info["complete"] and session.info["node_packets"] == 1
    assert "late=1" in session.info["recorder_totals"]


def test_unplugged_recorder_keeps_what_was_recorded(tmp_path):
    t_us = np.arange(0, 6_000_000, 1100)
    recorder = FakePort(power_batches(np.where(t_us < 2_000_000, 0.0, 41.0), t_us), error="rút cáp")
    record(plan(warmup_s=2, record_s=10), tmp_path / "phien", recorder, FakePort([]), "2027-01-01")
    session = load_measured(tmp_path / "phien")
    assert not session.info["complete"] and len(session.t_us) > 1000


def test_build_name_must_match_before_recording(capsys):
    answers = iter(["a", "B1_NHE"])
    confirm(plan(firmware="B1_nhe"), lambda _: next(answers))
    assert "Chưa khớp" in capsys.readouterr().out
    with pytest.raises(StopIteration):
        next(answers)


def test_instructions_name_the_build_to_upload():
    text = "\n".join(instructions(plan(firmware="B2_day", board=3, mode="T2"), 5, 42, "COM3"))
    assert "-e b2_day -t upload --upload-port COM3" in text and "bo 3, chế độ T2" in text
