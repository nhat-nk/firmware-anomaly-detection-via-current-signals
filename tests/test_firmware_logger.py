"""Dịch và chạy phần xử lý của bộ ghi (recorder.h) ngay trên máy tính, không cần bo mạch.

Cần trình dịch g++. Máy không có g++ thì các test này được bỏ qua (skipped).
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SOURCE = ROOT / "tests" / "firmware" / "test_recorder.cpp"
CASES = re.findall(r"RUN\((\w+)\)\n", SOURCE.read_text(encoding="utf-8"))

pytestmark = pytest.mark.skipif(shutil.which("g++") is None, reason="Máy này không có g++")


@pytest.fixture(scope="module")
def program(tmp_path_factory):
    output = tmp_path_factory.mktemp("firmware") / "test_recorder.exe"
    command = ["g++", "-std=c++17", "-static", "-Wall", "-I", str(ROOT / "firmware/logger/src")]
    subprocess.run([*command, str(SOURCE), "-o", str(output)], check=True)
    return output


@pytest.mark.parametrize("case", CASES)
def test_recorder(program, case):
    result = subprocess.run([str(program), case], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout
