"""Chấm buổi 3 và bốn tình huống bằng mô hình đã khóa, rồi viết các bảng kết quả.

python -m firmware_anomaly_detection.evaluate --ra ../workspace/07_DATA/ket_qua
"""

import argparse
import sys
from pathlib import Path

import pandas as pd

from firmware_anomaly_detection.alarm import session_result
from firmware_anomaly_detection.augment import all_copies
from firmware_anomaly_detection.measured import load_plans
from firmware_anomaly_detection.metrics import session_metrics
from firmware_anomaly_detection.model import load_lock
from firmware_anomaly_detection.schedule import (
    EVENT,
    ORIGINAL,
    SECRET,
    TEST,
    read_schedule,
)
from firmware_anomaly_detection.stream import BROWNOUT
from firmware_anomaly_detection.windows import SKIP_AFTER_OFF_US, WINDOW_US

REAL, GENERATED = "đo thật", "tạo thêm"
MAIN, BOARD_3, SECRET_GROUP, EVENT_GROUP = "chính, bo 1", "bo 3", "B bí mật", "tình huống"
DISCLOSURE = (
    "Bộ dữ liệu 15 ngày được tạo từ 3 buổi đo trong 2 ngày trên mạch thật "
    "bằng phương pháp tăng cường dữ liệu."
)


def group_of(info):
    if info["purpose"] == EVENT:
        return EVENT_GROUP
    if info["firmware"] == SECRET:
        return SECRET_GROUP
    return MAIN if info["board"] == 1 else BOARD_3


def brownout_times(session):
    """Các lần tụt áp có ảnh hưởng tới phần ghi. Lần xảy ra khi đang đợi bo ấm thì bỏ qua."""
    return [
        restart["t_us"]
        for restart in session.info["restarts"]
        if restart["reason"] == BROWNOUT
        and restart["t_us"] + SKIP_AFTER_OFF_US > session.start_us
    ]


def without_restarts(windows, times):
    """Bỏ các đoạn chạm vào lúc khởi động lại và 10 giây sau đó."""
    start_us = windows["start_us"]
    keep = pd.Series(True, index=windows.index)
    for t_us in times:
        keep &= (start_us + WINDOW_US <= t_us) | (start_us >= t_us + SKIP_AFTER_OFF_US)
    return windows[keep]


def score_sessions(locked, sessions):
    """Mỗi hàng là kết quả của một phiên với một phương pháp."""
    rows = []
    for session in sessions:
        is_event = session.info["purpose"] == EVENT
        copies = [session] if is_event else all_copies(session, locked.augment)
        for number, copy in enumerate(copies):
            windows = copy.windows()
            restarts = brownout_times(copy)
            versions = {"đủ phiên": windows}
            if restarts:
                versions["bỏ đoạn khởi động lại"] = without_restarts(windows, restarts)
            for version, table in versions.items():
                for name, method in locked.methods.items():
                    alarmed, after_s, highest = session_result(
                        table, locked.scores(name, table), method.threshold
                    )
                    rows.append(
                        {
                            "phien": copy.session_id,
                            "nguon": REAL if number == 0 else GENERATED,
                            "ban": number,
                            "nhom": group_of(copy.info),
                            "bo": copy.info["board"],
                            "firmware": copy.info["firmware"],
                            "che_do": copy.info["mode"],
                            "tinh_huong": copy.info["event"],
                            "cach_tinh": version,
                            "phuong_phap": name,
                            "canh_bao": alarmed,
                            "sau_giay": after_s,
                            "diem": locked.readable(name, highest),
                        }
                    )
    return pd.DataFrame(rows)


def metric_table(results):
    """Chỉ số của bo 1 và bo 3. Bản tạo thêm không độc lập nên không có khoảng tin cậy."""
    rows = []
    compared = results[results["nhom"].isin([MAIN, BOARD_3])]
    # Phiên không bị tụt áp có kết quả giống nhau ở cả hai cách tính.
    for version in compared["cach_tinh"].unique():
        chosen = compared[compared["cach_tinh"] == version]
        if version != "đủ phiên":
            replaced = chosen.set_index(["phien", "ban", "phuong_phap"]).index
            full = compared[compared["cach_tinh"] == "đủ phiên"]
            same = ~full.set_index(["phien", "ban", "phuong_phap"]).index.isin(replaced)
            chosen = pd.concat([full[same], chosen])
        for (group, source, name), part in chosen.groupby(
            ["nhom", "nguon", "phuong_phap"], sort=False
        ):
            strange = ~part["firmware"].isin(ORIGINAL)
            metrics = session_metrics(strange, part["canh_bao"])
            if source == GENERATED:
                metrics |= dict.fromkeys(
                    ["recall_thap", "recall_cao", "bao_nham_thap", "bao_nham_cao"]
                )
            found = part[strange & part["canh_bao"]]["sau_giay"]
            metrics["phat_hien_sau_giay"] = found.median() if len(found) else None
            keys = {"nhom": group, "nguon": source, "cach_tinh": version, "phuong_phap": name}
            rows.append(keys | metrics)
    return pd.DataFrame(rows)


def firmware_table(results):
    """Số phiên có cảnh báo trên tổng số phiên đo thật, theo từng bản firmware."""
    real = results[(results["nguon"] == REAL) & (results["cach_tinh"] == "đủ phiên")]
    label = real["firmware"].where(real["tinh_huong"] == "", real["tinh_huong"])
    counts = real.assign(ban_chay=label).groupby(
        ["nhom", "ban_chay", "phuong_phap"], sort=False
    )["canh_bao"].agg(["sum", "size"])
    text = counts["sum"].astype(str) + "/" + counts["size"].astype(str)
    return text.unstack("phuong_phap", sort=False).reset_index()


def evaluate(locked, sessions, folder):
    """Chấm rồi lưu ba bảng. Đã có kết quả thì không ghi đè."""
    results = score_sessions(locked, sessions)
    tables = {
        "tung_phien": results,
        "chi_so": metric_table(results),
        "theo_firmware": firmware_table(results),
    }
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    for name, table in tables.items():
        table.to_csv(folder / f"{name}.csv", index=False, encoding="utf-8", lineterminator="\n")
    (folder / "ghi_chu.txt").write_text(
        f"{DISCLOSURE}\n"
        "Kết quả chính là các hàng “chính, bo 1” và “đo thật”.\n"
        "Toàn bộ phần kiểm tra được đo trong một ngày.\n",
        encoding="utf-8",
    )
    return tables


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Chấm buổi 3 bằng mô hình đã khóa.")
    parser.add_argument("--khoa", type=Path, default=Path("../workspace/07_DATA/mo_hinh_khoa"))
    parser.add_argument("--ra", type=Path, default=Path("../workspace/07_DATA/ket_qua"))
    parser.add_argument("--lich", type=Path, default=Path("configs/lich_do.csv"))
    parser.add_argument("--du-lieu", type=Path, default=Path("../workspace/07_DATA/raw"))
    options = parser.parse_args()
    if options.ra.exists():
        sys.exit(f"{options.ra} đã có kết quả. Muốn chạy lại từ đầu thì tự xóa thư mục đó trước.")
    locked = load_lock(options.khoa)
    plans = [plan for plan in read_schedule(options.lich) if plan.purpose in (TEST, EVENT)]
    tables = evaluate(locked, load_plans(options.du_lieu, plans), options.ra)
    with pd.option_context("display.width", 200, "display.max_columns", 30):
        print(tables["theo_firmware"].to_string(index=False))
    print(f"Đã lưu các bảng vào {options.ra}")


if __name__ == "__main__":
    main()
