"""Test việc vẽ ảnh đồ thị của các phiên đo."""

from pathlib import Path

from fake_node import plan, write_session

from firmware_anomaly_detection.measure import plot_sessions

ROOT = Path(__file__).parents[1]


def test_every_session_gets_one_image(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(ROOT)
    data = tmp_path / "raw"
    chosen = plan(warmup_s=20, record_s=40)
    write_session(data / "b1_01_A", chosen)
    write_session(data / "khong_dung" / "b1_02_A_20270102_174827", chosen)
    images = tmp_path / "plots"
    plot_sessions(data, images)
    saved, rejected = images / "b1_01_A.png", images / "rejected" / "b1_02_A_20270102_174827.png"
    assert saved.stat().st_size > 10_000 and rejected.stat().st_size > 10_000

    before = saved.stat().st_mtime_ns
    plot_sessions(data, images)
    assert saved.stat().st_mtime_ns == before


def test_plotting_error_does_not_stop_the_measuring_program(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)  # ở đây không có tools/plot_sessions.py
    plot_sessions(tmp_path, tmp_path)
    assert "Dữ liệu đo vẫn được lưu" in capsys.readouterr().out
