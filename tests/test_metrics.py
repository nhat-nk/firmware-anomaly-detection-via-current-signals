"""Test các chỉ số tính theo phiên, so với số tính tay."""

import pytest

from firmware_anomaly_detection.metrics import clopper_pearson, session_metrics


def test_intervals_quoted_in_the_plan():
    assert clopper_pearson(8, 8) == pytest.approx((0.631, 1.0), abs=0.001)
    assert clopper_pearson(0, 4) == pytest.approx((0.0, 0.602), abs=0.001)


def test_hand_computed_example():
    strange = [True] * 8 + [False] * 4
    alarmed = [True] * 6 + [False] * 2 + [True] + [False] * 3
    metrics = session_metrics(strange, alarmed)
    assert (metrics["phat_hien"], metrics["bao_nham"]) == (6, 1)
    assert metrics["recall"] == 0.75
    assert metrics["precision"] == pytest.approx(6 / 7)
    assert metrics["f1"] == pytest.approx(0.8)
    assert metrics["ti_le_bao_nham"] == 0.25


def test_no_alarm_at_all_has_no_precision():
    metrics = session_metrics([True, False], [False, False])
    assert metrics["precision"] is None
    assert metrics["f1"] == 0
