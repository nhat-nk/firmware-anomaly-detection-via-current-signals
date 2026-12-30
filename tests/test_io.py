"""Kiểm tra việc đọc phiên: tệp sai phải bị từ chối kèm lý do. Dữ liệu là mô phỏng."""

import hashlib

import pytest

from firmware_anomaly_detection.io import SessionError, load_session, raw_to_ma
from firmware_anomaly_detection.simulate import make_session, write_session

HEADER = "boot_id,seq,t_us,shunt_raw,marker,flag\n"


@pytest.fixture
def folder(tmp_path):
    """Một thư mục phiên tốt, 100 mẫu."""
    return write_session(tmp_path, *make_session(rows=100))


def test_good_session_keeps_every_row(folder):
    session = load_session(folder)
    assert len(session.samples) == 100
    assert session.info["session_id"] == "mo-phong"


def test_raw_value_becomes_ma():
    # 2400 đơn vị x 2,5 µV = 6 mV. 6 mV / 0,1 Ω = 60 mA.
    assert raw_to_ma(2400, 2.5, 0.1) == pytest.approx(60)


def test_reading_does_not_change_files(folder):
    def hashes():
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in folder.iterdir()}

    before = hashes()
    load_session(folder)
    assert hashes() == before


@pytest.mark.parametrize("name", ["samples.csv", "session.json"])
def test_missing_file_is_rejected(folder, name):
    (folder / name).unlink()
    with pytest.raises(SessionError, match=name):
        load_session(folder)


@pytest.mark.parametrize(
    "content, reason",
    [
        ("", "rỗng"),
        (HEADER, "không có mẫu nào"),
        ("boot_id,seq,t_us\na1,0,0\n", "thiếu cột: shunt_raw, marker, flag"),
        (HEADER + "a1,0,0,2400,0,0\na1,1,1100,abc,0,0\n", "dòng 3: shunt_raw"),
        (HEADER + "a1,0,0,2400,0,0\na1,1,1100.5,2400,0,0\n", "dòng 3: t_us"),
        (HEADER + "a1,0,0,2400,0,0\na1,1,11", "dòng 3: shunt_raw"),
        (HEADER + "a1,0,0,2400,0,0\n,1,1100,2400,0,0\n", "dòng 3: boot_id"),
        (HEADER + "a1,0,0,2400,0,0,9\na1,1,1100,2400,0,0,9\n", "nhiều cột hơn"),
        (HEADER + "a1,0,0,2400,0,0\na1,1,1100,2400,0,0,9\n", "không đọc được"),
    ],
    ids=[
        "empty-file",
        "header-only",
        "missing-column",
        "text-value",
        "fraction",
        "cut-last-line",
        "blank-boot-id",
        "all-lines-too-long",
        "one-line-too-long",
    ],
)
def test_bad_samples_are_rejected(folder, content, reason):
    (folder / "samples.csv").write_text(content, encoding="utf-8")
    with pytest.raises(SessionError, match=reason):
        load_session(folder)


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"time_unit": "ms"}, "Đơn vị thời gian"),
        ({"shunt_lsb_uv": 10}, "Đơn vị của shunt_raw"),
        ({"sensor": "ABC123"}, "cảm biến"),
        ({"r_shunt_ohm": 0}, "r_shunt_ohm"),
        ({"r_shunt_ohm": "0,1"}, "r_shunt_ohm"),
    ],
)
def test_bad_info_is_rejected(tmp_path, change, reason):
    info, samples = make_session(rows=100)
    write_session(tmp_path, info | change, samples)
    with pytest.raises(SessionError, match=reason):
        load_session(tmp_path)


def test_missing_info_is_rejected(tmp_path):
    info, samples = make_session(rows=100)
    del info["r_shunt_ohm"]
    write_session(tmp_path, info, samples)
    with pytest.raises(SessionError, match="thiếu: r_shunt_ohm"):
        load_session(tmp_path)


def test_broken_json_is_rejected(folder):
    (folder / "session.json").write_text('{"session_id": ', encoding="utf-8")
    with pytest.raises(SessionError, match="JSON"):
        load_session(folder)
