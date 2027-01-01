"""Huấn luyện bốn phương pháp, chọn ngưỡng rồi khóa lại. Chạy một lần sau buổi 2.

python -m firmware_anomaly_detection.lock --ra ../workspace/07_DATA/mo_hinh_khoa
"""

import argparse
import json
import sys
from pathlib import Path

from firmware_anomaly_detection.measured import load_plans
from firmware_anomaly_detection.model import save_lock, train_and_lock
from firmware_anomaly_detection.schedule import THRESHOLD, TRAIN, read_schedule


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Huấn luyện, chọn ngưỡng và khóa mô hình.")
    parser.add_argument("--ra", type=Path, default=Path("../workspace/07_DATA/mo_hinh_khoa"))
    parser.add_argument("--lich", type=Path, default=Path("configs/lich_do.csv"))
    parser.add_argument("--du-lieu", type=Path, default=Path("../workspace/07_DATA/raw"))
    options = parser.parse_args()
    if options.ra.exists():
        sys.exit(f"{options.ra} đã có bản khóa. Khóa xong thì không huấn luyện lại.")

    plans = read_schedule(options.lich)
    train_plans = [plan for plan in plans if plan.purpose == TRAIN]
    threshold_plans = [plan for plan in plans if plan.purpose == THRESHOLD]
    locked = train_and_lock(
        load_plans(options.du_lieu, train_plans), load_plans(options.du_lieu, threshold_plans)
    )
    summary = save_lock(
        options.ra, locked, [plan.session_id for plan in train_plans + threshold_plans]
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    print(f"Đã khóa vào {options.ra}. Từ đây không chỉnh mô hình và ngưỡng nữa.")


if __name__ == "__main__":
    main()
