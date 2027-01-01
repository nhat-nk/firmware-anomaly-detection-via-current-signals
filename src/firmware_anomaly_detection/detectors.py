"""Bốn phương pháp chấm điểm. Cả bốn chỉ học từ firmware A.

Mỗi phương pháp có hàm score: điểm càng cao thì đoạn càng khác A.
Thang điểm của các phương pháp khác nhau nên mỗi phương pháp có ngưỡng riêng.
"""

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import StandardScaler
from sklearn.svm import OneClassSVM


class ZScore:
    """Điểm là độ lệch lớn nhất trong 5 con số, tính bằng số lần độ lệch chuẩn của A."""

    def fit(self, features):
        self.mean_ = features.mean(axis=0)
        self.std_ = features.std(axis=0)
        if (self.std_ == 0).any():
            raise ValueError("Có đặc trưng không hề thay đổi, không tính được điểm z")
        return self

    def score(self, features):
        return np.abs((features - self.mean_) / self.std_).max(axis=1)


class SklearnDetector:
    """Bọc một mô hình của scikit-learn: chuẩn hóa trước, rồi đổi dấu để điểm cao là lạ."""

    def __init__(self, model):
        self.model = model

    def fit(self, features):
        self.scaler_ = StandardScaler().fit(features)
        self.model.fit(self.scaler_.transform(features))
        return self

    def score(self, features):
        return -self.model.score_samples(self.scaler_.transform(features))


def make_detectors():
    """Tham số được chọn trước khi có dữ liệu và không chỉnh theo kết quả."""
    return {
        "z-score": ZScore(),
        "Isolation Forest": SklearnDetector(IsolationForest(n_estimators=200, random_state=0)),
        "LOF": SklearnDetector(LocalOutlierFactor(n_neighbors=20, novelty=True)),
        "One-Class SVM": SklearnDetector(OneClassSVM(nu=0.05, gamma="scale")),
    }
