"""Stop the background Datong Sports Center monitor process cleanly."""

from __future__ import annotations

import subprocess
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
PID_PATH = DATA_DIR / "monitor.pid"


def kill_pid(pid: int) -> bool:
    res = subprocess.run(
        ["taskkill", "/PID", str(pid), "/F"],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0


def find_pids_on_port(port: int = 8765) -> list[int]:
    res = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            f"(Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue).OwningProcess",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    pids: list[int] = []
    for line in res.stdout.splitlines():
        line = line.strip()
        if line.isdigit():
            pids.append(int(line))
    return list(dict.fromkeys(pids))


def main() -> None:
    stopped: list[int] = []

    if PID_PATH.is_file():
        raw = PID_PATH.read_text(encoding="utf-8", errors="ignore").strip()
        if raw.isdigit():
            pid = int(raw)
            if kill_pid(pid):
                stopped.append(pid)
        PID_PATH.unlink(missing_ok=True)

    for pid in find_pids_on_port(8765):
        if pid not in stopped and kill_pid(pid):
            stopped.append(pid)

    if stopped:
        print(f"已關閉背景監聽程序 (PID: {', '.join(map(str, stopped))})")
    else:
        print("目前沒有正在執行的監聽程序。")


if __name__ == "__main__":
    main()
