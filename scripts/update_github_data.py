"""Update docs/data.json with the latest Datong Sports Center headcount (for GitHub Actions)."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scraper import TARGET_URL, fetch_headcount  # noqa: E402

TAIPEI_TZ = timezone(timedelta(hours=8))
DATA_JSON_PATH = ROOT_DIR / "docs" / "data.json"
SQLITE_DB_PATH = ROOT_DIR / "data" / "crowd.db"
OPEN_HOUR = 6
CLOSE_HOUR = 22
RETENTION_DAYS = 28


def load_existing_records(path: Path = DATA_JSON_PATH) -> list[dict]:
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return list(payload.get("records", []))
    except (json.JSONDecodeError, OSError):
        return []


def prune_old_records(
    records: list[dict],
    retention_days: int = RETENTION_DAYS,
    ref_date: datetime | None = None,
) -> list[dict]:
    """Keep only records within the last `retention_days` days (4 weeks)."""
    now = ref_date or datetime.now(TAIPEI_TZ)
    cutoff_date = (now.date() - timedelta(days=retention_days)).strftime("%Y-%m-%d")
    return [rec for rec in records if str(rec.get("date_str", "")) >= cutoff_date]


def upsert_into_records(records: list[dict], new_record: dict) -> list[dict]:
    """Keep at most one record per (date_str, hour) within the last 4 weeks."""
    by_slot: dict[tuple[str, int], dict] = {}
    for rec in records:
        key = (str(rec["date_str"]), int(rec["hour"]))
        by_slot[key] = rec

    new_key = (str(new_record["date_str"]), int(new_record["hour"]))
    by_slot[new_key] = new_record

    sorted_records = sorted(by_slot.values(), key=lambda r: (r["date_str"], int(r["hour"])))
    return prune_old_records(sorted_records)


def save_records(records: list[dict], updated_at: str, path: Path = DATA_JSON_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    pruned = prune_old_records(records)
    payload = {
        "updated_at": updated_at,
        "target_url": TARGET_URL,
        "records": pruned,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def export_sqlite_to_json(db_path: Path = SQLITE_DB_PATH, json_path: Path = DATA_JSON_PATH) -> int:
    """Seed/merge records from local SQLite database into docs/data.json."""
    if not db_path.is_file():
        print(f"SQLite DB not found: {db_path}")
        return 0

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """
        SELECT recorded_at, date_str, hour,
               gym_count, gym_capacity,
               pool_count, pool_capacity,
               source, created_at
        FROM headcount_records
        ORDER BY date_str ASC, hour ASC
        """
    ).fetchall()
    conn.close()

    records = load_existing_records(json_path)
    for row in rows:
        records = upsert_into_records(
            records,
            {
                "recorded_at": row["recorded_at"],
                "date_str": row["date_str"],
                "hour": int(row["hour"]),
                "gym_count": int(row["gym_count"]),
                "gym_capacity": int(row["gym_capacity"]),
                "pool_count": int(row["pool_count"]),
                "pool_capacity": int(row["pool_capacity"]),
                "source": row["source"],
                "created_at": row["created_at"],
            },
        )

    now_str = datetime.now(TAIPEI_TZ).strftime("%Y-%m-%d %H:%M:%S")
    save_records(records, updated_at=now_str, path=json_path)
    return len(records)


def main() -> None:
    parser = argparse.ArgumentParser(description="Update docs/data.json for GitHub Pages.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Fetch even outside 06:00~22:00 Taipei time.",
    )
    parser.add_argument(
        "--export-db",
        action="store_true",
        help="Export/merge existing local SQLite records into docs/data.json and exit.",
    )
    args = parser.parse_args()

    if args.export_db:
        total = export_sqlite_to_json()
        print(f"Exported {total} records to {DATA_JSON_PATH}")
        return

    now = datetime.now(TAIPEI_TZ)
    if not args.force and not (OPEN_HOUR <= now.hour <= CLOSE_HOUR):
        print(f"Outside business hours ({now:%Y-%m-%d %H:%M:%S} UTC+8); skipping.")
        return

    snap = fetch_headcount()
    date_str = now.strftime("%Y-%m-%d")
    slot_ts = f"{date_str} {now.hour:02d}:00:00"
    actual_ts = now.strftime("%Y-%m-%d %H:%M:%S")

    new_record = {
        "recorded_at": slot_ts,
        "date_str": date_str,
        "hour": now.hour,
        "gym_count": snap.gym_count,
        "gym_capacity": snap.gym_capacity,
        "pool_count": snap.pool_count,
        "pool_capacity": snap.pool_capacity,
        "source": "github-actions",
        "created_at": actual_ts,
    }

    records = upsert_into_records(load_existing_records(), new_record)
    save_records(records, updated_at=actual_ts)
    print(
        f"[GitHub Actions] {actual_ts} -> {slot_ts} | "
        f"健身房 {snap.gym_count}/{snap.gym_capacity} | "
        f"游泳池 {snap.pool_count}/{snap.pool_capacity} | "
        f"Total: {len(records)}"
    )


if __name__ == "__main__":
    main()
