"""Test chia đoạn 10 giây và xử lý lúc mất điện."""

import numpy as np
import pandas as pd
import pytest

from firmware_anomaly_detection.windows import (
    AFTER_OFF,
    FEATURES,
    MISSING,
    OFF,
    OK,
    five_numbers,
    make_windows,
)

T = np.arange(0, 60_000_000, 1100)


def test_five_numbers():
    values = np.arange(1.0, 102.0)
    assert five_numbers(values) == pytest.approx([51, 29.155, 1, 101, 91], abs=0.001)


def test_windows_follow_each_other():
    windows = make_windows(T, np.where(T < 20_000_000, 40.0, 50.0), 0)
    assert windows["start_us"].tolist() == [n * 10_000_000 for n in range(6)]
    assert windows["mean_ma"].tolist() == [40, 40, 50, 50, 50, 50]
    assert set(windows["status"]) == {OK}


def test_windows_start_after_warmup_and_drop_the_rest():
    windows = make_windows(T, np.full(len(T), 40.0), 25_000_000)
    assert windows["start_us"].tolist() == [25_000_000, 35_000_000, 45_000_000]


def test_power_cut_skips_the_next_ten_seconds():
    current = np.where((T >= 12_000_000) & (T < 17_000_000), 0.0, 40.0)
    windows = make_windows(T, current, 0)
    assert windows["status"].tolist() == [OK, OFF, AFTER_OFF, OK, OK, OK]


def test_wait_after_power_cut_can_be_longer():
    current = np.where((T >= 12_000_000) & (T < 17_000_000), 0.0, 40.0)
    windows = make_windows(T, current, 0, skip_after_off_us=30_000_000)
    assert windows["status"].tolist() == [OK, OFF, AFTER_OFF, AFTER_OFF, AFTER_OFF, OK]


def test_a_few_low_samples_are_not_a_power_cut():
    current = np.full(len(T), 40.0)
    current[100:109] = 0
    assert make_windows(T, current, 0)["status"].iloc[0] == OK


def test_window_with_many_lost_samples_is_not_used():
    keep = (T < 10_000_000) | (T > 12_000_000)
    windows = make_windows(T[keep], np.full(keep.sum(), 40.0), 0)
    assert windows["status"].tolist() == [OK, MISSING, OK, OK, OK, OK]
    assert windows.loc[1, FEATURES].isna().all()


def test_temperature_is_the_latest_reading():
    temperature = pd.DataFrame({"t_us": [15_000_000, 25_000_000], "temp_c": [27.0, 28.0]})
    windows = make_windows(T, np.full(len(T), 40.0), 0, temperature)
    assert np.isnan(windows["temp_c"].iloc[0])
    assert windows["temp_c"].tolist()[1:] == [27, 28, 28, 28, 28]
