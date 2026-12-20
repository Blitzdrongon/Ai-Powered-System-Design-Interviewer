"""Persist structured vision results by room, before the voice session starts."""
import asyncio
import json
import os
import sqlite3
from pathlib import Path
from .config import config


def database_path() -> Path:
    path = Path(os.getenv("VISION_DB_PATH", "data/vision_analysis.db"))
    return path if path.is_absolute() else Path(__file__).resolve().parent.parent / path


def _connect():
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""CREATE TABLE IF NOT EXISTS diagram_analysis (
        room_name TEXT PRIMARY KEY, analysis_json TEXT NOT NULL,
        created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
    conn.commit()
    return conn


def init_vision_db() -> None:
    _connect().close()


def _legacy_analysis(room_name: str):
    # Keep analyses saved by the previous upload implementation available.
    path = Path(config.TRANSCRIPTION_DB_PATH)
    if not path.exists():
        return None
    conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='diagram_analysis'").fetchone():
            return None
        row = conn.execute("SELECT analysis_json FROM diagram_analysis WHERE room_name=?", (room_name,)).fetchone()
        return json.loads(row[0]) if row else None
    finally:
        conn.close()


def _access(room_name: str, analysis: dict | None = None):
    conn = _connect()
    try:
        if analysis is not None:
            conn.execute("INSERT INTO diagram_analysis(room_name,analysis_json) VALUES(?,?) ON CONFLICT(room_name) DO UPDATE SET analysis_json=excluded.analysis_json, created_at=CURRENT_TIMESTAMP",
                         (room_name, json.dumps(analysis)))
            conn.commit()
        row = conn.execute("SELECT analysis_json FROM diagram_analysis WHERE room_name=?", (room_name,)).fetchone()
        return json.loads(row[0]) if row else _legacy_analysis(room_name)
    finally:
        conn.close()


async def save_diagram(room_name: str, analysis: dict) -> None:
    await asyncio.to_thread(_access, room_name, analysis)


async def get_diagram(room_name: str) -> dict | None:
    return await asyncio.to_thread(_access, room_name)
