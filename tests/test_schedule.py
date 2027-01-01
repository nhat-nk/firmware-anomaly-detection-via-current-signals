"""Test lịch đo so với kế hoạch v2.0."""

from collections import Counter
from pathlib import Path

from firmware_anomaly_detection.schedule import (
    EVENT,
    EVENTS,
    ORIGINAL,
    SECRET,
    SIX_BUILDS,
    TEST,
    THRESHOLD,
    TRAIN,
    make_schedule,
    read_schedule,
    write_schedule,
)

PLANS = make_schedule()


def test_saved_schedule_has_not_changed():
    path = Path(__file__).parent.parent / "configs" / "lich_do.csv"
    assert read_schedule(path) == PLANS


def test_file_keeps_every_field(tmp_path):
    write_schedule(tmp_path / "lich.csv", PLANS)
    assert read_schedule(tmp_path / "lich.csv") == PLANS


def test_number_of_sessions():
    assert Counter(plan.purpose for plan in PLANS) == {TRAIN: 8, THRESHOLD: 4, EVENT: 4, TEST: 26}
    assert len({plan.session_id for plan in PLANS}) == 42


def test_model_learns_only_from_original_firmware_on_board_1():
    learned = [plan for plan in PLANS if plan.part < 3]
    assert {(plan.firmware, plan.board) for plan in learned} == {("A", 1)}
    for purpose in [TRAIN, THRESHOLD]:
        modes = Counter(plan.mode for plan in learned if plan.purpose == purpose)
        assert modes["T1"] == modes["T2"]


def test_each_board_runs_all_six_builds_in_both_modes():
    tests = [plan for plan in PLANS if plan.purpose == TEST and plan.firmware != SECRET]
    counts = Counter((plan.board, plan.mode, plan.firmware) for plan in tests)
    assert len(counts) == 2 * 2 * len(SIX_BUILDS) and set(counts.values()) == {1}
    assert [plan.board for plan in PLANS if plan.part == 3] == [1] * 13 + [3] * 13


def test_last_part_mixes_modes_and_firmware():
    for board in [1, 3]:
        tests = [plan for plan in PLANS if plan.part == 3 and plan.board == board]
        assert [plan.mode for plan in tests] == ["T1", "T2"] * 6 + ["T1"]
        assert tests[-1].firmware == SECRET
        for first in range(0, 12, 3):
            group = [plan.firmware for plan in tests[first:first + 3]]
            assert sum(firmware in ORIGINAL for firmware in group) == 1


def test_actions_happen_while_recording():
    for seconds, actions in EVENTS.values():
        times = [at for at, _ in actions]
        assert times == sorted(times) and times[-1] < seconds
