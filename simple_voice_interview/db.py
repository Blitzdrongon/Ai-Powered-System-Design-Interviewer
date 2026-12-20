"""Small async SQLite persistence layer for the one-shot interview pipeline."""
from __future__ import annotations
import asyncio, logging, os, sqlite3, uuid
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from .config import config

logger = logging.getLogger("simple-voice-agent")

def _now() -> str: return datetime.now(timezone.utc).isoformat()

@contextmanager
def connect_db(path: str | Path) -> Iterator[sqlite3.Connection]:
    """Commit or roll back each operation, then release the SQLite file handle."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    # The connection's own context manager ends the transaction but leaves it open.
    with closing(sqlite3.connect(path, timeout=5)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA busy_timeout=5000")
        yield conn

def _init_questions(path: str) -> None:
    with connect_db(path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""CREATE TABLE IF NOT EXISTS questions (
          id TEXT PRIMARY KEY, session_id TEXT NOT NULL, question_index INTEGER NOT NULL,
          text TEXT NOT NULL, target TEXT, rationale TEXT, evidence TEXT, source TEXT NOT NULL,
          asked_at TEXT, created_at TEXT NOT NULL, UNIQUE(session_id, question_index));
          CREATE INDEX IF NOT EXISTS idx_questions_session ON questions(session_id);""")

def _init_transcription(path: str) -> None:
    with connect_db(path) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript("""CREATE TABLE IF NOT EXISTS sessions (
          id TEXT PRIMARY KEY, room_name TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'in_progress',
          started_at TEXT NOT NULL, ended_at TEXT, created_at TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS transcript (
          id TEXT PRIMARY KEY, session_id TEXT NOT NULL, seq INTEGER NOT NULL,
          speaker TEXT NOT NULL, kind TEXT NOT NULL, question_index INTEGER,
          text TEXT NOT NULL, created_at TEXT NOT NULL, UNIQUE(session_id, seq));
          CREATE INDEX IF NOT EXISTS idx_transcript_session ON transcript(session_id);
          CREATE INDEX IF NOT EXISTS idx_transcript_session_seq ON transcript(session_id, seq);""")

@dataclass(slots=True)
class QuestionRow:
    id: str; session_id: str; question_index: int; text: str; target: Optional[str]
    rationale: Optional[str]; evidence: Optional[str]; source: str; asked_at: Optional[str]; created_at: str
@dataclass(slots=True)
class SessionRow:
    id: str; room_name: str; status: str; started_at: str; ended_at: Optional[str]; created_at: str
@dataclass(slots=True)
class TranscriptRow:
    id: str; session_id: str; seq: int; speaker: str; kind: str
    question_index: Optional[int]; text: str; created_at: str

async def init_questions_db() -> None: _init_questions(config.QUESTIONS_DB_PATH)
async def init_transcription_db() -> None: _init_transcription(config.TRANSCRIPTION_DB_PATH)
async def init_dbs() -> None:
    _init_questions(config.QUESTIONS_DB_PATH)
    _init_transcription(config.TRANSCRIPTION_DB_PATH)
async def close_dbs() -> None: return None

def _save_question(session_id, index, text, target, rationale, evidence, source):
    qid, now = str(uuid.uuid4()), _now()
    with connect_db(config.QUESTIONS_DB_PATH) as conn:
        conn.execute("""INSERT INTO questions
          (id,session_id,question_index,text,target,rationale,evidence,source,asked_at,created_at)
          VALUES (?,?,?,?,?,?,?,?,NULL,?) ON CONFLICT(session_id,question_index) DO UPDATE SET
          text=excluded.text,target=excluded.target,rationale=excluded.rationale,
          evidence=excluded.evidence,source=excluded.source""",
          (qid, session_id, index, text, target, rationale, evidence, source, now))
    return qid
async def save_question(session_id: str, question_index: int, text: str, target=None, rationale=None, evidence=None, source="probe"):
    return _save_question(session_id, question_index, text, target, rationale, evidence, source)

def _question(session_id, index):
    with connect_db(config.QUESTIONS_DB_PATH) as conn: row = conn.execute("SELECT * FROM questions WHERE session_id=? AND question_index=?", (session_id,index)).fetchone()
    return QuestionRow(**dict(row)) if row else None
async def get_question(session_id: str, question_index: int): return _question(session_id, question_index)
def _questions(session_id):
    with connect_db(config.QUESTIONS_DB_PATH) as conn: rows = conn.execute("SELECT * FROM questions WHERE session_id=? ORDER BY question_index", (session_id,)).fetchall()
    return [QuestionRow(**dict(row)) for row in rows]
async def get_all_questions(session_id: str): return _questions(session_id)

async def create_session(session_id: str, room_name: str) -> None:
    now = _now()
    def write():
        with connect_db(config.TRANSCRIPTION_DB_PATH) as conn: conn.execute("INSERT INTO sessions(id,room_name,status,started_at,created_at) VALUES(?,?,?,?,?)", (session_id,room_name,"in_progress",now,now))
    write()
async def update_session_status(session_id: str, status: str) -> None:
    def write():
        with connect_db(config.TRANSCRIPTION_DB_PATH) as conn:
            conn.execute("UPDATE sessions SET status=?, ended_at=? WHERE id=?", (status, _now(), session_id) if status in ("completed","abandoned") else (status, None, session_id))
    write()
async def get_session(session_id: str):
    def read():
        with connect_db(config.TRANSCRIPTION_DB_PATH) as conn: row=conn.execute("SELECT * FROM sessions WHERE id=?",(session_id,)).fetchone()
        return SessionRow(**dict(row)) if row else None
    return read()

def _save_transcript(session_id, speaker, kind, text, question_index):
    tid, now = str(uuid.uuid4()), _now()
    with connect_db(config.TRANSCRIPTION_DB_PATH) as conn:
        seq=int(conn.execute("SELECT COALESCE(MAX(seq),0)+1 AS n FROM transcript WHERE session_id=?",(session_id,)).fetchone()["n"])
        conn.execute("INSERT INTO transcript(id,session_id,seq,speaker,kind,question_index,text,created_at) VALUES(?,?,?,?,?,?,?,?)",(tid,session_id,seq,speaker,kind,question_index,text,now))
    return seq
async def save_transcript(session_id: str, speaker: str, kind: str, text: str, question_index=None): return _save_transcript(session_id,speaker,kind,text,question_index)
async def get_transcript(session_id: str):
    def read():
        with connect_db(config.TRANSCRIPTION_DB_PATH) as conn: rows=conn.execute("SELECT * FROM transcript WHERE session_id=? ORDER BY seq",(session_id,)).fetchall()
        return [TranscriptRow(**dict(row)) for row in rows]
    return read()
async def get_interview_record(session_id: str) -> dict[str,Any]:
    session, questions, transcript = await asyncio.gather(get_session(session_id),get_all_questions(session_id),get_transcript(session_id))
    return {"session":session,"questions":questions,"transcript":transcript,"status":session.status if session else "unknown"}
async def request_evaluation(session_id: str) -> None:
    import httpx
    eval_url=os.getenv("EVAL_API_URL","http://localhost:8082")
    async with httpx.AsyncClient(timeout=30) as client:
        response=await client.post(f"{eval_url}/evaluate",json={"session_id":session_id}); response.raise_for_status()
