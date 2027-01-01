"""Mô hình đã khóa: bốn phương pháp, ngưỡng của từng phương pháp và cách hiệu chỉnh nhiệt độ.

Các lớp nằm ở tệp riêng, không nằm trong lock.py, để chương trình khác đọc lại được tệp đã lưu.
"""

import json
import platform
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn

from firmware_anomaly_detection.alarm import span_scores
from firmware_anomaly_detection.augment import (
    AugmentSettings,
    all_copies,
    learn_settings,
)
from firmware_anomaly_detection.detectors import make_detectors
from firmware_anomaly_detection.measure import sha256
from firmware_anomaly_detection.temperature import TemperatureEffect, fit_temperature
from firmware_anomaly_detection.windows import FEATURES, OK

MODEL_FILE = "mo_hinh.joblib"
SUMMARY_FILE = "khoa.json"
CORRECTED = " (hiệu chỉnh nhiệt độ)"


@dataclass
class Method:
    detector: object
    corrected: bool  # có hiệu chỉnh nhiệt độ trước khi chấm hay không
    threshold: float
    normal: float  # điểm thường gặp của A, chỉ dùng để hiện điểm cho dễ đọc


@dataclass
class Locked:
    methods: dict
    temperature: TemperatureEffect
    augment: AugmentSettings

    def scores(self, name, windows):
        """Điểm của từng đoạn. Đoạn không dùng được có điểm âm vô cùng."""
        method = self.methods[name]
        table = self.temperature.correct(windows) if method.corrected else windows
        result = np.full(len(windows), -np.inf)
        good = (windows["status"] == OK).to_numpy()
        if good.any():
            result[good] = method.detector.score(table.loc[good, FEATURES].to_numpy())
        return result

    def readable(self, name, score):
        """Đổi thang điểm: 0 là mức thường gặp của A, 1 là đúng bằng ngưỡng."""
        method = self.methods[name]
        return (score - method.normal) / (method.threshold - method.normal)


def train_and_lock(train, threshold):
    """train là các phiên A của buổi 1, threshold là các phiên A dài của buổi 2."""
    for session in train + threshold:
        if session.info["firmware"] != "A" or session.info["board"] != 1:
            raise ValueError(f"{session.session_id} không phải firmware A trên bo 1")
    effect = fit_temperature(train + threshold)
    settings = learn_settings(train + threshold, effect)
    train_windows = pd.concat(
        [copy.windows() for session in train for copy in all_copies(session, settings)]
    )
    train_windows = train_windows[train_windows["status"] == OK]
    threshold_windows = [
        copy.windows() for session in threshold for copy in all_copies(session, settings)
    ]

    locked = Locked({}, effect, settings)
    for corrected in [False, True] if effect.usable else [False]:
        table = effect.correct(train_windows) if corrected else train_windows
        features = table[FEATURES].to_numpy()
        for name, detector in make_detectors().items():
            name += CORRECTED if corrected else ""
            detector.fit(features)
            normal = float(np.median(detector.score(features)))
            locked.methods[name] = Method(detector, corrected, np.nan, normal)
            highest = max(
                span_scores(w["start_us"], locked.scores(name, w), w["status"] == OK).max()
                for w in threshold_windows
            )
            locked.methods[name].threshold = float(highest)
    return locked


def save_lock(folder, locked, sessions):
    """Ghi mô hình và bản tóm tắt. Đã có bản khóa thì không ghi đè."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    joblib.dump(locked, folder / MODEL_FILE)
    summary = {
        "khoa_luc": datetime.now().astimezone().isoformat(timespec="seconds"),
        "sha256_mo_hinh": sha256(folder / MODEL_FILE),
        "python": platform.python_version(),
        "scikit_learn": sklearn.__version__,
        "phien_da_dung": sessions,
        "nhiet_do": asdict(locked.temperature) | {"co_hieu_chinh": locked.temperature.usable},
        "tao_them": asdict(locked.augment),
        "nguong": {name: method.threshold for name, method in locked.methods.items()},
    }
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    (folder / SUMMARY_FILE).write_text(text + "\n", encoding="utf-8")
    return summary


def load_lock(folder):
    """Đọc bản khóa, từ chối nếu tệp mô hình đã bị thay đổi sau khi khóa."""
    folder = Path(folder)
    summary = json.loads((folder / SUMMARY_FILE).read_text(encoding="utf-8"))
    if sha256(folder / MODEL_FILE) != summary["sha256_mo_hinh"]:
        raise ValueError("Tệp mô hình đã bị thay đổi sau khi khóa")
    return joblib.load(folder / MODEL_FILE)
