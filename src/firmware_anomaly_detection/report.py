"""Báo cáo một phiên đo: bảng số liệu và hình vẽ.

Chạy: python -m firmware_anomaly_detection.report <thư mục phiên> <tệp png>
"""

import sys

import numpy as np
from matplotlib.figure import Figure

from firmware_anomaly_detection.io import SessionError, load_session
from firmware_anomaly_detection.quality import check_session, format_report

LINE_COLOR = "#1f5fa8"
GAP_COLOR = "#d6402b"


def summarize(samples):
    """Năm số liệu của phiên: số mẫu, thời lượng (giây), trung vị, nhỏ nhất, lớn nhất (mA)."""
    t_us = samples["t_us"]
    current_ma = samples["current_ma"]
    return {
        "rows": len(samples),
        "duration_s": (t_us.iloc[-1] - t_us.iloc[0]) / 1_000_000,
        "median_ma": current_ma.median(),
        "min_ma": current_ma.min(),
        "max_ma": current_ma.max(),
    }


def break_at_gaps(t_s, current_ma, gap_rows):
    """Chèn NaN vào cả hai mảng tại mỗi khoảng trống để đường vẽ bị ngắt ở đó.

    gap_rows là vị trí của các dòng ngay sau khoảng trống. Hai mảng ban đầu không thay đổi.
    """
    return np.insert(t_s, gap_rows, np.nan), np.insert(current_ma, gap_rows, np.nan)


def plot_current(ax, samples, gap_rows):
    """Vẽ dòng điện theo thời gian, tính từ mẫu đầu tiên. Đường vẽ bị ngắt tại khoảng trống."""
    t_us = samples["t_us"].to_numpy()
    t_s = (t_us - t_us[0]) / 1_000_000
    x, y = break_at_gaps(t_s, samples["current_ma"].to_numpy(), gap_rows)
    ax.plot(x, y, color=LINE_COLOR, linewidth=0.8)
    ax.set_xlabel("Thời gian (s)")
    ax.set_ylabel("Dòng điện (mA)")


def plot_distribution(ax, samples):
    """Vẽ phân phối của dòng điện: mỗi mức dòng xuất hiện bao nhiêu lần."""
    ax.hist(samples["current_ma"], bins=100, color=LINE_COLOR)
    ax.set_xlabel("Dòng điện (mA)")
    ax.set_ylabel("Số mẫu")


def mark_gaps(ax, samples, gap_rows):
    """Đánh dấu khoảng trống ở mép dưới hình, vì khoảng trống ngắn khó thấy trên đường vẽ."""
    if not gap_rows:
        return
    t_s = (samples["t_us"].iloc[gap_rows] - samples["t_us"].iloc[0]) / 1_000_000
    height = np.full(len(gap_rows), 0.03)
    transform = ax.get_xaxis_transform()  # trục dọc tính theo tỷ lệ chiều cao hình, từ 0 tới 1
    label = f"{len(gap_rows)} khoảng trống"
    ax.plot(t_s, height, "|", color=GAP_COLOR, markersize=10, transform=transform, label=label)
    ax.legend(loc="upper right")


def find_gap_rows(quality):
    """Vị trí các khoảng trống, tức là chỗ mất mẫu hoặc lấy mẫu trễ."""
    return [issue.first_row for issue in quality.issues if issue.kind in ("lost", "late")]


def make_figure(session, quality):
    """Hình gồm hai khung: dòng điện theo thời gian và phân phối của dòng điện."""
    figure = Figure(figsize=(10, 7), layout="constrained")
    top, bottom = figure.subplots(2, 1)
    verdict = "dùng được" if quality.usable else "KHÔNG dùng được"
    figure.suptitle(f"Phiên {quality.session_id}: {verdict}")
    gap_rows = find_gap_rows(quality)
    plot_current(top, session.samples, gap_rows)
    mark_gaps(top, session.samples, gap_rows)
    plot_distribution(bottom, session.samples)
    return figure


def main():
    if len(sys.argv) != 3:
        sys.exit("Cách dùng: python -m firmware_anomaly_detection.report <thư mục phiên> <tệp png>")
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        session = load_session(sys.argv[1])
    except SessionError as error:
        print(f"TỪ CHỐI: {error}")
        sys.exit(1)
    quality = check_session(session)
    print(format_report(quality))
    print("Số liệu:")
    for name, value in summarize(session.samples).items():
        print(f"  {name:<11}{value:>10.2f}")
    make_figure(session, quality).savefig(sys.argv[2], dpi=150)
    print(f"Đã lưu hình: {sys.argv[2]}")


if __name__ == "__main__":
    main()
