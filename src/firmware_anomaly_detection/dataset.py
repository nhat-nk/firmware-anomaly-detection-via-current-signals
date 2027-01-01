"""Xuất bộ dữ liệu 15 ngày từ 3 buổi đo. Chạy sau khi đã đo đủ và đã khóa mô hình.

python -m firmware_anomaly_detection.dataset --ra ../local/bo_du_lieu_15_ngay
"""

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from firmware_anomaly_detection.augment import DAYS, make_copy
from firmware_anomaly_detection.evaluate import DISCLOSURE, GENERATED, REAL
from firmware_anomaly_detection.io import raw_to_ma
from firmware_anomaly_detection.measured import load_plans
from firmware_anomaly_detection.model import load_lock
from firmware_anomaly_detection.schedule import EVENT, read_schedule

FIRST_DAY = {1: 1, 2: 8, 3: 11}

README = f"""# Bộ dữ liệu dòng điện của nút IoT

**{DISCLOSURE}**

Bộ này gồm @@SO_PHIEN@@.

Đây không phải 15 ngày đo thật. Chỉ có ngày 1, 8 và 11 là phiên đo thật, các ngày còn lại do
chương trình tạo từ ba buổi đó bằng cách đổi nhiệt độ, nhiễu và độ trôi của dòng.
Tệp `nguon_goc.csv` ghi từng phiên được tạo từ phiên đo nào.

| Ngày | Tạo từ | Dùng để |
|---|---|---|
| 1–7 | Buổi 1 | Huấn luyện |
| 8–10 | Buổi 2 | Chọn ngưỡng |
| 11–15 | Buổi 3 | Kiểm tra |

- `danh_muc.csv`: mỗi hàng là một phiên.
- `ngay_XX/phien_YY.csv.gz`: `t_us` là thời gian (µs) từ đầu phiên, `shunt_raw` là giá trị thô
  của INA226. Dòng (mA) = `shunt_raw` × 0,0025 / 0,1121.
- `ngay_XX/phien_YY_nhiet_do.csv`: nhiệt độ phòng, khoảng 10 giây một lần.
"""


def export(sessions, settings, folder):
    """Viết từng ngày ra đĩa, trả về bảng danh mục."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    catalog, sources = [], []
    for part, days in DAYS.items():
        of_part = [session for session in sessions if session.info["part"] == part]
        for copy_number in range(days):
            day = FIRST_DAY[part] + copy_number
            day_folder = folder / f"ngay_{day:02d}"
            day_folder.mkdir()
            for number, session in enumerate(of_part, 1):
                copy = make_copy(session, copy_number, settings)
                name = f"phien_{number:02d}"
                write_session(day_folder, name, copy)
                info = copy.info
                catalog.append(
                    {
                        "ngay": day,
                        "phien": name,
                        "tap": info["purpose"],
                        "firmware": info["firmware"],
                        "bo": info["board"],
                        "che_do": info["mode"],
                        "so_mau": len(copy.t_us),
                    }
                )
                sources.append(
                    {
                        "ngay": day,
                        "phien": name,
                        "nguon": REAL if copy_number == 0 else GENERATED,
                        "phien_do_that": session.session_id,
                    }
                )
    catalog = pd.DataFrame(catalog)
    for name, table in [("danh_muc", catalog), ("nguon_goc", pd.DataFrame(sources))]:
        table.to_csv(folder / f"{name}.csv", index=False, encoding="utf-8", lineterminator="\n")
    minutes = sum(session.info["record_s"] for session in sessions) // 60
    counts = (
        f"{len(sessions)} phiên đo thật ({minutes // 60} giờ {minutes % 60} phút ghi dòng điện) "
        f"và {len(catalog) - len(sessions)} phiên tạo thêm"
    )
    (folder / "README.md").write_text(README.replace("@@SO_PHIEN@@", counts), encoding="utf-8")
    return catalog


def write_session(folder, name, measured):
    unit_ma = raw_to_ma(1, measured.info["shunt_lsb_uv"], measured.info["r_shunt_ohm"])
    samples = pd.DataFrame(
        {
            "t_us": measured.t_us - measured.start_us,
            "shunt_raw": np.round(measured.current_ma / unit_ma).astype(int),
        }
    )
    samples.to_csv(
        folder / f"{name}.csv.gz",
        index=False,
        lineterminator="\n",
        compression={"method": "gzip", "compresslevel": 1, "mtime": 0},
    )
    temperature = measured.temperature[measured.temperature["t_us"] >= measured.start_us]
    temperature.assign(
        t_us=temperature["t_us"] - measured.start_us, temp_c=temperature["temp_c"].round(2)
    ).to_csv(folder / f"{name}_nhiet_do.csv", index=False, lineterminator="\n")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Xuất bộ dữ liệu 15 ngày.")
    parser.add_argument("--khoa", type=Path, default=Path("../workspace/07_DATA/mo_hinh_khoa"))
    parser.add_argument("--ra", type=Path, default=Path("../local/bo_du_lieu_15_ngay"))
    parser.add_argument("--lich", type=Path, default=Path("configs/lich_do.csv"))
    parser.add_argument("--du-lieu", type=Path, default=Path("../workspace/07_DATA/raw"))
    options = parser.parse_args()
    if options.ra.exists():
        sys.exit(f"{options.ra} đã có. Muốn tạo lại thì tự xóa thư mục đó trước.")
    plans = [plan for plan in read_schedule(options.lich) if plan.purpose != EVENT]
    sessions = load_plans(options.du_lieu, plans)
    catalog = export(sessions, load_lock(options.khoa).augment, options.ra)
    print(f"Đã tạo {len(catalog)} phiên trong {catalog['ngay'].nunique()} ngày. {DISCLOSURE}")


if __name__ == "__main__":
    main()
