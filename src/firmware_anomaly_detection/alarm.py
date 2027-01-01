"""Quy tắc cảnh báo: có từ 3 đoạn bất thường trong 5 phút gần nhất."""

import numpy as np

from firmware_anomaly_detection.windows import OK, WINDOW_US

SPAN_US = 300_000_000
ODD_WINDOWS = 3


def span_scores(start_us, scores, valid):
    """Với mỗi đoạn: điểm cao thứ ba trong 5 phút tính tới hết đoạn đó.

    Điểm này lớn hơn ngưỡng đúng khi có ít nhất 3 đoạn vượt ngưỡng, tức là có cảnh báo.
    Chưa đủ 3 đoạn dùng được thì điểm là âm vô cùng.
    """
    start_us, scores, valid = np.asarray(start_us), np.asarray(scores), np.asarray(valid)
    result = np.full(len(scores), -np.inf)
    for last in range(len(scores)):
        recent = start_us[: last + 1] >= start_us[last] + WINDOW_US - SPAN_US
        candidates = scores[: last + 1][recent & valid[: last + 1]]
        if len(candidates) >= ODD_WINDOWS:
            result[last] = np.sort(candidates)[-ODD_WINDOWS]
    return result


def count_recent_odd(start_us, scores, valid, threshold):
    """Số đoạn bất thường trong 5 phút gần nhất, tính tới đoạn cuối cùng."""
    start_us, scores, valid = np.asarray(start_us), np.asarray(scores), np.asarray(valid)
    recent = start_us >= start_us[-1] + WINDOW_US - SPAN_US
    return int((scores[recent & valid] > threshold).sum())


def session_result(windows, scores, threshold):
    """Trả về (có cảnh báo không, sau bao nhiêu giây, điểm cao nhất của các khoảng 5 phút)."""
    spans = span_scores(windows["start_us"], scores, windows["status"] == OK)
    highest = float(spans.max()) if len(spans) else -np.inf
    places = np.flatnonzero(spans > threshold)
    if len(places) == 0:
        return False, None, highest
    end_us = windows["start_us"].iloc[places[0]] + WINDOW_US
    return True, float(end_us - windows["start_us"].iloc[0]) / 1e6, highest
