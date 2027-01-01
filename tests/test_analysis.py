"""Test từ tạo thêm dữ liệu, hiệu chỉnh nhiệt độ, khóa mô hình đến chấm điểm.

Dữ liệu là giả lập. Các test kiểm tra cách tính, không kiểm tra độ chính xác của đề tài.
"""

import json

import numpy as np
import pandas as pd
import pytest
from fake_node import measured, plan

from firmware_anomaly_detection.augment import (
    DAYS,
    AugmentSettings,
    all_copies,
    learn_settings,
    make_copy,
)
from firmware_anomaly_detection.dataset import export
from firmware_anomaly_detection.detectors import make_detectors
from firmware_anomaly_detection.evaluate import (
    BOARD_3,
    GENERATED,
    MAIN,
    REAL,
    evaluate,
    without_restarts,
)
from firmware_anomaly_detection.io import raw_to_ma
from firmware_anomaly_detection.model import load_lock, save_lock, train_and_lock
from firmware_anomaly_detection.repeat import between_sessions
from firmware_anomaly_detection.schedule import EVENT, TEST, THRESHOLD
from firmware_anomaly_detection.temperature import TemperatureEffect, fit_temperature
from firmware_anomaly_detection.windows import FEATURES

SETTINGS = AugmentSettings(
    slope_ma_per_c=0.1, session_ma=0.3, reference_c=27.0, mode_ma={"T1": 43.0, "T2": 44.0}
)


def train_sessions(temps=(27.0,)):
    return [
        measured(plan(f"hoc_{n}", mode=f"T{n % 2 + 1}"), seed=n, temp_c=temps[n % len(temps)])
        for n in range(4)
    ]


def threshold_sessions(temps=(27.0,)):
    return [
        measured(
            plan(f"nguong_{n}", mode=f"T{n % 2 + 1}", part=2, purpose=THRESHOLD, record_s=600),
            seed=10 + n,
            temp_c=temps[n % len(temps)],
        )
        for n in range(2)
    ]


@pytest.fixture(scope="module")
def locked():
    return train_and_lock(train_sessions(), threshold_sessions())


# Tạo thêm dữ liệu


def test_copy_zero_is_the_measured_session():
    session = measured(plan())
    assert make_copy(session, 0, SETTINGS) is session


def test_copies_are_repeatable_and_leave_the_original_alone():
    session = measured(plan())
    original = session.current_ma.copy()
    first, again = make_copy(session, 1, SETTINGS), make_copy(session, 1, SETTINGS)
    assert np.array_equal(first.current_ma, again.current_ma)
    assert not np.array_equal(first.current_ma, make_copy(session, 2, SETTINGS).current_ma)
    assert np.array_equal(session.current_ma, original)


def test_copy_changes_stay_small_and_follow_temperature():
    session = measured(plan(purpose=TEST))
    for number in range(1, 7):
        copy = make_copy(session, number, SETTINGS)
        warmer_c = copy.temperature["temp_c"].iloc[0] - 27
        assert abs(warmer_c) <= 3
        change = copy.current_ma.mean() - session.current_ma.mean()
        assert abs(change - 0.1 * warmer_c) < 4 * SETTINGS.session_ma


def test_copies_of_training_sessions_do_not_spread_wider_than_real_ones():
    """Phiên lệch sẵn 2 mA thì các bản tạo thêm vẫn nằm quanh trung bình của chế độ đó."""
    session = measured(plan())
    level = session.current_ma.mean()
    settings = AugmentSettings(0.0, 0.3, 27.0, {"T1": level - 2})
    means = [make_copy(session, n, settings).current_ma.mean() for n in range(1, 200)]
    assert np.mean(means) == pytest.approx(level - 2, abs=0.1)
    assert np.std(means) == pytest.approx(0.3, abs=0.06)


def test_short_sessions_drift_less_than_long_ones():
    def drift(record_s):
        session = measured(plan(purpose=TEST, record_s=record_s))
        change = make_copy(session, 1, SETTINGS).current_ma - session.current_ma
        tenth = len(change) // 10
        return abs(change[-tenth:].mean() - change[:tenth].mean())

    assert drift(1800) == pytest.approx(6 * drift(300), rel=0.15)


def test_spread_does_not_count_the_effect_of_temperature():
    sessions = [
        measured(plan(f"p{n}", mode=f"T{n % 2 + 1}"), seed=1, temp_c=24 + n) for n in range(6)
    ]
    effect = fit_temperature(sessions)
    without = TemperatureEffect(0.0, effect.reference_c, effect.range_c)
    assert learn_settings(sessions, effect).session_ma < learn_settings(sessions, without).session_ma / 3


