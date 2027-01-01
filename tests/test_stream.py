"""Test đọc từng dòng chữ của bộ ghi và trạm thu."""

import pytest
from fake_node import packet_line

from firmware_anomaly_detection.stream import (
    Sample,
    Temperature,
    parse_receiver_line,
    parse_recorder_line,
)


def test_sample_line():
    assert parse_recorder_line("00ab12cd,7,1000000,-2400,0,8") == Sample("00ab12cd", 7, 1000000, -2400, 8)


def test_temperature_line():
    assert parse_recorder_line("# temp t_us=123 c=27.31") == Temperature(123, 27.31)
    assert parse_recorder_line("# temp t_us=123 c=-1.50") == Temperature(123, -1.5)


@pytest.mark.parametrize(
    "line",
    ["", "boot_id,seq,t_us,shunt_raw,marker,flag", "# logger boot_id=1", "# temp_error t_us=5",
     "12cd,7,1000000,-2400,0,0", "00ab12cd,7,10000", "00ab12cd,7,1x0,1,0,0"],
)
def test_other_lines_are_skipped(line):
    assert parse_recorder_line(line) is None


def test_node_packet():
    packet = parse_receiver_line(packet_line(31, mode=2, boot=12, reason=9))
    assert (packet.mode, packet.boot_count, packet.reset_reason) == ("T2", 12, 9)
    assert (packet.uptime_ms, packet.temp_c, packet.humidity, packet.rssi) == (31000, 28.4, 61.0, -40)


def test_missing_dht_reading_is_not_a_temperature():
    assert parse_receiver_line(packet_line(5, temp_x10=-32768)).temp_c is None


def test_strange_packet_is_not_a_reading():
    assert parse_receiver_line("X,1000,-40") is None
    assert parse_receiver_line("N,1000,1.0.0,1") is None
