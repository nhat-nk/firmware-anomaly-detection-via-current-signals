"""Kiểm tra từng phép tìm lỗi riêng lẻ. Dữ liệu là mô phỏng."""

import pandas as pd
import pytest

from firmware_anomaly_detection.quality import (
    find_order_errors,
    find_reasons,
    find_reboots,
    find_runs,
    is_saturated,
    measure_period,
)


def order_errors(boot_id, seq, t_us):
    samples = pd.DataFrame({"boot_id": list(boot_id), "seq": seq, "t_us": t_us})
    return [(issue.kind, issue.first_row) for issue in find_order_errors(samples)]


def test_period_is_measured_from_data():
    # Một khoảng dài và một chỗ sai thứ tự không làm lệch trung vị.
    assert measure_period(pd.Series([0, 1000, 2000, 9000, 8500, 9500, 10500])) == 1000


@pytest.mark.parametrize("t_us", [[5], [5, 5, 5]])
def test_period_is_unknown_without_forward_steps(t_us):
    assert measure_period(pd.Series(t_us)) is None


def test_time_going_back_and_repeating():
    assert order_errors("aaaa", [0, 1, 2, 3], [0, 1100, 1000, 1000]) == [
        ("time_repeat", 3),
        ("time_back", 2),
    ]


def test_seq_going_back_and_repeating():
    assert order_errors("aaaa", [0, 1, 1, 0], [0, 1100, 2200, 3300]) == [
        ("seq_repeat", 2),
        ("seq_back", 3),
    ]


def test_reboot_is_not_reported_as_going_back():
    assert order_errors("aabb", [7, 8, 0, 1], [7700, 8800, 0, 1100]) == []
    reboots = find_reboots(pd.Series(["a", "a", "b", "b"]))
    assert [(issue.kind, issue.first_row) for issue in reboots] == [("reboot", 2)]


def test_saturation_is_grouped_into_runs():
    raw = pd.Series([32767, 100, 32767, 32767, -32768, 32766])
    runs = find_runs("saturated", is_saturated(raw))
    assert [(run.first_row, run.last_row) for run in runs] == [(0, 0), (2, 4)]


def test_period_far_from_nominal_suggests_wrong_unit():
    # 1,1 thay vì 1100: người ghi lưu ms nhưng khai là us.
    assert "sai đơn vị" in find_reasons([], 1.1, 1100, 0)[0]
    assert find_reasons([], 1188, 1100, 0) == []


def test_losing_exactly_one_percent_is_too_much():
    assert "mất 1.00% số mẫu" in find_reasons([], 1100, 1100, 0.01)[0]
    assert find_reasons([], 1100, 1100, 0.0099) == []
