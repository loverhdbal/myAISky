"""SQLite 날씨 로그 저장소"""
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "weather_logs.db"


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with closing(_connect()) as conn, conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS weather_logs(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                temperature REAL NOT NULL,
                condition TEXT NOT NULL,
                timestamp TEXT NOT NULL)"""
        )


def insert_log(temperature: float, condition: str) -> int:
    ts = datetime.now().isoformat(timespec="seconds")
    with closing(_connect()) as conn, conn:
        cur = conn.execute(
            "INSERT INTO weather_logs(temperature, condition, timestamp) VALUES (?, ?, ?)",
            (temperature, condition, ts),
        )
        return cur.lastrowid


def get_logs(limit: int = 50) -> list[dict]:
    with closing(_connect()) as conn:
        rows = conn.execute(
            "SELECT id, temperature, condition, timestamp FROM weather_logs ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]
