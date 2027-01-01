"""Chạy thử các chương trình đúng như khi gõ lệnh, trên một lịch đo thu nhỏ với dữ liệu giả lập."""

import os
import subprocess
import sys

import pandas as pd
import pytest
from fake_node import plan, write_session

from firmware_anomaly_detection.schedule import (
    EVENT,
    TEST,
    THRESHOLD,
    TRAIN,
    write_schedule,
)

PLANS = [
    plan("h1", purpose=TRAIN, warmup_s=3),
    plan("h2", mode="T2", purpose=TRAIN, warmup_s=3),
    plan("n1", part=2, purpose=THRESHOLD, warmup_s=3, record_s=400),
    plan("n2", mode="T2", part=2, purpose=THRESHOLD, warmup_s=3, record_s=400),
    plan("t1", part=2, purpose=EVENT, event="doi_che_do", record_s=60),
    plan("k1", part=3, purpose=TEST, warmup_s=3),
    plan("k2", "B1_nang", part=3, purpose=TEST, warmup_s=3),
]


@pytest.fixture(scope="module")
def workplace(tmp_path_factory):
    folder = tmp_path_factory.mktemp("du_an")
    write_schedule(folder / "lich.csv", PLANS)
    for seed, chosen in enumerate(PLANS):
        write_session(folder / "raw" / chosen.session_id, chosen, seed)
    return folder


def run(workplace, program, *arguments, expect=0):
    result = subprocess.run(
        [sys.executable, "-m", f"firmware_anomaly_detection.{program}", *map(str, arguments)],
        capture_output=True, text=True, encoding="utf-8", cwd=workplace, timeout=120,
        env=os.environ | {"PYTHONIOENCODING": "utf-8"},
    )
    assert result.returncode == expect, result.stdout + result.stderr
    return result.stdout + result.stderr


def test_from_measured_sessions_to_results(workplace):
    common = ["--lich", "lich.csv", "--du-lieu", "raw"]
    assert "Từ đây không chỉnh" in run(workplace, "lock", *common, "--ra", "khoa")
    assert "không huấn luyện lại" in run(workplace, "lock", *common, "--ra", "khoa", expect=1)

    run(workplace, "evaluate", *common, "--khoa", "khoa", "--ra", "ket_qua")
    first = pd.read_csv(workplace / "ket_qua" / "tung_phien.csv")
    run(workplace, "evaluate", *common, "--khoa", "khoa", "--ra", "lan_2")
    pd.testing.assert_frame_equal(first, pd.read_csv(workplace / "lan_2" / "tung_phien.csv"))

    assert "15 ngày" in run(workplace, "dataset", *common, "--khoa", "khoa", "--ra", "bo")
    screen = run(
        workplace, "monitor", "--phat-lai", "raw/k1", "raw/k2", "--khoa", "khoa", "--nhanh", 100000
    )
    assert "đã hết" in screen and "CẢNH BÁO" in screen


def test_missing_sessions_stop_the_lock(workplace):
    arguments = ["--lich", "lich.csv", "--du-lieu", "trong", "--ra", "khoa_2"]
    assert "Chưa có dữ liệu của: h1" in run(workplace, "lock", *arguments, expect=1)
    assert not (workplace / "khoa_2").exists()


def test_schedule_can_be_listed_without_a_board(workplace):
    text = run(workplace, "measure", "--xem", "--lich", "lich.csv", "--du-lieu", "raw")
    assert text.count("xong") == len(PLANS)
