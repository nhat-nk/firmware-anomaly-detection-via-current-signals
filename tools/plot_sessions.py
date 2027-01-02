"""Vẽ mỗi phiên đo thành một ảnh PNG để xem phiên đó có ổn không.

Chương trình đo tự gọi sau mỗi phiên. Tự chạy ở thư mục repository: python tools/plot_sessions.py
Ảnh nằm trong data/plots, cùng tên với phiên. Phiên bị loại nằm trong data/plots/rejected.
Phiên đã có ảnh thì bỏ qua.
"""

import argparse
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from firmware_anomaly_detection.io import SessionError, load_session
from firmware_anomaly_detection.measure import PLOTS, REJECTED
from firmware_anomaly_detection.recording import find_problems

INK, SOFT, GRID, LINE, BAD, GOOD = "#191919", "#666666", "#e7e7e7", "#257de0", "#dc3c3d", "#006c10"


def draw(folder, path, used):
    """Vẽ một phiên. Mỗi điểm trên đường là trung vị của dòng điện trong 1 giây."""
    session = load_session(folder)
    problems = find_problems(folder)
    info, samples = session.info, session.samples
    first_us = samples["t_us"].iloc[0]

    def minutes(t_us):
        return (t_us - first_us) / 60e6

    second = (samples["t_us"] - first_us) // 1_000_000
    level = samples["current_ma"].groupby(second).median()
    packets = minutes(pd.read_csv(folder / "node.csv")["t_us"])
    end, warmup = minutes(samples["t_us"].iloc[-1]), info["warmup_s"] / 60

    figure, axis = plt.subplots(figsize=(10, 4.8), layout="constrained")
    if warmup:
        axis.axvspan(0, warmup, color="#f1f1f1", linewidth=0)
        for middle, text in [(warmup / 2, "Đợi bo ấm (bỏ)"), ((warmup + end) / 2, "Phần ghi")]:
            axis.text(middle, 0.96, text, transform=axis.get_xaxis_transform(), ha="center", va="top",
                      color=SOFT)
    axis.plot(level.index / 60, level, color=LINE, linewidth=2, label="Dòng điện")
    axis.plot(packets, [6] * len(packets), "|", color=SOFT, markersize=9, label="Bo 3 nhận được một gói")
    for number, restart in enumerate(info["restarts"]):
        axis.axvline(minutes(restart["t_us"]), color=BAD, linewidth=1.5,
                     label="Nút khởi động lại" if number == 0 else None)
    axis.set_xlim(0, end)
    axis.set_ylim(0, max(120, level.max() * 1.1))
    axis.set_xlabel("Số phút từ lúc bắt đầu ghi", color=SOFT)
    axis.set_ylabel("Dòng điện (mA)", color=SOFT)
    axis.grid(axis="y", color=GRID)
    axis.spines[["top", "right", "left"]].set_visible(False)
    axis.tick_params(colors=SOFT, length=0)
    figure.legend(loc="outside lower center", ncols=3, frameon=False)

    if problems:
        status, color = "PHẢI ĐO LẠI: " + "; ".join(problems), BAD
    else:
        status, color = ("ĐẠT", GOOD) if used else ("KHÔNG DÙNG", SOFT)
    figure.suptitle(info["session_id"], x=0.01, ha="left", color=INK, weight="bold", size=14)
    axis.set_title(status, loc="left", color=color, weight="bold", size=11, wrap=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(path, dpi=130)
    plt.close(figure)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Vẽ các phiên đo chưa có ảnh.")
    parser.add_argument("--du-lieu", type=Path, default=Path("../workspace/07_DATA/raw"))
    parser.add_argument("--ra", type=Path, default=PLOTS)
    options = parser.parse_args()
    data = options.du_lieu
    for info_file in sorted([*data.glob("b*/session.json"), *data.glob(f"{REJECTED}/*/session.json")]):
        folder = info_file.parent
        used = folder.parent == data
        path = (options.ra if used else options.ra / "rejected") / f"{folder.name}.png"
        if path.exists():
            continue
        try:
            draw(folder, path, used)
            print(f"Đã vẽ {path}")
        except SessionError as error:
            print(f"Không vẽ được {folder.name}: {error}")


if __name__ == "__main__":
    main()
