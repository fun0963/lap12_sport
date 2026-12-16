"""Local web server and zero-token hourly scheduler for Datong Sports Center."""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
import traceback
from datetime import datetime, timedelta
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from db import (
    get_available_dates,
    get_latest_record,
    get_records,
    has_record_for_hour,
    init_db,
    upsert_record,
)
from scraper import TARGET_URL, fetch_headcount

STATIC_DIR = Path(__file__).resolve().parent / "static"
DATA_DIR = Path(__file__).resolve().parent / "data"
PID_PATH = DATA_DIR / "monitor.pid"
LOG_PATH = DATA_DIR / "monitor.log"
OPEN_HOUR = 6
CLOSE_HOUR = 22


class MonitorState:
    """Shared thread-safe state for scheduler status and last fetch outcome."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.last_attempt_at: str | None = None
        self.last_success_at: str | None = None
        self.last_error: str | None = None
        self.next_run_at: str | None = None

    def set_next_run(self, dt: datetime | None) -> None:
        with self._lock:
            self.next_run_at = dt.strftime("%Y-%m-%d %H:%M:%S") if dt else None

    def record_success(self, ts: str) -> None:
        with self._lock:
            self.last_attempt_at = ts
            self.last_success_at = ts
            self.last_error = None

    def record_error(self, ts: str, err: str) -> None:
        with self._lock:
            self.last_attempt_at = ts
            self.last_error = err

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "last_attempt_at": self.last_attempt_at,
                "last_success_at": self.last_success_at,
                "last_error": self.last_error,
                "next_run_at": self.next_run_at,
            }


STATE = MonitorState()


def is_business_hour(dt: datetime) -> bool:
    return OPEN_HOUR <= dt.hour <= CLOSE_HOUR


def next_scheduled_datetime(now: datetime) -> datetime:
    """Return the next top-of-hour (:00:05) within 06:00..22:00."""
    candidate = now.replace(minute=0, second=5, microsecond=0)
    if candidate <= now:
        candidate += timedelta(hours=1)

    while not is_business_hour(candidate):
        if candidate.hour > CLOSE_HOUR:
            candidate = (candidate + timedelta(days=1)).replace(
                hour=OPEN_HOUR, minute=0, second=5, microsecond=0
            )
        else:
            candidate = candidate.replace(
                hour=OPEN_HOUR, minute=0, second=5, microsecond=0
            )
    return candidate


def collect_once(source: str = "scheduled") -> dict[str, Any]:
    """Fetch current headcounts and upsert into the current hour slot (HH:00:00)."""
    now = datetime.now()
    actual_ts = now.strftime("%Y-%m-%d %H:%M:%S")
    date_str = now.strftime("%Y-%m-%d")
    slot_ts = f"{date_str} {now.hour:02d}:00:00"

    try:
        snap = fetch_headcount()
        record_id = upsert_record(
            recorded_at=slot_ts,
            date_str=date_str,
            hour=now.hour,
            gym_count=snap.gym_count,
            gym_capacity=snap.gym_capacity,
            pool_count=snap.pool_count,
            pool_capacity=snap.pool_capacity,
            source=source,
            fetched_at=actual_ts,
        )
        STATE.record_success(actual_ts)
        return {
            "id": record_id,
            "recorded_at": slot_ts,
            "fetched_at": actual_ts,
            "date_str": date_str,
            "hour": now.hour,
            "gym_count": snap.gym_count,
            "gym_capacity": snap.gym_capacity,
            "pool_count": snap.pool_count,
            "pool_capacity": snap.pool_capacity,
            "source": source,
        }
    except Exception as exc:  # noqa: BLE001
        STATE.record_error(actual_ts, str(exc))
        raise


class SingleInstanceHTTPServer(ThreadingHTTPServer):
    """HTTP server that forbids port sharing on Windows."""

    allow_reuse_address = False


def is_port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(1.0)
        return sock.connect_ex((host, port)) == 0


def scheduler_loop(stop_event: threading.Event) -> None:
    """Background loop that checks wall-clock time every 30s so PC sleep never drifts timers."""
    print(f"[Scheduler] Thread started at {datetime.now():%Y-%m-%d %H:%M:%S}")
    try:
        while not stop_event.is_set():
            now = datetime.now()
            STATE.set_next_run(next_scheduled_datetime(now))

            if is_business_hour(now):
                today = now.strftime("%Y-%m-%d")
                # Wait until :00:05 at the start of an hour, or catch up immediately if waking mid-hour.
                past_trigger = now.minute > 0 or now.second >= 5
                if past_trigger and not has_record_for_hour(today, now.hour):
                    try:
                        rec = collect_once(source="scheduled")
                        print(
                            f"[Scheduler] {rec['fetched_at']} -> {rec['recorded_at']} | "
                            f"健身房 {rec['gym_count']}/{rec['gym_capacity']} | "
                            f"游泳池 {rec['pool_count']}/{rec['pool_capacity']}"
                        )
                    except Exception as exc:  # noqa: BLE001
                        print(f"[Scheduler] Fetch failed at {now:%Y-%m-%d %H:%M:%S}: {exc}")

            if stop_event.wait(timeout=30):
                break
    except Exception:  # noqa: BLE001
        print(f"[Scheduler] Unexpected crash at {datetime.now():%Y-%m-%d %H:%M:%S}:")
        traceback.print_exc()
    finally:
        print(f"[Scheduler] Thread exited at {datetime.now():%Y-%m-%d %H:%M:%S}")


class DashboardHandler(BaseHTTPRequestHandler):
    """HTTP request handler serving static UI and JSON API endpoints."""

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Keep console output clean; only log errors or scheduler events.
        return

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, content_type: str) -> None:
        if not path.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            self._send_file(STATIC_DIR / "index.html", "text/html; charset=utf-8")
            return

        if parsed.path == "/api/records":
            qs = parse_qs(parsed.query)
            start_date = qs.get("start_date", [None])[0]
            end_date = qs.get("end_date", [None])[0]
            try:
                limit = min(int(qs.get("limit", ["1000"])[0]), 5000)
            except ValueError:
                limit = 1000

            records = get_records(start_date=start_date, end_date=end_date, limit=limit)
            self._send_json(
                {
                    "records": records,
                    "available_dates": get_available_dates(),
                    "latest": get_latest_record(),
                }
            )
            return

        if parsed.path == "/api/status":
            now = datetime.now()
            self._send_json(
                {
                    "server_time": now.strftime("%Y-%m-%d %H:%M:%S"),
                    "target_url": TARGET_URL,
                    "business_hours": f"{OPEN_HOUR:02d}:00 - {CLOSE_HOUR:02d}:00",
                    "in_business_hours": is_business_hour(now),
                    "scheduler": STATE.snapshot(),
                    "latest": get_latest_record(),
                }
            )
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        if parsed.path == "/api/fetch-now":
            try:
                rec = collect_once(source="manual")
                self._send_json({"ok": True, "record": rec})
            except Exception as exc:  # noqa: BLE001
                self._send_json(
                    {"ok": False, "error": str(exc)},
                    status=HTTPStatus.BAD_GATEWAY,
                )
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Datong Sports Center zero-token hourly crowd monitor & web dashboard."
    )
    parser.add_argument("--host", default="127.0.0.1", help="HTTP bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="HTTP bind port (default: 8765)")
    parser.add_argument(
        "--once",
        action="store_true",
        help="Fetch once, save to SQLite, and exit (no web server).",
    )
    args = parser.parse_args()

    init_db()

    if args.once:
        rec = collect_once(source="cli")
        print(json.dumps(rec, ensure_ascii=False))
        return

    # Under pythonw.exe, stdout/stderr are None; redirect to a local log file.
    if sys.stdout is None or sys.stderr is None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        log_file = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log_file
        if sys.stderr is None:
            sys.stderr = log_file

    if is_port_in_use(args.host, args.port):
        print(f"監測程式已在執行中（{args.host}:{args.port}），略過重複啟動。")
        return

    try:
        server = SingleInstanceHTTPServer((args.host, args.port), DashboardHandler)
    except OSError as exc:
        print(f"無法啟動伺服器（{args.host}:{args.port} 可能已被佔用）：{exc}")
        return

    PID_PATH.write_text(str(os.getpid()), encoding="utf-8")

    stop_event = threading.Event()
    worker = threading.Thread(target=scheduler_loop, args=(stop_event,), daemon=True)
    worker.start()

    print(f"大同運動中心人流監測站已啟動：http://{args.host}:{args.port} (PID: {os.getpid()})")
    print(f"監測時段：每日 {OPEN_HOUR:02d}:00 ~ {CLOSE_HOUR:02d}:00（每小時整點自動抓取，零 Token 消耗）")
    print("按 Ctrl+C 可停止服務。")

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在停止服務...")
    finally:
        print(f"[Server] Stopping at {datetime.now():%Y-%m-%d %H:%M:%S} (PID: {os.getpid()})")
        stop_event.set()
        server.shutdown()
        server.server_close()
        PID_PATH.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
