"""Tạo phiên đo MÔ PHỎNG để thử chương trình. Không phải số đo thật.

Chạy: python -m firmware_anomaly_detection.simulate <thư mục ra>
"""

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd


def make_session(rows=5000, period_us=1100, start_us=1_000_000):
    """Trả về (info, samples) của một phiên không có lỗi."""
    random = np.random.default_rng(0)
    # Tải giả: nền 60 mA, mỗi giây có 0,2 giây tăng lên 90 mA, cộng nhiễu.
    t_us = start_us + np.arange(rows) * period_us + random.integers(-20, 21, rows)
    phase_us = t_us % 1_000_000
    current_ma = np.where(phase_us < 200_000, 90.0, 60.0) + random.normal(0, 0.5, rows)
    samples = pd.DataFrame(
        {
            "boot_id": "a1",
            "seq": np.arange(rows),
            "t_us": t_us,
            "shunt_raw": np.round(current_ma * 0.1 * 1000 / 2.5).astype(int),
            "marker": (phase_us < 10_000).astype(int),
            "flag": 0,
        }
    )
    info = {
        "session_id": "mo-phong",
        "source": "simulated",
        "sensor": "INA226",
        "time_unit": "us",
        "shunt_lsb_uv": 2.5,
        "r_shunt_ohm": 0.1,
        "nominal_period_us": 1100,
    }
    return info, samples


def drop_rows(samples, fraction):
    """Xóa ngẫu nhiên một phần số dòng, giữ dòng đầu và cuối, để giả lập mất mẫu."""
    random = np.random.default_rng(1)
    count = round(len(samples) * fraction)
    rows = random.choice(np.arange(1, len(samples) - 1), size=count, replace=False)
    return samples.drop(index=rows).reset_index(drop=True)


def write_session(folder, info, samples):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    samples.to_csv(folder / "samples.csv", index=False)
    text = json.dumps(info, ensure_ascii=False, indent=2)
    (folder / "session.json").write_text(text, encoding="utf-8")
    return folder


def main():
    if len(sys.argv) != 2:
        sys.exit("Cách dùng: python -m firmware_anomaly_detection.simulate <thư mục ra>")
    sys.stdout.reconfigure(encoding="utf-8")
    info, good = make_session()

    faulty = drop_rows(good, 0.015)
    faulty.loc[1000, "t_us"] = faulty.loc[999, "t_us"] - 500  # sai thứ tự thời gian
    faulty.loc[2000:2004, "shunt_raw"] = 32767  # vượt thang đo

    for name, samples in [("phien_tot", good), ("phien_loi", faulty)]:
        print(write_session(Path(sys.argv[1]) / name, info | {"session_id": name}, samples))


if __name__ == "__main__":
    main()
