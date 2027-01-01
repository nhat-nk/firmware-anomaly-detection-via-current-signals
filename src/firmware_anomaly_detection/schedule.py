"""Lịch đo 3 buổi của kế hoạch v2.0. Thứ tự ngẫu nhiên được bốc sẵn và lưu trong configs/lich_do.csv.

Chạy một lần để tạo tệp: python -m firmware_anomaly_detection.schedule configs/lich_do.csv
"""

import csv
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import numpy as np

SEED = 20270101
WARMUP_S = 300
SHORT_S = 300
LONG_S = 1800

TRAIN = "huấn luyện"
THRESHOLD = "chọn ngưỡng"
TEST = "kiểm tra"
EVENT = "tình huống"
TRIAL = "chạy thử"

# Tên bản firmware dùng trong tệp dữ liệu và tên [env:...] trong platformio.ini.
BUILDS = {
    "A": "a",
    "A_phay": "a_phay",
    "B1_nhe": "b1_nhe",
    "B1_nang": "b1_nang",
    "B2_thua": "b2_thua",
    "B2_day": "b2_day",
    "B_bi_mat": "b_bi_mat",
}
SIX_BUILDS = list(BUILDS)[:6]
ORIGINAL = ["A", "A_phay"]
SECRET = "B_bi_mat"


@dataclass(frozen=True)
class Plan:
    session_id: str
    part: int  # buổi 1, 2, 3. Lần chạy thử là 0
    board: int
    firmware: str
    mode: str
    purpose: str
    warmup_s: int
    record_s: int
    event: str = ""


POWER_CUT = "mat_dien"

# Việc phải làm trong từng tình huống: (giây thứ mấy, làm gì).
EVENTS = {
    POWER_CUT: (365, [(45, "RÚT nguồn 5 V của nút"), (55, "CẮM LẠI nguồn 5 V của nút")]),
    "nong_len": (
        900,
        [
            (60, "Bật máy sấy mức nhẹ nhất, cách mạch khoảng 50 cm"),
            (180, "TẮT máy sấy, để mạch tự nguội"),
        ],
    ),
    "doi_che_do": (300, [(100, "Nhấn nút một lần để sang T2, LED nháy 2 lần")]),
    "tat_tram_thu": (300, [(30, "RÚT cáp USB của trạm thu")]),
}


def make_schedule():
    """Danh sách Plan theo đúng thứ tự đo."""
    random = np.random.default_rng(SEED)
    plans = []

    def add(part, board, firmware, mode, purpose, record_s, warmup_s=WARMUP_S, event=""):
        number = sum(plan.part == part for plan in plans) + 1
        name = event or f"{firmware}_bo{board}_{mode}"
        plans.append(
            Plan(f"b{part}_{number:02d}_{name}", part, board, firmware, mode, purpose,
                 warmup_s, record_s, event)
        )

    for mode in ["T1", "T2", "T2", "T1"] * 2:
        add(1, 1, "A", mode, TRAIN, SHORT_S)
    for mode in ["T1", "T2", "T2", "T1"]:
        add(2, 1, "A", mode, THRESHOLD, LONG_S)
    # Các tình huống đo nối tiếp phiên dài cuối cùng nên bo đã ấm sẵn.
    for event, mode in zip(EVENTS, ["T1", "T1", "T1", "T2"]):
        add(2, 1, "A", mode, EVENT, EVENTS[event][0], 0, event)
    for board, modes in [(1, ["T1", "T2"]), (3, ["T2", "T1"])]:
        for mode in modes:
            for place in random.permutation(len(SIX_BUILDS)):
                add(3, board, SIX_BUILDS[place], mode, TEST, SHORT_S)
        add(3, board, SECRET, modes[-1], TEST, SHORT_S)
    return plans


def trial_plan():
    return Plan("chay_thu_A_bo1", 0, 1, "A", "T1", TRIAL, WARMUP_S, LONG_S)


def write_schedule(path, plans):
    with open(path, "w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, [field.name for field in fields(Plan)], lineterminator="\n")
        writer.writeheader()
        writer.writerows(asdict(plan) for plan in plans)


def read_schedule(path):
    numbers = {"part", "board", "warmup_s", "record_s"}
    with open(path, encoding="utf-8", newline="") as file:
        return [
            Plan(**{key: int(value) if key in numbers else value for key, value in row.items()})
            for row in csv.DictReader(file)
        ]


def main():
    if len(sys.argv) != 2:
        sys.exit("Cách dùng: python -m firmware_anomaly_detection.schedule <tệp lịch đo>")
    sys.stdout.reconfigure(encoding="utf-8")
    path = Path(sys.argv[1])
    if path.exists():
        sys.exit(f"{path} đã có. Không tạo lại, để thứ tự đo không bị đổi giữa chừng.")
    write_schedule(path, make_schedule())
    print(f"Đã tạo {path}")


if __name__ == "__main__":
    main()
