"""Test cho hàm find_gaps: mất mẫu, lấy mẫu trễ và các trường hợp biên."""

import pytest

from firmware_anomaly_detection.gaps import find_gaps


def gaps(seq, t_us):
    """Gọi find_gaps với chu kỳ 1000 µs, cho phép trễ thêm 500 µs."""
    return find_gaps(seq, t_us, 1000, 500)


def test_no_gap():
    assert gaps([0, 1, 2, 3], [0, 1000, 2000, 3000]) == []


@pytest.mark.parametrize("seq, t_us", [([], []), ([0], [0])])
def test_too_short_to_have_a_gap(seq, t_us):
    assert gaps(seq, t_us) == []


def test_lost_samples():
    # Có số 2 rồi tới số 5: mất số 3 và số 4.
    assert gaps([0, 1, 2, 5, 6], [0, 1000, 2000, 5000, 6000]) == [(3, "lost", 2)]


def test_recorder_was_late_but_lost_nothing():
    assert gaps([0, 1, 2, 3], [0, 1000, 4000, 5000]) == [(2, "late", 0)]


def test_small_delay_is_allowed():
    # Trễ đúng bằng mức cho phép thì chưa tính là lỗi.
    assert gaps([0, 1, 2], [0, 1500, 2500]) == []


def test_several_gaps_in_order():
    assert gaps([0, 2, 3, 4, 9], [0, 2000, 6000, 7000, 12000]) == [
        (1, "lost", 1),
        (2, "late", 0),
        (4, "lost", 4),
    ]


def test_seq_can_start_anywhere():
    assert gaps([100, 101, 103], [0, 1000, 3000]) == [(2, "lost", 1)]


def test_repeated_or_backward_seq_is_ignored():
    # Kể cả khi thời gian giữa hai dòng đó rất dài.
    assert gaps([5, 5, 4], [0, 9000, 18000]) == []


def test_first_row_is_not_compared_with_last():
    # Dòng đầu không có dòng liền trước. Nếu lỡ so với dòng cuối, hàm sẽ báo mất 5 mẫu.
    assert gaps([9, 3], [0, 1000]) == []
