"""Đo phiên kế tiếp trong lịch. Chương trình nhắc từng việc cần làm.

python -m firmware_anomaly_detection.measure --nut COM4 --bo-ghi COM5 --tram-thu COM3
    --chay-thu   chạy thử firmware A 30 phút để kiểm tra mạch
    --xem        chỉ xem lịch và những phiên đã đo
"""

import argparse
import hashlib
import shutil
import stat
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from firmware_anomaly_detection.io import SessionError, load_session
from firmware_anomaly_detection.quality import check_session
from firmware_anomaly_detection.recording import (
    SessionRecorder,
    find_notes,
    find_problems,
    split_brownouts,
)
from firmware_anomaly_detection.schedule import (
    BUILDS,
    EVENT,
    TRIAL,
    read_schedule,
    trial_plan,
)
from firmware_anomaly_detection.stream import RECEIVER_BAUD, RECORDER_BAUD, SerialLines

REJECTED = "khong_dung"
PLOT_SESSIONS = Path("tools/plot_sessions.py")
PLOTS = Path("data/plots")
PIO = r'& "$env:USERPROFILE\.platformio\penv\Scripts\pio.exe"'
SILENCE_LIMIT = 50  # 50 lần đợi 0,2 giây là 10 giây không có dòng nào từ bộ ghi


def next_plan(plans, data):
    return next((plan for plan in plans if not (data / plan.session_id).exists()), None)


