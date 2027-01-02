"""Ghi một phiên đo: chờ cấp nguồn, đợi bo ấm, ghi đủ thời gian rồi kiểm tra.

SessionRecorder chỉ nhận từng dòng chữ nên kiểm thử được mà không cần bo mạch.
Thời gian lấy theo đồng hồ của bộ ghi, không theo đồng hồ máy tính.
"""

import csv
import json
from dataclasses import asdict
from itertools import pairwise

import pandas as pd

from firmware_anomaly_detection.io import (
    SHUNT_LSB_UV,
    SessionError,
    load_session,
    raw_to_ma,
)
from firmware_anomaly_detection.quality import check_session
from firmware_anomaly_detection.schedule import (
    EVENT,
    EVENTS,
    POWER_CUT,
    RECEIVER_OFF,
    SECRET,
    TEST,
)
from firmware_anomaly_detection.stream import (
    BROWNOUT,
    NodePacket,
    Sample,
    Temperature,
    parse_receiver_line,
    parse_recorder_line,
)

SENSOR = "INA226"
# Module này báo cao hơn đồng hồ khoảng 12% khi coi điện trở là 0,1 Ω.
# 0,1121 Ω tương ứng hệ số 0,0223 mA mỗi đơn vị, đo ngày 01/01/2027, xem BOARDS.md.
R_SHUNT_OHM = 0.1121
ON_MA = 10.0
OFF_MA = 5.0
ON_SAMPLES = 20
OFF_SAMPLES = 500
EXTRA_US = 100_000  # ghi dư một chút để đoạn 10 giây cuối cùng không bị thiếu mẫu
TELL_EVERY_US = 30_000_000
RESTART_GAP_US = 3_000_000
HOT_C = 40.0
# Nút gửi một gói sau mỗi 8 đến 12 giây.
SILENCE_TELL_US = 30_000_000
SILENCE_LIMIT_S = 60
SILENT_EVENTS = [POWER_CUT, RECEIVER_OFF]  # các tình huống cố ý làm mất gói
NODE_COLUMNS = ["t_us", *NodePacket.__dataclass_fields__]

WAIT_OFF, WAIT_ON, WAIT_READY, RECORDING, DONE = range(5)


