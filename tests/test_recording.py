"""Test quy trình ghi một phiên, với nút và bo 2 giả lập."""

import json

import numpy as np
import pandas as pd
from fake_node import (
    current,
    packet_line,
    plan,
    recorder_lines,
    session_info,
    write_session,
)

from firmware_anomaly_detection.recording import (
    RECORDING,
    WAIT_OFF,
    WAIT_ON,
    WAIT_READY,
    SessionRecorder,
    find_notes,
    find_problems,
    write_json,
)
from firmware_anomaly_detection.schedule import EVENT, TEST


def start(tmp_path, chosen, **options):
    told = []
    return SessionRecorder(chosen, tmp_path / "phien", told.append, **options), told


def power(seconds, current_ma, start_s=0):
    """Dòng chữ của bo 2 khi dòng điện không đổi."""
    t_us = np.arange(start_s * 1_000_000, (start_s + seconds) * 1_000_000, 1100)
    return recorder_lines(t_us, np.full(len(t_us), float(current_ma)), first_seq=int(t_us[0] // 1100))


def test_recording_starts_when_power_comes_on(tmp_path):
    recorder, told = start(tmp_path, plan(warmup_s=4, record_s=10))
    recorder.feed_recorder(power(2, 41))
    assert recorder.state == WAIT_OFF and any("RÚT nguồn" in text for text in told)
    recorder.feed_recorder(power(2, 0, start_s=2))
    assert recorder.state == WAIT_ON
    recorder.feed_recorder(power(20, 41, start_s=4))
    assert recorder.done
    recorder.close("2027-01-01T08:00:00+07:00")

    rows = (tmp_path / "phien" / "samples.csv").read_text().splitlines()[1:]
    first, last = int(rows[0].split(",")[2]), int(rows[-1].split(",")[2])
    assert abs(first - 4_000_000) < 1100
    assert 14_000_000 <= last - first <= 14_200_000
    assert json.loads((tmp_path / "phien" / "session.json").read_text("utf-8"))["complete"]


def test_noise_does_not_start_the_recording(tmp_path):
    recorder, _ = start(tmp_path, plan(warmup_s=4))
    recorder.feed_recorder(power(2, 0))
    recorder.feed_recorder(power(0.01, 50, start_s=2))
    recorder.feed_recorder(power(1, 0, start_s=3))
    assert recorder.state == WAIT_ON and recorder.held_lines == []


def test_event_waits_for_the_right_mode_then_tells_what_to_do(tmp_path):
    recorder, told = start(tmp_path, plan(mode="T2", purpose=EVENT, event="tat_tram_thu", record_s=40))
    recorder.feed_receiver([packet_line(500, mode=1)])
    recorder.feed_recorder(power(1, 41))
    assert recorder.state == WAIT_READY
    recorder.feed_receiver([packet_line(510, mode=2)])
    recorder.feed_recorder(power(20, 41, start_s=1))
    assert recorder.state == RECORDING and not any("RÚT cáp" in text for text in told)
    recorder.feed_recorder(power(25, 41, start_s=21))
    assert any("RÚT cáp USB của trạm thu" in text for text in told)


def test_wrong_mode_is_reported_during_warmup(tmp_path):
    recorder, told = start(tmp_path, plan(mode="T2", warmup_s=100))
    recorder.feed_recorder(power(2, 0) + power(10, 41, start_s=2))
    recorder.feed_receiver([packet_line(10, mode=1)])
    recorder.feed_recorder(power(30, 41, start_s=12))
    assert any("Nhấn nút một lần để sang T2" in text for text in told)


def test_restarts_are_found_from_node_packets(tmp_path):
    recorder, _ = start(tmp_path, plan(warmup_s=5, record_s=100))
    recorder.feed_receiver([packet_line(900, boot=4)])  # gói của lần cấp điện trước
    recorder.feed_recorder(power(2, 0) + power(10, 41, start_s=2))
    recorder.feed_receiver([packet_line(10, boot=5)])
    assert recorder.restarts == []
    recorder.feed_recorder(power(40, 41, start_s=12))
    recorder.feed_receiver([packet_line(9, boot=6, reason=9)])
    assert len(recorder.restarts) == 1
    assert recorder.restarts[0]["reason"] == 9
    assert abs(recorder.restarts[0]["t_us"] - 43_000_000) < 10_000


def test_brownout_before_the_first_packet_is_found(tmp_path):
    recorder, _ = start(tmp_path, plan(warmup_s=5, record_s=100))
    recorder.feed_recorder(power(2, 0) + power(20, 41, start_s=2))
    recorder.feed_receiver([packet_line(8, boot=6, reason=9)])
    assert [restart["reason"] for restart in recorder.restarts] == [9]


def test_hot_air_warning_is_given_once(tmp_path):
    recorder, told = start(tmp_path, plan(warmup_s=0, purpose=EVENT, event="nong_len"))
    recorder.feed_receiver([packet_line(500)])
    recorder.feed_recorder(power(1, 41))
    recorder.feed_receiver([packet_line(510, temp_x10=400), packet_line(520, temp_x10=410)])
    assert sum("NGỪNG THỔI" in text for text in told) == 1


def test_secret_build_does_not_reveal_its_extra_packets(tmp_path):
    recorder, _ = start(tmp_path, plan(firmware="B_bi_mat", warmup_s=1, record_s=5, purpose=TEST))
    recorder.feed_recorder(power(2, 0) + power(3, 41, start_s=2))
    recorder.feed_receiver(["X,1000,-40"])
    recorder.close("2027-01-01T08:00:00+07:00")
    text = (tmp_path / "phien" / "session.json").read_text("utf-8")
    assert "strange_packets" not in text
    assert "X," not in (tmp_path / "phien" / "node.csv").read_text("utf-8")


def problems_of(tmp_path, chosen, **changes):
    folder = write_session(tmp_path / "phien", chosen)
    write_json(folder / "session.json", session_info(chosen) | changes)
    return find_problems(folder)


def test_good_session_has_no_problem(tmp_path):
    assert problems_of(tmp_path, plan(firmware="B2_day", record_s=12)) == []


def test_brownout_means_measuring_again_except_in_the_test_part(tmp_path):
    brownout = {"restarts": [{"t_us": 9_000_000, "reason": 9}]}
    assert problems_of(tmp_path / "a", plan(warmup_s=5, record_s=12), **brownout)
    assert problems_of(tmp_path / "b", plan(warmup_s=5, record_s=12, purpose=TEST), **brownout) == []


def test_test_session_is_kept_when_a_brownout_sends_the_node_back_to_t1(tmp_path):
    chosen = plan(mode="T2", warmup_s=5, record_s=12, purpose=TEST)
    both = {"node_modes": ["T1", "T2"]}
    brownout = {"restarts": [{"t_us": 9_000_000, "reason": 9}]}
    assert problems_of(tmp_path / "a", chosen, **both, **brownout) == []
    assert problems_of(tmp_path / "b", chosen, **both)


def test_brownout_while_warming_up_is_only_noted(tmp_path):
    brownout = {"restarts": [{"t_us": 3_000_000, "reason": 9}]}
    assert problems_of(tmp_path, plan(warmup_s=5, record_s=12), **brownout) == []
    assert "tụt áp 1 lần" in find_notes(tmp_path / "phien")[0]


def test_brownout_after_the_planned_power_cut_is_only_noted(tmp_path):
    def problems(folder, event, t_us):
        chosen = plan(purpose=EVENT, event=event, warmup_s=0, record_s=12)
        return problems_of(tmp_path / folder, chosen, restarts=[{"t_us": t_us, "reason": 9}])

    assert problems("a", "mat_dien", 60_000_000) == []
    assert problems("b", "mat_dien", 20_000_000)
    assert problems("c", "nong_len", 60_000_000)


def silent_session(folder, chosen, last_packet_s):
    """Phiên mà trạm thu không nhận được gói nào nữa kể từ giây last_packet_s."""
    write_session(folder, chosen)
    sent_us = np.arange(5_000_000, last_packet_s * 1_000_000, 10_000_000)
    pd.DataFrame({"t_us": sent_us}).to_csv(folder / "node.csv", index=False)
    return find_problems(folder)


def test_node_that_stops_sending_means_measuring_again(tmp_path):
    chosen = plan(warmup_s=20, record_s=100)
    assert "100 giây" in silent_session(tmp_path / "a", chosen, last_packet_s=20)[0]
    assert "nhận được gói" in silent_session(tmp_path / "b", chosen, last_packet_s=50)[0]
    assert silent_session(tmp_path / "c", chosen, last_packet_s=100) == []


def test_silence_is_only_noted_in_the_test_part(tmp_path):
    chosen = plan(warmup_s=20, record_s=100, purpose=TEST)
    assert silent_session(tmp_path / "a", chosen, last_packet_s=20) == []
    assert "vẫn được giữ" in find_notes(tmp_path / "a")[0]


def test_silence_is_expected_when_the_receiver_is_unplugged(tmp_path):
    chosen = plan(warmup_s=0, record_s=100, purpose=EVENT, event="tat_tram_thu")
    assert silent_session(tmp_path / "a", chosen, last_packet_s=10) == []


def test_silence_is_told_on_the_screen(tmp_path):
    recorder, told = start(tmp_path, plan(warmup_s=5, record_s=200))
    recorder.feed_recorder(power(2, 0) + power(20, 41, start_s=2))
    recorder.feed_receiver([packet_line(18)])
    recorder.feed_recorder(power(25, 41, start_s=22))
    assert not any("không nhận được gói" in text for text in told)
    recorder.feed_recorder(power(50, 41, start_s=47))
    assert sum("không nhận được gói" in text for text in told) == 2
    assert sum("Ctrl+C" in text for text in told) == 1


def test_wrong_build_or_mode_is_noticed(tmp_path):
    assert "nạp nhầm" in problems_of(tmp_path / "a", plan(record_s=12), strange_packets=3)[0]
    assert "phiên bản" in problems_of(tmp_path / "b", plan(record_s=12), node_versions=["1.0.1"])[0]
    assert "T2" in problems_of(tmp_path / "c", plan(record_s=12), node_modes=["T2"])[0]


def test_interrupted_session_is_kept_but_not_used(tmp_path):
    recorder, _ = start(tmp_path, plan(warmup_s=2, record_s=60))
    recorder.feed_recorder(power(2, 0) + power(10, 41, start_s=2))
    recorder.close("2027-01-01T08:00:00+07:00")
    assert (tmp_path / "phien" / "samples.csv").stat().st_size > 1000
    assert "phiên bị dừng giữa chừng" in find_problems(tmp_path / "phien")


def test_fake_node_really_restarts_from_recorded_lines(tmp_path):
    """Cả chuỗi: bo 2 gửi dòng chữ, chương trình ghi lại, rồi đọc ra đúng dòng điện ban đầu."""
    from firmware_anomaly_detection.measured import load_measured

    chosen = plan(warmup_s=5, record_s=20)
    t_us, ma = current(chosen, 26, seed=1)
    recorder, _ = start(tmp_path, chosen)
    recorder.feed_recorder(power(2, 0) + recorder_lines(t_us + 2_000_000, ma, first_seq=5000))
    recorder.feed_recorder(["# temp t_us=3000000 c=27.50"])
    recorder.close("2027-01-01T08:00:00+07:00")
    session = load_measured(tmp_path / "phien")
    assert session.start_us == 7_000_000
    windows = session.windows()
    assert windows["status"].tolist() == ["ok", "ok"]
    expected = ma[(t_us >= 5_000_000) & (t_us < 15_000_000)].mean()
    assert abs(windows["mean_ma"].iloc[0] - expected) < 0.01