def test_power_cut_stays_a_power_cut_in_copies():
    session = measured(plan())
    session.current_ma[:5000] = 0
    assert (make_copy(session, 1, SETTINGS).current_ma[:5000] == 0).all()


def test_number_of_days():
    assert DAYS == {1: 7, 2: 3, 3: 5}
    assert len(all_copies(measured(plan(part=3)), SETTINGS)) == 5


def test_spread_between_sessions_is_measured_within_each_mode():
    table = pd.DataFrame({"mode": ["T1", "T1", "T2", "T2"], "ma": [41.0, 43.0, 51.0, 53.0]})
    assert between_sessions(table) == pytest.approx(2**0.5)


# Nhiệt độ


def test_slope_is_found_from_sessions_at_different_temperatures():
    sessions = [
        measured(plan(f"p{n}", mode=f"T{n % 2 + 1}"), seed=1, temp_c=24 + n) for n in range(6)
    ]
    effect = fit_temperature(sessions)
    assert effect.usable and effect.range_c == pytest.approx(5)
    assert effect.slope_ma_per_c == pytest.approx(0.05, abs=0.01)  # giá trị đặt trong fake_node


def test_narrow_temperature_range_is_not_used(locked):
    assert not fit_temperature(train_sessions(temps=(27.0, 29.0))).usable
    assert list(locked.methods) == ["z-score", "Isolation Forest", "LOF", "One-Class SVM"]
    assert locked.augment.slope_ma_per_c == 0


def test_wide_temperature_range_gives_results_before_and_after_correction():
    temps = (25.0, 25.5, 28.5, 29.0)
    locked = train_and_lock(train_sessions(temps), threshold_sessions())
    assert len(locked.methods) == 8
    assert sum(method.corrected for method in locked.methods.values()) == 4


def test_correction_moves_levels_but_not_the_spread():
    windows = pd.DataFrame({name: [50.0, 50.0] for name in FEATURES} | {"temp_c": [30.0, np.nan]})
    corrected = TemperatureEffect(0.5, 26.0, 5.0).correct(windows)
    assert corrected["mean_ma"].tolist() == [48.0, 50.0]
    assert corrected["std_ma"].tolist() == [50.0, 50.0]


# Mô hình và khóa


def test_every_detector_gives_strange_data_a_higher_score():
    random = np.random.default_rng(0)
    normal = random.normal(0, 1, (300, 5))
    for name, detector in make_detectors().items():
        detector.fit(normal)
        scores = detector.score(np.vstack([np.zeros(5), np.full(5, 8.0)]))
        assert scores[1] > scores[0], name


def test_threshold_sessions_never_raise_an_alarm(locked):
    from firmware_anomaly_detection.alarm import session_result

    for session in threshold_sessions():
        for copy in all_copies(session, locked.augment):
            windows = copy.windows()
            for name, method in locked.methods.items():
                assert not session_result(windows, locked.scores(name, windows), method.threshold)[0]


def test_readable_score_is_one_at_the_threshold(locked):
    for name, method in locked.methods.items():
        assert locked.readable(name, method.threshold) == pytest.approx(1)
        assert locked.readable(name, method.normal) == 0


def test_only_original_firmware_on_board_1_may_be_learnt():
    with pytest.raises(ValueError, match="không phải firmware A"):
        train_and_lock([measured(plan(firmware="B1_nhe"))], threshold_sessions())
    with pytest.raises(ValueError, match="không phải firmware A"):
        train_and_lock([measured(plan(board=3))], threshold_sessions())


def test_lock_cannot_be_replaced_or_changed(locked, tmp_path):
    save_lock(tmp_path / "khoa", locked, ["hoc_0"])
    with pytest.raises(FileExistsError):
        save_lock(tmp_path / "khoa", locked, ["hoc_0"])
    loaded = load_lock(tmp_path / "khoa")
    windows = measured(plan(firmware="B1_nang")).windows()
    for name in locked.methods:
        assert np.array_equal(loaded.scores(name, windows), locked.scores(name, windows))
    with open(tmp_path / "khoa" / "mo_hinh.joblib", "ab") as file:
        file.write(b"x")
    with pytest.raises(ValueError, match="đã bị thay đổi"):
        load_lock(tmp_path / "khoa")


# Chấm điểm


