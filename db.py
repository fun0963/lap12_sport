"""Database helper for storing and querying sports center headcount records."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

DB_PATH = Path(__file__).resolve().parent / "data" / "crowd.db"


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS headcount_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                recorded_at TEXT NOT NULL,
                date_str TEXT NOT NULL,
                hour INTEGER NOT NULL,
                gym_count INTEGER NOT NULL,
                gym_capacity INTEGER NOT NULL,
                pool_count INTEGER NOT NULL,
                pool_capacity INTEGER NOT NULL,
                source TEXT NOT NULL DEFAULT 'scheduled',
                created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
            )
            """
        )
        conn.execute(
            """
            CREATE UNIQUE INDEX IF NOT EXISTS idx_headcount_unique_hour
            ON headcount_records (date_str, hour)
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_headcount_recorded_at
            ON headcount_records (recorded_at)
            """
        )
        conn.commit()


def upsert_record(
    recorded_at: str,
    date_str: str,
    hour: int,
    gym_count: int,
    gym_capacity: int,
    pool_count: int,
    pool_capacity: int,
    source: str = "scheduled",
    fetched_at: str | None = None,
    db_path: Path = DB_PATH,
) -> int:
    """Insert or overwrite the record for (date_str, hour), keeping the latest data."""
    actual_ts = fetched_at or recorded_at
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO headcount_records (
                recorded_at, date_str, hour,
                gym_count, gym_capacity,
                pool_count, pool_capacity,
                source, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(date_str, hour) DO UPDATE SET
                recorded_at = excluded.recorded_at,
                gym_count = excluded.gym_count,
                gym_capacity = excluded.gym_capacity,
                pool_count = excluded.pool_count,
                pool_capacity = excluded.pool_capacity,
                source = excluded.source,
                created_at = excluded.created_at
            """,
            (
                recorded_at,
                date_str,
                hour,
                gym_count,
                gym_capacity,
                pool_count,
                pool_capacity,
                source,
                actual_ts,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id FROM headcount_records WHERE date_str = ? AND hour = ?",
            (date_str, hour),
        ).fetchone()
        return int(row["id"]) if row else int(cur.lastrowid)


def insert_record(
    recorded_at: str,
    date_str: str,
    hour: int,
    gym_count: int,
    gym_capacity: int,
    pool_count: int,
    pool_capacity: int,
    source: str = "scheduled",
    db_path: Path = DB_PATH,
) -> int:
    with get_connection(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO headcount_records (
                recorded_at, date_str, hour,
                gym_count, gym_capacity,
                pool_count, pool_capacity,
                source
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                recorded_at,
                date_str,
                hour,
                gym_count,
                gym_capacity,
                pool_count,
                pool_capacity,
                source,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def get_records(
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 500,
    db_path: Path = DB_PATH,
) -> list[dict[str, Any]]:
    query = """
        SELECT id, recorded_at, date_str, hour,
               gym_count, gym_capacity,
               pool_count, pool_capacity,
               source, created_at
        FROM headcount_records
        WHERE 1=1
    """
    params: list[Any] = []
    if start_date:
        query += " AND date_str >= ?"
        params.append(start_date)
    if end_date:
        query += " AND date_str <= ?"
        params.append(end_date)
    query += " ORDER BY recorded_at ASC LIMIT ?"
    params.append(limit)

    with get_connection(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]


def get_latest_record(db_path: Path = DB_PATH) -> dict[str, Any] | None:
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT id, recorded_at, date_str, hour,
                   gym_count, gym_capacity,
                   pool_count, pool_capacity,
                   source, created_at
            FROM headcount_records
            ORDER BY recorded_at DESC, id DESC
            LIMIT 1
            """
        ).fetchone()
        return dict(row) if row else None


def has_record_for_hour(date_str: str, hour: int, db_path: Path = DB_PATH) -> bool:
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT 1 FROM headcount_records
            WHERE date_str = ? AND hour = ?
            LIMIT 1
            """,
            (date_str, hour),
        ).fetchone()
        return row is not None


def has_scheduled_record(date_str: str, hour: int, db_path: Path = DB_PATH) -> bool:
    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT 1 FROM headcount_records
            WHERE date_str = ? AND hour = ? AND source = 'scheduled'
            LIMIT 1
            """,
            (date_str, hour),
        ).fetchone()
        return row is not None


def get_available_dates(db_path: Path = DB_PATH) -> list[str]:
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT DISTINCT date_str FROM headcount_records ORDER BY date_str DESC"
        ).fetchall()
        return [str(row["date_str"]) for row in rows]
