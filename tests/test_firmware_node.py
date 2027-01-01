"""Dịch và chạy phần xử lý của nút IoT, trạm thu và DS18B20 trên máy tính, không cần bo mạch.

Cần trình dịch g++. Máy không có g++ thì các test dịch C++ được bỏ qua (skipped).
"""

import configparser
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
SOURCE = ROOT / "tests" / "firmware" / "test_node.cpp"
CASES = re.findall(r"RUN\((\w+)\)\n", SOURCE.read_text(encoding="utf-8"))
needs_compiler = pytest.mark.skipif(shutil.which("g++") is None, reason="Máy này không có g++")


@pytest.fixture(scope="module")
def program(tmp_path_factory):
    output = tmp_path_factory.mktemp("firmware") / "test_node.exe"
    command = ["g++", "-std=c++17", "-static", "-Wall", "-I", str(ROOT / "firmware")]
    subprocess.run([*command, str(SOURCE), "-o", str(output)], check=True)
    return output


@needs_compiler
@pytest.mark.parametrize("case", CASES)
def test_node(program, case):
    result = subprocess.run([str(program), case], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout


def read_builds():
    """Các cờ riêng của từng bản firmware trong platformio.ini."""
    config = configparser.ConfigParser(interpolation=None, comment_prefixes=(";",))
    config.read(ROOT / "firmware" / "node" / "platformio.ini", encoding="utf-8")
    builds = {}
    for section in config.sections():
        if section.startswith("env:"):
            flags = dict(re.findall(r"-D (\w+)=(\S+)", config[section]["build_flags"]))
            builds[section.removeprefix("env:")] = flags
    return builds


def test_six_builds_differ_only_where_planned():
    def planned(version, cpu, extra):
        return {
            "NODE_VERSION": f'\\"{version}\\"',
            "HIDDEN_CPU_PERCENT": str(cpu),
            "EXTRA_SEND_S": str(extra),
        }

    builds = read_builds()
    for flags in builds.values():
        flags.pop("BUILD_NAME")
    assert builds == {
        "a": planned("1.0.0", 0, 0),
        "a_phay": planned("1.0.1", 0, 0),
        "b1_nhe": planned("1.0.0", 2, 0),
        "b1_nang": planned("1.0.0", 50, 0),
        "b2_thua": planned("1.0.0", 0, 60),
        "b2_day": planned("1.0.0", 0, 5),
    }


def test_secret_parameters_are_ignored_by_git():
    ignored = (ROOT / "firmware" / "node" / ".gitignore").read_text(encoding="utf-8").split()
    assert "bi_mat.ini" in ignored
