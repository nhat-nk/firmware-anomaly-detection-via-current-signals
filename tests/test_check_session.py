"""Kiểm tra cả quy trình trên phiên mô phỏng: ghi ra tệp, đọc lại, tìm lỗi rồi kết luận."""

import hashlib

import numpy as np
import pytest

from firmware_anomaly_detection.io import load_session
from firmware_anomaly_detection.quality import check_session, format_report
from firmware_anomaly_detection.simulate import drop_rows, make_session, write_session


@pytest.fixture
def check(tmp_path):
    """Ghi phiên ra tệp, đọc lại rồi kiểm tra, giống hệt khi dùng thật."""

    def run(info, samples):
        folder = write_session(tmp_path, info, samples)
        before = hashlib.sha256((folder / "samples.csv").read_bytes()).hexdigest()
        session = load_session(folder)
        report = check_session(session)
        assert len(session.samples) == report.rows == len(samples)
        assert hashlib.sha256((folder / "samples.csv").read_bytes()).hexdigest() == before
        return report

    return run


def kinds(report):
    return {issue.kind for issue in report.issues}


def test_good_session_is_usable(check):
    report = check(*make_session())
    assert report.usable
    assert report.issues == []


@pytest.mark.parametrize("factor", [0.92, 1.08])
def test_period_off_by_8_percent_is_not_lost_data(check, factor):
    report = check(*make_session(period_us=round(1100 * factor)))
    assert report.usable
    assert report.lost == 0
    assert report.issues == []


def test_dropping_1_5_percent_is_reported(check):
    info, samples = make_session()
    report = check(info, drop_rows(samples, 0.015))
    assert report.lost == 75
    assert report.lost_fraction == pytest.approx(0.015)
    assert not report.usable


def test_losing_a_little_is_reported_but_usable(check):
    info, samples = make_session()
    report = check(info, drop_rows(samples, 0.005))
    assert report.lost == 25
    assert report.usable


def test_late_recorder_is_reported_but_usable(check):
    info, samples = make_session()
    samples.loc[3000:, "t_us"] += 5000
    report = check(info, samples)
    assert [(issue.kind, issue.first_row) for issue in report.issues] == [("late", 3000)]
    assert report.lost == 0
    assert report.usable


def test_time_going_back(check):
    info, samples = make_session()
    samples.loc[1000, "t_us"] = samples.loc[999, "t_us"] - 500
    report = check(info, samples)
    assert "time_back" in kinds(report)
    assert not report.usable


def test_time_repeating(check):
    info, samples = make_session()
    samples.loc[1000, "t_us"] = samples.loc[999, "t_us"]
    report = check(info, samples)
    assert "time_repeat" in kinds(report)
    assert not report.usable


def test_reboot_in_the_middle(check):
    info, samples = make_session()
    samples.loc[2500:, "boot_id"] = "b2"
    samples.loc[2500:, "seq"] -= 2500
    samples.loc[2500:, "t_us"] -= samples.loc[2500, "t_us"]
    report = check(info, samples)
    assert kinds(report) == {"reboot"}
    assert not report.usable


def test_saturation(check):
    info, samples = make_session()
    samples.loc[2000:2004, "shunt_raw"] = 32767
    report = check(info, samples)
    assert [(i.kind, i.first_row, i.last_row) for i in report.issues] == [("saturated", 2000, 2004)]
    assert not report.usable


def test_recorder_flag_is_reported(check):
    info, samples = make_session()
    samples.loc[10, "flag"] = 1
    assert kinds(check(info, samples)) == {"flagged"}


def test_time_saved_in_ms_but_declared_us(check):
    info, samples = make_session()
    samples["t_us"] //= 1000
    report = check(info, samples)
    assert not report.usable
    assert any("sai đơn vị" in reason for reason in report.reasons)


def test_session_longer_than_72_minutes(check):
    # Bộ đếm micro giây 32 bit quay về 0 sau khoảng 71,6 phút. Cột t_us dùng 64 bit nên không bị.
    info, samples = make_session(rows=1_100_000, period_us=4400)
    minutes = np.ptp(samples["t_us"]) / 60e6
    assert minutes > 72
    report = check(info | {"nominal_period_us": 4400}, samples)
    assert report.usable
    assert report.issues == []


def test_32_bit_time_wrapping_is_caught(check):
    # Nếu bộ ghi lỡ dùng bộ đếm 32 bit, thời gian sẽ nhảy lùi về 0 giữa phiên.
    info, samples = make_session(start_us=2**32 - 2_000_000)
    samples["t_us"] %= 2**32
    report = check(info, samples)
    assert [issue.kind for issue in report.issues] == ["time_back"]
    assert not report.usable


def test_report_uses_line_numbers_of_the_file(check):
    info, samples = make_session()
    report = check(info, samples.drop(index=100).reset_index(drop=True))
    # Mẫu 99 ở dòng 101 của tệp, nên mẫu 101 nằm ở dòng 102.
    assert "mất mẫu: 1 đoạn, ở dòng 102" in format_report(report)
