"""Test cho ba hàm chọn mẫu. Dữ liệu là mô phỏng."""

import numpy as np
import pandas as pd
import pytest

from firmware_anomaly_detection.io import raw_to_ma
from firmware_anomaly_detection.selection import after_warmup, mean_current, valid_samples
from firmware_anomaly_detection.simulate import make_session


# Bước 1: after_warmup


def test_warmup_is_counted_from_the_first_sample():
    t_us = np.array([5000, 6000, 7000, 8000])
    assert after_warmup(t_us, 2000).tolist() == [False, False, True, True]


def test_zero_warmup_keeps_everything():
    assert after_warmup(np.array([10, 20, 30]), 0).tolist() == [True, True, True]


def test_warmup_longer_than_session_keeps_nothing():
    assert after_warmup(np.array([0, 1000, 2000]), 9000).tolist() == [False, False, False]


def test_warmup_works_on_part_of_a_table():
    # Cột lấy từ một phần của bảng giữ nguyên số dòng cũ, nên dòng đầu ở đây là dòng 3.
    t_us = pd.Series([5000, 6000, 7000], index=[3, 4, 5])
    assert after_warmup(t_us, 1000).tolist() == [False, True, True]


# Bước 2: valid_samples


def test_saturated_samples_are_not_valid():
    shunt_raw = np.array([2400, 32767, -32768, 2410])
    assert valid_samples(shunt_raw, np.array([0, 0, 0, 0])).tolist() == [True, False, False, True]


def test_flagged_samples_are_not_valid():
    # flag có thể là số bất kỳ khác 0, không chỉ là 1.
    shunt_raw = np.array([2400, 2400, 2400])
    assert valid_samples(shunt_raw, np.array([0, 1, 4])).tolist() == [True, False, False]


def test_sample_with_both_problems_is_not_valid():
    assert valid_samples(np.array([32767, 2400]), np.array([1, 0])).tolist() == [False, True]


# Bước 3: mean_current


def test_mean_uses_only_kept_samples():
    keep = np.array([True, False, True])
    assert mean_current(np.array([60.0, 900.0, 80.0]), keep) == pytest.approx(70.0)


def test_mean_is_unknown_when_nothing_is_kept():
    assert mean_current(np.array([60.0, 80.0]), np.array([False, False])) is None


def test_whole_session_from_raw_values_to_mean_current():
    # Ghép cả ba hàm trên một phiên mô phỏng dài 5,5 giây, có 5 mẫu vượt thang đo.
    _, samples = make_session()
    samples.loc[3000:3004, "shunt_raw"] = 32767
    keep = after_warmup(samples["t_us"], 1_000_000) & valid_samples(
        samples["shunt_raw"], samples["flag"]
    )
    current_ma = raw_to_ma(samples["shunt_raw"], 2.5, 0.1)
    assert (~keep).sum() == 910 + 5
    assert mean_current(current_ma, keep) == pytest.approx(66.6, abs=0.1)
    assert current_ma.mean() > mean_current(current_ma, keep)
