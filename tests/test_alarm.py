"""Test quy tắc cảnh báo: từ 3 đoạn bất thường trong 5 phút."""

import numpy as np
import pandas as pd

from firmware_anomaly_detection.alarm import (
    count_recent_odd,
    session_result,
    span_scores,
)
from firmware_anomaly_detection.windows import OFF, OK


def table(scores, off=()):
    status = [OFF if n in off else OK for n in range(len(scores))]
    return pd.DataFrame({"start_us": np.arange(len(scores)) * 10_000_000, "status": status})


def test_two_odd_windows_are_not_enough():
    scores = [0, 9, 0, 9, 0, 0]
    assert session_result(table(scores), scores, 5) == (False, None, 0)


def test_third_odd_window_raises_the_alarm():
    scores = [0, 9, 0, 9, 0, 9, 0]
    alarmed, after_s, highest = session_result(table(scores), scores, 5)
    assert (alarmed, after_s, highest) == (True, 60, 9)


def test_score_equal_to_threshold_is_not_odd():
    scores = [5, 5, 5, 5]
    assert session_result(table(scores), scores, 5)[0] is False


def test_odd_windows_more_than_five_minutes_apart_do_not_add_up():
    scores = np.zeros(62)
    scores[[0, 30, 60]] = 9
    assert not session_result(table(scores), scores, 5)[0]
    scores[[0, 15, 29]] = 9  # đoạn 0 và đoạn 29 cùng nằm trong 30 đoạn liên tiếp
    assert session_result(table(scores), scores, 5)[1] == 300


def test_unusable_windows_never_count():
    scores = [9, 9, 9, 0]
    assert not session_result(table(scores, off=[1]), scores, 5)[0]


def test_counting_and_span_score_agree():
    random = np.random.default_rng(3)
    scores = random.normal(0, 1, 80)
    windows = table(scores, off=[5, 6, 40])
    valid = windows["status"] == OK
    spans = span_scores(windows["start_us"], scores, valid)
    for last in range(80):
        odd = count_recent_odd(windows["start_us"][: last + 1], scores[: last + 1], valid[: last + 1], 1)
        assert (odd >= 3) == (spans[last] > 1)