class SessionRecorder:
    def __init__(self, plan, folder, say=print, has_receiver=True):
        self.plan, self.folder, self.say, self.has_receiver = plan, folder, say, has_receiver
        self.state = WAIT_READY if plan.purpose == EVENT else WAIT_OFF
        self.start_us = self.now_us = None
        self.end_us = (plan.warmup_s + plan.record_s) * 1_000_000 + EXTRA_US
        self.actions = list(EVENTS[plan.event][1]) if plan.event else []
        self.next_tell_us = 0
        self.streak = 0
        self.held_lines = []  # các mẫu đầu tiên sau khi có điện, trước khi chắc chắn là đã có điện
        self.packet = None
        self.silent_since_us = None  # None khi không cần theo dõi gói tin
        self.boot_count = None
        self.restarts = []
        self.modes = set()  # các chế độ thấy được trong phần ghi, sau khi bo đã ấm
        self.versions = set()
        self.packets = self.strange_packets = 0
        self.totals = ""
        self.hot_told = False

        folder.mkdir(parents=True)
        self.samples = open(folder / "samples.csv", "w", encoding="ascii", newline="")
        self.samples.write("boot_id,seq,t_us,shunt_raw,marker,flag\n")
        self.temperature = open(folder / "temperature.csv", "w", encoding="ascii", newline="")
        self.temperature.write("t_us,temp_c\n")
        self.node_file = open(folder / "node.csv", "w", encoding="utf-8", newline="")
        self.node = csv.writer(self.node_file, lineterminator="\n")
        self.node.writerow(NODE_COLUMNS)
        if self.state == WAIT_OFF:
            say("Đang kiểm tra nguồn 5 V của nút đã rút chưa...")

    @property
    def done(self):
        return self.state == DONE

    # Dòng chữ từ bo 2

    def feed_recorder(self, lines):
        for line in lines:
            item = parse_recorder_line(line)
            if isinstance(item, Sample):
                self._take_sample(line, item)
            elif isinstance(item, Temperature) and self.state == RECORDING:
                self.temperature.write(f"{item.t_us},{item.celsius}\n")
            elif line.startswith("# i2c_errors="):
                self.totals = line.removeprefix("# ")

    def _take_sample(self, line, sample):
        if self.state == DONE:
            return
        self.now_us = sample.t_us
        if self.state == RECORDING:
            self._write(line)
            return
        current_ma = raw_to_ma(sample.shunt_raw, SHUNT_LSB_UV[SENSOR], R_SHUNT_OHM)
        if self.state == WAIT_OFF:
            self._count(current_ma < OFF_MA and sample.flag == 0)
            if self.streak >= OFF_SAMPLES:
                self.state, self.streak = WAIT_ON, 0
                self.say("Nút đang không có điện. CẮM nguồn 5 V cho nút.")
            elif self.now_us >= self.next_tell_us and current_ma >= ON_MA:
                self.next_tell_us = self.now_us + 10_000_000
                self.say("Nút vẫn còn điện. Hãy RÚT nguồn 5 V của nút trước.")
        elif self.state == WAIT_ON:
            on = current_ma > ON_MA
            self._count(on)
            self.held_lines = [*self.held_lines, (line, sample.t_us)] if on else []
            if self.streak >= ON_SAMPLES:
                self._start()
        elif self.state == WAIT_READY:
            self._count(current_ma > ON_MA)
            right_mode = self.packet is not None and self.packet.mode == self.plan.mode
            if self.streak >= ON_SAMPLES and (right_mode or not self.has_receiver):
                self.held_lines = [(line, sample.t_us)]
                self._start()
            elif self.now_us >= self.next_tell_us:
                self.next_tell_us = self.now_us + 15_000_000
                self.say(f"Đang đợi nút chạy ở chế độ {self.plan.mode}. Nếu chưa đúng thì nhấn nút.")

    def _count(self, condition):
        self.streak = self.streak + 1 if condition else 0

    def _start(self):
        self.state = RECORDING
        self.start_us = self.held_lines[0][1]
        self.next_tell_us = self.start_us
        if self.has_receiver and self.plan.event not in SILENT_EVENTS:
            self.silent_since_us = self.next_silence_us = self.start_us
        self.say("Đã có điện, bắt đầu tính giờ." if self.plan.warmup_s else "Bắt đầu ghi.")
        for line, _ in self.held_lines:
            self._write(line)
        self.held_lines = []

    def _write(self, line):
        self.samples.write(line + "\n")
        elapsed_us = self.now_us - self.start_us
        recorded_s = elapsed_us / 1e6 - self.plan.warmup_s
        while self.actions and recorded_s >= self.actions[0][0]:
            self.say(f">>> {self.actions.pop(0)[1]}")
        if self.now_us >= self.next_tell_us:
            self.next_tell_us += TELL_EVERY_US
            self._tell_progress(elapsed_us)
        if self.silent_since_us is not None:
            self._check_silence()
        if elapsed_us >= self.end_us:
            self.state = DONE
            self.say("Đã ghi đủ thời gian.")

    def _check_silence(self):
        silent_us = self.now_us - self.silent_since_us
        if silent_us < SILENCE_TELL_US or self.now_us < self.next_silence_us:
            return
        self.next_silence_us = self.now_us + SILENCE_TELL_US
        self.say(f">>> Đã {silent_us // 1_000_000} giây không nhận được gói nào của nút.")
        if silent_us > SILENCE_LIMIT_S * 1_000_000:
            self.say(">>> Nút có thể đang khởi động lại liên tục. Nhấn Ctrl+C rồi đo lại phiên này.")

    def _tell_progress(self, elapsed_us):
        warming_s = self.plan.warmup_s - elapsed_us / 1e6
        left_s = warming_s if warming_s > 0 else (self.end_us - elapsed_us) / 1e6
        what = "Đợi bo ấm" if warming_s > 0 else "Đang ghi"
        text = f"{what}, còn {int(left_s) // 60}:{int(left_s) % 60:02d}"
        if self.packet is not None:
            text += f" · nút ở {self.packet.mode}"
            if self.packet.temp_c is not None:
                text += f", DHT11 {self.packet.temp_c:.1f} °C"
        self.say(text)
        if warming_s > 0 and self.packet is not None and self.packet.mode != self.plan.mode:
            self.say(f">>> Nhấn nút một lần để sang {self.plan.mode}")

    # Dòng chữ từ trạm thu

    def feed_receiver(self, lines):
        for line in lines:
            if line.startswith("X,") and self.state == RECORDING:
                self.strange_packets += 1
            packet = parse_receiver_line(line)
            if packet is not None:
                self._take_packet(packet)

    def _take_packet(self, packet):
        self.packet = packet
        if self.state != RECORDING:
            self.boot_count = packet.boot_count
            return
        if self.silent_since_us is not None:
            self.silent_since_us = self.now_us
        boot_us = self.now_us - packet.uptime_ms * 1000
        late_boot = (
            self.packets == 0 and self.plan.warmup_s and boot_us - self.start_us > RESTART_GAP_US
        )
        new_boot = self.packets > 0 or self.plan.warmup_s == 0
        new_boot = new_boot and self.boot_count not in (None, packet.boot_count)
        if late_boot or new_boot:
            self.restarts.append({"t_us": int(boot_us), "reason": packet.reset_reason})
            if packet.reset_reason == BROWNOUT:
                self.say("Nút vừa khởi động lại vì tụt áp.")
        self.boot_count = packet.boot_count
        self.packets += 1
        self.versions.add(packet.version)
        if self.now_us - self.start_us > self.plan.warmup_s * 1_000_000:
            self.modes.add(packet.mode)
        self.node.writerow([self.now_us, *asdict(packet).values()])
        if packet.temp_c is not None and packet.temp_c >= HOT_C and not self.hot_told:
            self.hot_told = True
            self.say(">>> DHT11 đã báo 40 °C, NGỪNG THỔI NGAY.")

    # Kết thúc

    def close(self, started_at):
        """Đóng tệp và viết session.json. Phiên bị dừng giữa chừng cũng được giữ lại."""
        for file in [self.samples, self.temperature, self.node_file]:
            file.close()
        info = {
            "sensor": SENSOR,
            "time_unit": "us",
            "shunt_lsb_uv": SHUNT_LSB_UV[SENSOR],
            "r_shunt_ohm": R_SHUNT_OHM,
            "nominal_period_us": 1100,
        } | asdict(self.plan)
        info |= {
            "started_at": started_at,
            "complete": self.done,
            "restarts": self.restarts,
            "node_modes": sorted(self.modes),
            "node_versions": sorted(self.versions),
            "node_packets": self.packets,
            "recorder_totals": self.totals,
        }
        # Số gói lạ cho biết tham số của bản B bí mật, nên phiên đó không lưu con số này.
        if self.plan.firmware != SECRET:
            info["strange_packets"] = self.strange_packets
        write_json(self.folder / "session.json", info)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def split_brownouts(session):
    """Chia các lần tụt áp thành (chấp nhận được, trong lúc ghi).

    Chấp nhận được khi bo vừa có điện: trong 5 phút đợi bo ấm, hoặc sau khi cố ý rút điện
    ở tình huống mất điện. Các lần này chỉ ghi chú lại, không phải đo bù.
    """
    info = session.info
    first_us = int(session.samples["t_us"].iloc[0])
    record_us = first_us + info["warmup_s"] * 1_000_000
    cut_us = None
    if info["event"] == POWER_CUT:
        cut_us = first_us + EVENTS[POWER_CUT][1][0][0] * 1_000_000
    accepted, during = [], []
    for restart in info["restarts"]:
        if restart["reason"] != BROWNOUT:
            continue
        just_powered = restart["t_us"] < record_us or (cut_us and restart["t_us"] >= cut_us)
        (accepted if just_powered else during).append(restart)
    return accepted, during


