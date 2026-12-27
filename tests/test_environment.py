"""Kiểm tra môi trường: đúng phiên bản thư viện và thư viện chạy được."""

import sys
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pytest
from sklearn.ensemble import IsolationForest

import firmware_anomaly_detection

LOCK_FILE = Path(__file__).parent.parent / "requirements.lock"


def read_lock():
    """Trả về danh sách (tên, phiên bản) ghi trong requirements.lock."""
    pins = []
    for line in LOCK_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            name, pinned = line.split("==")
            pins.append((name, pinned))
    return pins


def test_python_version():
    assert sys.version_info[:2] == (3, 14)


def test_package_is_importable():
    assert firmware_anomaly_detection.__version__ == version("firmware-anomaly-detection")


@pytest.mark.parametrize("name, pinned", read_lock())
def test_library_matches_lock(name, pinned):
    if name == "colorama" and sys.platform != "win32":
        pytest.skip("colorama chỉ cần trên Windows")
    assert version(name) == pinned


def test_libraries_can_compute():
    # Số bịa để thử thư viện, không phải số đo thật.
    values = np.array([[10.0], [10.1], [9.9], [10.0], [10.2], [9.8], [50.0]])
    model = IsolationForest(random_state=0).fit(values)
    assert model.score_samples(values).argmin() == 6
