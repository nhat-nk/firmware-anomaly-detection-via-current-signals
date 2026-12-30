"""Kiểm tra chất lượng một phiên đo. Chỉ đánh dấu, không sửa hay xóa dòng nào.

Chạy: python -m firmware_anomaly_detection.quality <thư mục phiên>
"""

import sys
from dataclasses import dataclass

import numpy as np

from firmware_anomaly_detection.gaps import find_gaps
from firmware_anomaly_detection.io import SessionError, file_line, load_session

# Mất từ 1% mẫu trở lên thì không dùng phiên (điều kiện PoC-2 trong kế hoạch).
MAX_LOST_FRACTION = 0.01
# Chu kỳ lấy mẫu của cảm biến có thể lệch khoảng 10%.
# Lệch quá 20% thường là sai chế độ đo hoặc sai đơn vị.
MAX_PERIOD_ERROR = 0.20
# Thanh ghi 16 bit có dấu của INA226 dừng ở hai giá trị này.
SATURATED_HIGH = 32767
SATURATED_LOW = -32768

LABELS = {
    "lost": "mất mẫu",
    "late": "lấy mẫu trễ",
    "time_back": "sai thứ tự thời gian",
    "time_repeat": "trùng thời điểm đo",
    "seq_back": "sai thứ tự mẫu",
    "seq_repeat": "trùng số thứ tự",
    "reboot": "bộ ghi khởi động lại",
    "saturated": "vượt thang đo",
    "flagged": "bộ ghi báo lỗi",
}
# Các lỗi khiến cả phiên không dùng được. "lost" xét riêng theo tỷ lệ.
BLOCKING = ["time_back", "time_repeat", "seq_back", "seq_repeat", "reboot", "saturated"]


@dataclass
class Issue:
    kind: str
    first_row: int  # chỉ số dòng trong bảng, từ 0
    last_row: int
    missing: int = 0


@dataclass
class QualityReport:
    session_id: str
    rows: int
    period_us: float | None  # chu kỳ lấy mẫu thực tế, None nếu không tính được
    lost: int
    lost_fraction: float
    issues: list
    reasons: list  # vì sao không dùng được, rỗng nếu dùng được

    @property
    def usable(self):
        return not self.reasons


def check_session(session):
    """Tìm mọi vấn đề trong phiên đã đọc và kết luận có dùng được không."""
    samples = session.samples
    period_us = measure_period(samples["t_us"])

    issues = find_reboots(samples["boot_id"])
    issues += find_order_errors(samples)
    issues += find_runs("saturated", is_saturated(samples["shunt_raw"]))
    issues += find_runs("flagged", samples["flag"] != 0)
    if period_us is not None:
        gaps = find_gaps(
            samples["seq"].tolist(), samples["t_us"].tolist(), period_us, period_us / 2
        )
        issues += [Issue(gap.kind, gap.row, gap.row, gap.missing) for gap in gaps]
    issues.sort(key=lambda issue: issue.first_row)

    rows = len(samples)
    lost = sum(issue.missing for issue in issues)
    lost_fraction = lost / (rows + lost)
    reasons = find_reasons(issues, period_us, session.info["nominal_period_us"], lost_fraction)
    return QualityReport(
        session.info["session_id"], rows, period_us, lost, lost_fraction, issues, reasons
    )


def measure_period(t_us):
    """Chu kỳ lấy mẫu thực tế: trung vị của các khoảng thời gian lớn hơn 0."""
    steps = np.diff(t_us)
    steps = steps[steps > 0]
    return float(np.median(steps)) if len(steps) else None


def find_reboots(boot_id):
    values = boot_id.to_numpy()
    rows = np.flatnonzero(values[1:] != values[:-1]) + 1
    return [Issue("reboot", int(row), int(row)) for row in rows]


def find_order_errors(samples):
    """Tìm chỗ trùng hoặc sai thứ tự của thời gian và mẫu trong cùng một lần khởi động."""
    boot_id = samples["boot_id"].to_numpy()
    same_boot = boot_id[1:] == boot_id[:-1]
    issues = []
    for column, name in [("t_us", "time"), ("seq", "seq")]:
        step = np.diff(samples[column])
        for kind, wrong in [(f"{name}_repeat", step == 0), (f"{name}_back", step < 0)]:
            rows = np.flatnonzero(wrong & same_boot) + 1
            issues += [Issue(kind, int(row), int(row)) for row in rows]
    return issues


def is_saturated(shunt_raw):
    return (shunt_raw >= SATURATED_HIGH) | (shunt_raw <= SATURATED_LOW)


def find_runs(kind, mask):
    """Gộp các dòng True liền nhau thành một đoạn."""
    padded = np.concatenate([[False], np.asarray(mask), [False]]).astype(int)
    edges = np.diff(padded)
    starts = np.flatnonzero(edges == 1)
    ends = np.flatnonzero(edges == -1) - 1
    return [Issue(kind, int(start), int(end)) for start, end in zip(starts, ends)]


def find_reasons(issues, period_us, nominal_us, lost_fraction):
    reasons = []
    if period_us is None:
        reasons.append("không tính được chu kỳ lấy mẫu")
    elif abs(period_us - nominal_us) > MAX_PERIOD_ERROR * nominal_us:
        reasons.append(
            f"chu kỳ lấy mẫu là {period_us:g} µs, dự kiến {nominal_us:g} µs: "
            "có thể sai đơn vị thời gian hoặc sai chế độ đo"
        )
    if lost_fraction >= MAX_LOST_FRACTION:
        reasons.append(f"mất {lost_fraction:.2%} số mẫu, giới hạn là dưới {MAX_LOST_FRACTION:.0%}")
    found = {issue.kind for issue in issues}
    reasons += [LABELS[kind] for kind in BLOCKING if kind in found]
    return reasons


def format_report(report):
    lines = [
        f"Phiên: {report.session_id}",
        f"Kết luận: {'DÙNG ĐƯỢC' if report.usable else 'KHÔNG DÙNG ĐƯỢC'}",
    ]
    lines += [f"  - {reason}" for reason in report.reasons]
    lines.append(f"Số dòng: {report.rows}")
    if report.period_us is not None:
        lines.append(f"Chu kỳ lấy mẫu: {report.period_us:g} µs ({1e6 / report.period_us:.0f} mẫu/s)")
    lines.append(f"Mẫu bị mất: {report.lost} ({report.lost_fraction:.2%})")
    lines.append(f"Số đoạn có lỗi: {len(report.issues)}")
    for kind, label in LABELS.items():
        found = [issue for issue in report.issues if issue.kind == kind]
        if found:
            places = ", ".join(describe_place(issue) for issue in found[:5])
            more = ", ..." if len(found) > 5 else ""
            lines.append(f"  - {label}: {len(found)} đoạn, ở dòng {places}{more}")
    return "\n".join(lines)


def describe_place(issue):
    """Vị trí tính theo số dòng trong samples.csv."""
    first, last = file_line(issue.first_row), file_line(issue.last_row)
    return str(first) if first == last else f"{first}-{last}"


def main():
    if len(sys.argv) != 2:
        sys.exit("Cách dùng: python -m firmware_anomaly_detection.quality <thư mục phiên>")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        session = load_session(sys.argv[1])
    except SessionError as error:
        print(f"TỪ CHỐI: {error}")
        sys.exit(1)
    report = check_session(session)
    print(format_report(report))
    sys.exit(0 if report.usable else 1)


if __name__ == "__main__":
    main()