def longest_silence_s(session, folder):
    """Khoảng dài nhất không có gói nào của nút trong phần ghi, tính bằng giây."""
    times = session.samples["t_us"]
    start_us = int(times.iloc[0]) + session.info["warmup_s"] * 1_000_000
    end_us = int(times.iloc[-1])
    packets = pd.read_csv(folder / "node.csv")["t_us"]
    inside = packets[packets.between(start_us, end_us)].tolist()
    moments = [start_us, *inside, end_us]
    return max(after - before for before, after in pairwise(moments)) / 1e6


def find_silence(session, folder):
    """Câu mô tả khi nút im lặng quá lâu, None nếu bình thường hoặc cố ý làm mất gói."""
    if session.info["event"] in SILENT_EVENTS:
        return None
    silence_s = longest_silence_s(session, folder)
    if silence_s <= SILENCE_LIMIT_S:
        return None
    return f"có {silence_s:.0f} giây liền không nhận được gói nào của nút trong lúc ghi"


def find_notes(folder):
    """Những điều cần ghi chú nhưng không phải đo lại."""
    session = load_session(folder)
    notes = []
    accepted = len(split_brownouts(session)[0])
    if accepted:
        when = "sau khi cắm lại nguồn" if session.info["event"] else "trong lúc đợi bo ấm"
        notes.append(f"nút tụt áp {accepted} lần {when}, vẫn dùng được phiên này")
    silence = find_silence(session, folder)
    if silence:  # chỉ còn ở phiên kiểm tra, phiên khác đã bị yêu cầu đo lại
        notes.append(f"{silence}, phiên kiểm tra vẫn được giữ")
    return notes