def test_evaluation_keeps_groups_apart(locked, tmp_path):
    def test_plan(name, firmware, board=1, **changes):
        return plan(name, firmware, board=board, part=3, **({"purpose": TEST} | changes))

    sessions = [
        measured(test_plan("a", "A"), seed=21),
        measured(test_plan("b", "B1_nang"), seed=22),
        measured(test_plan("c", "B2_day", board=3), seed=23),
        measured(test_plan("d", "B_bi_mat"), seed=24),
        measured(test_plan("e", "A", purpose=EVENT, event="doi_che_do"), seed=25),
    ]
    tables = evaluate(locked, sessions, tmp_path / "ket_qua")
    metrics = tables["chi_so"]
    assert set(metrics["nhom"]) == {MAIN, BOARD_3}
    main = metrics[(metrics["nhom"] == MAIN) & (metrics["nguon"] == REAL)]
    assert set(main["phien_la"]) == {1} and set(main["phien_binh_thuong"]) == {1}
    generated = metrics[(metrics["nhom"] == MAIN) & (metrics["nguon"] == GENERATED)]
    assert set(generated["phien_la"]) == {4} and generated["recall_thap"].isna().all()
    per_session = tables["tung_phien"]
    assert (per_session["phien"] == "e").sum() == 4  # tình huống không tạo thêm bản nào
    assert set(tables["theo_firmware"]["ban_chay"]) == {"A", "B1_nang", "B2_day", "B_bi_mat", "doi_che_do"}
    note = (tmp_path / "ket_qua" / "ghi_chu.txt").read_text(encoding="utf-8")
    assert "được tạo từ 3 buổi đo trong 2 ngày" in note
    with pytest.raises(FileExistsError):
        evaluate(locked, sessions, tmp_path / "ket_qua")


def test_brownout_in_a_test_session_is_reported_both_ways(locked, tmp_path):
    chosen = plan("a", "A", part=3, purpose=TEST)
    other = plan("b", "B1_nang", part=3, purpose=TEST)
    restarted = measured(chosen, seed=31, restarts=[{"t_us": 95_000_000, "reason": 9}])
    metrics = evaluate(locked, [restarted, measured(other, seed=32)], tmp_path / "x")["chi_so"]
    real = metrics[metrics["nguon"] == REAL]
    assert set(real["cach_tinh"]) == {"đủ phiên", "bỏ đoạn khởi động lại"}
    assert set(real["phien_la"]) == {1} and set(real["phien_binh_thuong"]) == {1}


def test_brownout_while_warming_up_does_not_change_the_result(locked, tmp_path):
    sessions = [
        measured(plan("a", "A", part=3, purpose=TEST), seed=31),
        measured(plan("b", "B1_nang", part=3, purpose=TEST), seed=32),
    ]
    early = {"t_us": sessions[0].start_us - 60_000_000, "reason": 9}
    sessions[0].info["restarts"] = [early]
    metrics = evaluate(locked, sessions, tmp_path / "x")["chi_so"]
    assert set(metrics["cach_tinh"]) == {"đủ phiên"}


def test_windows_touching_a_restart_are_removed():
    windows = pd.DataFrame({"start_us": [n * 10_000_000 for n in range(6)]})
    kept = without_restarts(windows, [25_000_000])
    assert kept["start_us"].tolist() == [0, 10_000_000, 40_000_000, 50_000_000]


# Bộ dữ liệu 15 ngày


def test_dataset_says_where_it_comes_from(tmp_path):
    sessions = [
        measured(plan("m1", record_s=20), seed=1),
        measured(plan("m2", part=2, purpose=THRESHOLD, record_s=20), seed=2),
        measured(plan("m3", "B2_day", part=3, purpose=TEST, record_s=20), seed=3),
    ]
    folder = tmp_path / "bo"
    catalog = export(sessions, SETTINGS, folder)
    assert sorted(catalog["ngay"]) == list(range(1, 16))
    assert catalog.groupby("tap")["ngay"].count().to_dict() == {"huấn luyện": 7, THRESHOLD: 3, TEST: 5}
    sources = pd.read_csv(folder / "nguon_goc.csv")
    assert sources[sources["nguon"] == REAL]["ngay"].tolist() == [1, 8, 11]
    assert "Đây không phải 15 ngày đo thật" in (folder / "README.md").read_text(encoding="utf-8")

    first = pd.read_csv(folder / "ngay_01" / "phien_01.csv.gz")
    current = raw_to_ma(first["shunt_raw"], 2.5, 0.1121)
    assert np.abs(current - sessions[0].current_ma).max() < 0.012  # sai số do làm tròn
    assert json.dumps(first.columns.tolist()) == '["t_us", "shunt_raw"]'