def sha256(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def store(source, target):
    """Chép phiên vào nơi lưu, so mã băm từng tệp rồi đặt chỉ đọc. Bản ở source giữ làm bản sao."""
    target.parent.mkdir(parents=True, exist_ok=True)
    files = sorted(path for path in source.iterdir() if path.is_file())
    listing = "".join(f"{sha256(path)}  {path.name}\n" for path in files)
    (source / "sha256.txt").write_text(listing, encoding="ascii", newline="\n")
    partial = target.with_name(target.name + ".dang_chep")
    if partial.exists():
        shutil.rmtree(partial)
    shutil.copytree(source, partial)
    for path in files:
        if sha256(path) != sha256(partial / path.name):
            raise OSError(f"Bản chép của {path.name} không giống bản gốc")
    for path in partial.iterdir():
        path.chmod(stat.S_IREAD)
    partial.rename(target)


def instructions(plan, number, total, node_port):
    title = "CHẠY THỬ 30 PHÚT" if plan.purpose == TRIAL else f"PHIÊN {number}/{total}"
    lines = [f"===== {title}: {plan.session_id} ====="]
    if plan.purpose == EVENT:
        lines.append("Giữ nguyên mạch đang chạy, KHÔNG rút nguồn và KHÔNG nạp lại.")
        lines.append("Nếu nút vừa bị mất điện thì cắm điện và đợi 5 phút trước.")
        return lines
    lines.append("1. RÚT nguồn 5 V của nút, rồi mới cắm USB vào nút.")
    lines.append("2. Mở cửa sổ PowerShell thứ hai ở thư mục repository, dán lệnh nạp này:")
    lines.append(
        f"   {PIO} run -d firmware\\node -e {BUILDS[plan.firmware]}"
        f" -t upload --upload-port {node_port}"
    )
    lines.append("3. RÚT USB khỏi nút. Chưa cắm nguồn 5 V.")
    lines.append(f"Nút dùng bo {plan.board}, chế độ {plan.mode}.")
    return lines


def confirm(plan, ask):
    """Người đo gõ lại tên bản vừa nạp, để tránh gắn nhầm nhãn."""
    if plan.purpose == EVENT:
        ask("Sẵn sàng thì nhấn Enter: ")
        return
    expected = BUILDS[plan.firmware]
    while ask(f"Gõ tên bản vừa nạp ({expected}): ").strip().lower() != expected:
        print("Chưa khớp. Nếu đã nạp nhầm thì nạp lại.")


def record(plan, folder, recorder_port, receiver_port, started_at):
    """Ghi một phiên. Ctrl+C hoặc mất kết nối với bo 2 thì dừng nhưng vẫn giữ phần đã ghi."""
    recording = SessionRecorder(plan, folder, has_receiver=receiver_port is not None)
    silence = 0
    try:
        while not recording.done:
            lines = recorder_port.read()
            recording.feed_recorder(lines)
            if receiver_port is not None:
                recording.feed_receiver(receiver_port.read(timeout=0.001))
            silence = 0 if lines else silence + 1
            if recorder_port.error or silence >= SILENCE_LIMIT:
                print(f"Mất kết nối với bộ ghi. {recorder_port.error or ''}")
                break
        if recording.done:
            recorder_port.write("s")
            for _ in range(10):
                recording.feed_recorder(recorder_port.read())
                if recording.totals:
                    break
    except KeyboardInterrupt:
        print("Đã dừng theo yêu cầu.")
    finally:
        recording.close(started_at)


def trial_report(folder):
    """Kết quả lần chạy thử, theo tiêu chí ở bước 4 của kế hoạch."""
    session = load_session(folder)
    report = check_session(session)
    accepted, during = split_brownouts(session)
    return [
        f"Mất mẫu: {report.lost_fraction:.2%} (cần dưới 1%)",
        f"Số lần tụt áp trong lúc ghi: {len(during)} (cần 0)",
        f"Số lần tụt áp trong lúc đợi bo ấm: {len(accepted)} (không cần đo lại)",
        f"Số gói trạm thu nhận được: {session.info['node_packets']} (khoảng 200 trong 35 phút)",
    ]


def print_schedule(plans, data):
    for number, plan in enumerate(plans, 1):
        done = "xong" if (data / plan.session_id).exists() else "    "
        print(f"{number:2}  {done}  buổi {plan.part}  {plan.session_id}")


def plot_sessions(data, images=PLOTS):
    """Vẽ phiên vừa đo bằng chương trình riêng, để vẽ lỗi cũng không ảnh hưởng việc đo."""
    sys.stdout.flush()
    command = [sys.executable, PLOT_SESSIONS, "--du-lieu", data, "--ra", images]
    if subprocess.run(command, check=False).returncode:
        print("Chưa vẽ được đồ thị. Dữ liệu đo vẫn được lưu bình thường.")


def parse_arguments(arguments=None):
    parser = argparse.ArgumentParser(description="Đo phiên kế tiếp trong lịch.")
    parser.add_argument("--nut", metavar="COM", help="cổng COM của nút, chỉ dùng khi nạp")
    parser.add_argument("--bo-ghi", metavar="COM", help="cổng COM của bo 2")
    parser.add_argument("--tram-thu", metavar="COM", help="cổng COM của trạm thu")
    parser.add_argument("--chay-thu", action="store_true", help="chạy thử A 30 phút")
    parser.add_argument("--xem", action="store_true", help="xem lịch và những phiên đã đo")
    parser.add_argument("--lich", type=Path, default=Path("configs/lich_do.csv"))
    parser.add_argument("--du-lieu", type=Path, default=Path("../workspace/07_DATA/raw"))
    parser.add_argument("--tam", type=Path, default=Path("../local/dang_do"))
    return parser.parse_args(arguments)


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    options = parse_arguments()
    plans = read_schedule(options.lich)
    if options.xem:
        print_schedule(plans, options.du_lieu)
        return
    ports = [options.nut, options.bo_ghi, options.tram_thu]
    if None in ports or len(set(ports)) < 3:
        sys.exit("Cần ba cổng COM khác nhau. Ví dụ: --nut COM4 --bo-ghi COM5 --tram-thu COM3")
    plan = trial_plan() if options.chay_thu else next_plan(plans, options.du_lieu)
    if plan is None:
        sys.exit("Đã đo xong mọi phiên trong lịch.")

    number = 0 if plan.purpose == TRIAL else plans.index(plan) + 1
    print("\n".join(instructions(plan, number, len(plans), options.nut)))
    confirm(plan, input)

    started_at = datetime.now().astimezone()
    stamp = started_at.strftime("%Y%m%d_%H%M%S")
    folder = options.tam / f"{plan.session_id}_{stamp}"
    ports = []
    try:
        for port, baud in [(options.bo_ghi, RECORDER_BAUD), (options.tram_thu, RECEIVER_BAUD)]:
            ports.append(SerialLines(port, baud))
        record(plan, folder, *ports, started_at.isoformat(timespec="seconds"))
    except OSError as error:
        sys.exit(f"Không mở được cổng COM: {error}")
    finally:
        for port in ports:
            port.close()

    problems = find_problems(folder)
    if problems:
        store(folder, options.du_lieu / REJECTED / folder.name)
        print("PHẢI ĐO LẠI phiên này, vì:")
        print("\n".join(f"  - {problem}" for problem in problems))
        print(f"Dữ liệu vẫn được giữ trong {options.du_lieu / REJECTED}")
    elif plan.purpose == TRIAL:
        store(folder, options.du_lieu / "chay_thu" / folder.name)
        print("CHẠY THỬ ĐẠT.")
    else:
        store(folder, options.du_lieu / plan.session_id)
        following = next_plan(plans, options.du_lieu)
        print(f"ĐÃ LƯU phiên {number}/{len(plans)}.")
        for note in find_notes(folder):
            print(f"  Ghi chú: {note}")
        print(f"Phiên sau: {following.session_id}" if following else "Đã đo đủ lịch.")
    if plan.purpose == TRIAL:
        try:
            print("\n".join(trial_report(folder)))
        except SessionError:
            pass
    plot_sessions(options.du_lieu)
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