def find_problems(folder, has_receiver=True):
    """Những lý do phải đo lại phiên này, rỗng nếu phiên dùng được."""
    try:
        session = load_session(folder)
    except SessionError as error:
        return [str(error)]
    info = session.info
    problems = [] if info["complete"] else ["phiên bị dừng giữa chừng"]
    problems += check_session(session).reasons
    if not has_receiver:
        return problems

    brownouts = len(split_brownouts(session)[1])
    if brownouts and info["purpose"] != TEST:  # phiên kiểm tra bị tụt áp thì vẫn giữ
        problems.append(f"nút tụt áp {brownouts} lần trong lúc ghi")
    if info["node_packets"] == 0:
        problems.append("trạm thu không nhận được gói nào của nút")
        return problems
    silence = find_silence(session, folder)
    if silence and info["purpose"] != TEST:
        problems.append(silence)
    # Khởi động lại thì nút về T1, nên phiên kiểm tra bị tụt áp có thể thấy cả hai chế độ.
    kept_brownout = brownouts and info["purpose"] == TEST and info["mode"] in info["node_modes"]
    mode_changes = info["event"] == "doi_che_do" or kept_brownout
    if not mode_changes and info["node_modes"] not in ([info["mode"]], []):
        problems.append(f"nút chạy ở {', '.join(info['node_modes'])}, cần {info['mode']}")
    expected = "1.0.1" if info["firmware"] == "A_phay" else "1.0.0"
    if info["node_versions"] != [expected]:
        problems.append(f"nút tự nhận phiên bản {info['node_versions']}, bản cần nạp là {expected}")
    if info["firmware"] != SECRET:
        sends_extra = info["firmware"].startswith("B2")
        if sends_extra != (info["strange_packets"] > 0):
            problems.append("số gói lạ không khớp với bản firmware cần nạp, có thể đã nạp nhầm bản")
    return problems
