"""Đọc từng dòng chữ mà bo 2 (bộ ghi) và trạm thu gửi về máy tính.

Chương trình đo, chương trình theo dõi và phần phát lại đều dùng chung tệp này.
"""

import re
import threading
from dataclasses import dataclass
from queue import Empty, SimpleQueue

RECORDER_BAUD = 921600
RECEIVER_BAUD = 115200
TEMPERATURE = re.compile(r"# temp t_us=(\d+) c=(-?\d+\.\d+)")
NO_VALUE = -32768
BROWNOUT = 9  # mã của ESP32 cho lần khởi động do tụt áp


@dataclass(frozen=True)
class Sample:
    boot_id: str
    seq: int
    t_us: int
    shunt_raw: int
    flag: int


@dataclass(frozen=True)
class Temperature:
    t_us: int
    celsius: float


@dataclass(frozen=True)
class NodePacket:
    """Một gói số liệu của nút IoT, do trạm thu chuyển về."""

    received_ms: int
    version: str
    mode: str
    boot_count: int
    reset_reason: int
    brownouts: int
    seq: int
    uptime_ms: int
    temp_c: float | None
    humidity: float | None
    dht_errors: int
    send_errors: int
    rssi: int


def parse_recorder_line(line):
    """Trả về Sample, Temperature, hoặc None nếu dòng là thông báo hay bị cắt dở."""
    found = TEMPERATURE.fullmatch(line)
    if found:
        return Temperature(int(found[1]), float(found[2]))
    parts = line.split(",")
    if len(parts) != 6 or len(parts[0]) != 8:
        return None
    try:
        return Sample(parts[0], int(parts[1]), int(parts[2]), int(parts[3]), int(parts[5]))
    except ValueError:
        return None


def parse_receiver_line(line):
    """Trả về NodePacket, hoặc None nếu dòng không phải gói số liệu."""
    parts = line.split(",")
    if len(parts) != 14 or parts[0] != "N":
        return None
    try:
        numbers = [int(part) for part in parts[3:]]
        received_ms = int(parts[1])
    except ValueError:
        return None
    mode, boots, reason, brownouts, seq, uptime_ms, temp, humidity, dht, send, rssi = numbers
    return NodePacket(
        received_ms, parts[2], f"T{mode}", boots, reason, brownouts, seq, uptime_ms,
        None if temp == NO_VALUE else temp / 10,
        None if humidity == NO_VALUE else humidity / 10,
        dht, send, rssi,
    )


class SerialLines:
    """Đọc một cổng COM ở luồng riêng, để việc khác có chậm cũng không mất dữ liệu."""

    def __init__(self, port, baud):
        import serial

        # Không kéo DTR, RTS: hai đường này làm bo khởi động lại khi mở cổng.
        self._serial = serial.Serial(baudrate=baud, timeout=0.2)
        self._serial.dtr = False
        self._serial.rts = False
        self._serial.port = port
        self._serial.open()
        self._queue = SimpleQueue()
        self.error = None
        self._running = True
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        rest = b""
        try:
            while self._running:
                rest += self._serial.read(max(1, self._serial.in_waiting))
                *lines, rest = rest.split(b"\n")
                for line in lines:
                    self._queue.put(line.decode("ascii", "replace").strip())
        except Exception as error:  # rút cáp thì hệ điều hành báo nhiều loại lỗi khác nhau
            if self._running:
                self.error = str(error)

    def read(self, timeout=0.2):
        """Các dòng đang chờ. Chưa có dòng nào thì đợi tối đa timeout giây rồi trả về []."""
        lines = []
        try:
            lines.append(self._queue.get(timeout=timeout))
            while True:
                lines.append(self._queue.get_nowait())
        except Empty:
            return lines

    def write(self, text):
        self._serial.write(text.encode("ascii"))

    def close(self):
        self._running = False
        self._serial.close()
