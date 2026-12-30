"""Test cho báo cáo một phiên đo. Dữ liệu là mô phỏng."""

import numpy as np
import pandas as pd
import pytest
from matplotlib.figure import Figure

from firmware_anomaly_detection.quality import Issue, QualityReport
from firmware_anomaly_detection.report import (
    break_at_gaps,
    find_gap_rows,
    plot_current,
    summarize,
)


@pytest.fixture
def samples():
    """Bảng nhỏ có 5 mẫu. Mẫu đầu ở giây thứ 2, mất mẫu ngay trước dòng 3."""
    return pd.DataFrame(
        {
            "t_us": [2_000_000, 2_500_000, 3_000_000, 5_000_000, 5_500_000],
            "current_ma": [60.0, 62.0, 61.0, 90.0, 60.0],
        }
    )


# Bước 1: summarize


def test_summary_has_exactly_five_numbers(samples):
    assert set(summarize(samples)) == {"rows", "duration_s", "median_ma", "min_ma", "max_ma"}


def test_summary_values(samples):
    summary = summarize(samples)
    assert summary["rows"] == 5
    assert summary["duration_s"] == pytest.approx(3.5)
    assert summary["median_ma"] == 61.0
    assert summary["min_ma"] == 60.0
    assert summary["max_ma"] == 90.0


# Bước 2: break_at_gaps


def test_nan_is_inserted_before_the_row_after_the_gap():
    t_s, current_ma = break_at_gaps(np.array([0.0, 1.0, 5.0]), np.array([60.0, 61.0, 90.0]), [2])
    np.testing.assert_array_equal(t_s, [0.0, 1.0, np.nan, 5.0])
    np.testing.assert_array_equal(current_ma, [60.0, 61.0, np.nan, 90.0])


def test_two_gaps():
    # Vị trí được tính theo mảng ban đầu, chưa có NaN nào.
    t_s, _ = break_at_gaps(np.array([0.0, 2.0, 3.0, 6.0]), np.zeros(4), [1, 3])
    np.testing.assert_array_equal(t_s, [0.0, np.nan, 2.0, 3.0, np.nan, 6.0])


def test_no_gap_changes_nothing():
    t_s, current_ma = break_at_gaps(np.array([0.0, 1.0]), np.array([60.0, 61.0]), [])
    assert t_s.tolist() == [0.0, 1.0]
    assert current_ma.tolist() == [60.0, 61.0]


# Bước 3: plot_current


def draw(samples):
    """Vẽ lên một hình trong bộ nhớ rồi trả về ax để kiểm tra."""
    ax = Figure().subplots()
    plot_current(ax, samples, [3])
    return ax


def test_axes_have_units(samples):
    ax = draw(samples)
    assert ax.get_xlabel() == "Thời gian (s)"
    assert ax.get_ylabel() == "Dòng điện (mA)"


def test_time_starts_at_zero(samples):
    t_s = draw(samples).lines[0].get_xdata()
    assert t_s[0] == 0
    assert np.nanmax(t_s) == pytest.approx(3.5)


def test_line_is_broken_at_the_gap(samples):
    current_ma = draw(samples).lines[0].get_ydata()
    assert np.flatnonzero(np.isnan(current_ma)).tolist() == [3]


# Bước 4: ghép hình


def test_gap_rows_include_lost_and_late_samples():
    # Khoảng trống xuất hiện khi mất mẫu và cả khi lấy mẫu trễ. Vượt thang đo không tạo khoảng trống.
    issues = [Issue("lost", 3, 3, 2), Issue("saturated", 5, 6), Issue("late", 8, 8)]
    quality = QualityReport("thu", 10, 1100.0, 2, 0.17, issues, [])
    assert find_gap_rows(quality) == [3, 8]
