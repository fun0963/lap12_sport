"""One hourly cycle for GitHub Actions.

1. During 06:00~22:00 (Taipei), fetch the headcount. If the website does not
   show the numbers (it sometimes serves a page without them), keep retrying
   every 10 minutes until HH:55 (stopping as soon as data is captured).
2. Upsert into docs/data.json, commit and push (rebuilding on latest main if
   the push races with another commit).
3. Sleep until the next hour (HH:00:30), max 5.5h, so the workflow can
   dispatch the next run.
Always exits 0 so the chain never breaks; failures are printed to the log.
"""

from __future__ import annotations

import subprocess
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))
sys.path.insert(0, str(ROOT_DIR / "scripts"))

from scraper import ParseError, fetch_headcount  # noqa: E402
from update_github_data import (  # noqa: E402
    CLOSE_HOUR,
    OPEN_HOUR,
    TAIPEI_TZ,
    load_existing_records,
    save_records,
    upsert_into_records,
)

RETRY_INTERVAL_SEC = 600
LAST_RETRY_MINUTE = 55


def now_tw() -> datetime:
    return datetime.now(TAIPEI_TZ)


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT_DIR, check=check, text=True, capture_output=True)


def commit_and_push(record: dict) -> bool:
    for attempt in range(1, 4):
        try:
            git("fetch", "origin", "main")
            git("reset", "--hard", "origin/main")
            records = upsert_into_records(load_existing_records(), record)
            save_records(records, updated_at=record["created_at"])
            git("add", "docs/data.json")
            if git("diff", "--cached", "--quiet", check=False).returncode == 0:
                print("No changes to commit.")
                return True
            git("commit", "-m", f"chore: update headcount data ({record['created_at'][:16]})")
            git("push", "origin", "HEAD:main")
            print(f"Pushed (attempt {attempt}). Total records: {len(records)}")
            return True
        except subprocess.CalledProcessError as exc:
            print(f"Git step failed (attempt {attempt}): {exc.stderr or exc}")
            time.sleep(5)
    return False


def collect_this_hour() -> None:
    start = now_tw()
    if not (OPEN_HOUR <= start.hour <= CLOSE_HOUR):
        print(f"{start:%Y-%m-%d %H:%M:%S} outside business hours; skip fetching.")
        return

    attempt = 0
    while True:
        attempt += 1
        now = now_tw()
        try:
            snap = fetch_headcount()
            record = {
                "recorded_at": f"{now:%Y-%m-%d} {now.hour:02d}:00:00",
                "date_str": f"{now:%Y-%m-%d}",
                "hour": now.hour,
                "gym_count": snap.gym_count,
                "gym_capacity": snap.gym_capacity,
                "pool_count": snap.pool_count,
                "pool_capacity": snap.pool_capacity,
                "source": "github-actions",
                "created_at": f"{now:%Y-%m-%d %H:%M:%S}",
            }
            print(
                f"[attempt {attempt}] {record['created_at']} -> {record['recorded_at']} | "
                f"健身房 {snap.gym_count}/{snap.gym_capacity} | 游泳池 {snap.pool_count}/{snap.pool_capacity}"
            )
            if not commit_and_push(record):
                print("::error::Failed to push data after retries.")
            return
        except ParseError as exc:
            print(f"::warning::[attempt {attempt}] {now:%H:%M:%S} {exc} :: {exc.snippet}")
        except Exception as exc:  # noqa: BLE001
            print(f"::warning::[attempt {attempt}] {now:%H:%M:%S} fetch error: {exc!r}")

        nxt = now_tw() + timedelta(seconds=RETRY_INTERVAL_SEC)
        if nxt.hour != start.hour or nxt.minute > LAST_RETRY_MINUTE:
            print(f"::error::Gave up for hour {start.hour:02d}:00 after {attempt} attempts.")
            return
        time.sleep(RETRY_INTERVAL_SEC)


def sleep_until_next_hour() -> None:
    now = now_tw()
    target = now.replace(minute=0, second=30, microsecond=0) + timedelta(hours=1)
    while not (OPEN_HOUR <= target.hour <= CLOSE_HOUR):
        target += timedelta(hours=1)
    wait = min((target - now).total_seconds(), 5.5 * 3600)
    print(f"Now {now:%Y-%m-%d %H:%M:%S}, next target {target:%Y-%m-%d %H:%M:%S}, sleeping {wait / 60:.1f} min")
    sys.stdout.flush()
    time.sleep(max(0.0, wait))


def main() -> None:
    try:
        collect_this_hour()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    sys.stdout.flush()
    if "--no-sleep" not in sys.argv:
        sleep_until_next_hour()


if __name__ == "__main__":
    main()
