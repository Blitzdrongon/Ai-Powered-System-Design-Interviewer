"""HTTP evaluator for completed voice interviews. Run from the project root on port 8082."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import sqlite3
import time
from importlib import import_module
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, File, UploadFile, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from .config import config
from .db import get_interview_record
from .evaluation_input import build_evaluator_input
from .diagrams import save_diagram

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
logger = logging.getLogger("evaluation-api")
diagnostics = import_module("evaluator agent.diagnostics")
diagnostics.configure_logging()
logger.info("stage=startup pipeline=single_structured_response pid=%s model_timeout_s=%s total_timeout_s=%s",
            os.getpid(), os.getenv("EVAL_MODEL_TIMEOUT_S", "120"), os.getenv("EVAL_TIMEOUT_S", "180"))
app = FastAPI(title="Interview Evaluation")
app.add_middleware(CORSMiddleware, allow_origin_regex=r"^http://(localhost|127\.0\.0\.1):\d+$", allow_methods=["GET", "POST"], allow_headers=["*"])
_tasks: set[asyncio.Task] = set()
_recovery_lock = asyncio.Lock()
DIMENSIONS = ("technical_accuracy", "problem_solving", "communication", "diagram_reasoning", "question_relevance")


@app.post("/diagrams/{room_name}")
async def upload_diagram(room_name: str, file: UploadFile = File(...)) -> dict:
    if file.content_type not in {"image/jpeg", "image/png", "image/webp", "image/gif", "image/tiff", "image/bmp"}:
        raise HTTPException(415, "Upload a supported image file")
    raw = await file.read(15 * 1024 * 1024 + 1)
    await file.close()
    if not raw or len(raw) > 15 * 1024 * 1024:
        raise HTTPException(413, "Image must be nonempty and at most 15 MB")
    log_context = diagnostics.session_id.set(room_name)
    try:
        from vision_agent.agent import analyze_async
        from vision_agent.errors import InvalidImageError
        logger.info("[Vision] stage=upload room=%s bytes=%d", room_name, len(raw))
        try:
            analysis = await analyze_async(raw)
        except InvalidImageError as exc:
            raise HTTPException(422, "The image could not be read. Choose a valid diagram image.") from exc
        result = analysis.model_dump(mode="json")
        await save_diagram(room_name, result)
        logger.info("[Vision] stage=saved room=%s valid=%s", room_name, result.get("is_valid_diagram"))
        return {"room_name": room_name, "analysis": result}
    except HTTPException:
        raise
    except TimeoutError as exc:
        logger.error("[Vision] stage=timeout room=%s reason=analysis_deadline_exceeded", room_name)
        raise HTTPException(504, "Diagram analysis timed out. Retry or remove the image to continue without it.") from exc
    except Exception as exc:
        logger.error("[Vision] analysis failed room=%s reason=%s", room_name, diagnostics.error_details(exc))
        cause = exc
        seen = set()
        while cause is not None and id(cause) not in seen:
            seen.add(id(cause))
            if getattr(cause, "code", None) == 503 or getattr(cause, "status_code", None) == 503:
                raise HTTPException(
                    503,
                    "The Vision provider is temporarily unavailable. Retry later or remove the image to continue without it.",
                    headers={"Retry-After": "30"},
                ) from exc
            cause = cause.__cause__ or cause.__context__
        raise HTTPException(502, "Diagram analysis failed. Retry or remove the image to continue without it.") from exc
    finally:
        diagnostics.session_id.reset(log_context)


class EvaluateRequest(BaseModel):
    session_id: str


class Dimension(BaseModel):
    category: str
    score: float | None = Field(default=None, ge=0, le=10)
    evidence: list[str] = Field(default_factory=list)
    explanation: str
    limitations: str | None = None


class StudyItem(BaseModel):
    topic: str
    why_it_matters: str
    actions: list[str]


class Report(BaseModel):
    category_scores: list[Dimension]
    strengths: list[str]
    weaknesses: list[str]
    improvement_recommendations: list[str]
    study_plan: list[StudyItem]
    overall_score: float | None = Field(default=None, ge=0, le=10)
    limitations: list[str] = Field(default_factory=list)
    unsupported_evidence: list[dict[str, str]] = Field(default_factory=list)
    categories_meta: dict[str, dict] = Field(default_factory=dict)


def _db_path() -> Path:
    return Path(os.getenv("EVALUATIONS_DB_PATH", "./data/evaluations.db"))


def _connect() -> sqlite3.Connection:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("""CREATE TABLE IF NOT EXISTS evaluations (
        session_id TEXT PRIMARY KEY, room_name TEXT NOT NULL, status TEXT NOT NULL,
        report_json TEXT, error TEXT, updated_at TEXT NOT NULL)""")
    return conn


def _read_by_room(room_name: str) -> dict | None:
    with _connect() as conn:
        row = conn.execute("SELECT * FROM evaluations WHERE room_name=? ORDER BY updated_at DESC LIMIT 1", (room_name,)).fetchone()
    return dict(row) if row else None


def _session_by_room(room_name: str) -> dict | None:
    path = Path(config.TRANSCRIPTION_DB_PATH)
    if not path.exists():
        return None
    with sqlite3.connect(path, timeout=5) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT id, status FROM sessions WHERE room_name=? ORDER BY started_at DESC LIMIT 1", (room_name,)).fetchone()
    return dict(row) if row else None


def _write(session_id: str, room_name: str, status: str, report: Report | None = None, error: str | None = None) -> None:
    now = datetime.now(timezone.utc).isoformat()
    with _connect() as conn:
        conn.execute("""INSERT INTO evaluations(session_id,room_name,status,report_json,error,updated_at)
            VALUES(?,?,?,?,?,?) ON CONFLICT(session_id) DO UPDATE SET
            status=excluded.status, report_json=excluded.report_json,
            error=excluded.error, updated_at=excluded.updated_at""",
            (session_id, room_name, status, report.model_dump_json() if report else None, error, now))


async def _generate(session_id: str) -> Report:
    from importlib import import_module
    with diagnostics.stage("load_evaluator_input"):
        inputs = await build_evaluator_input(session_id)
    # Import by package name: never shadow the repository's main.py in sys.modules.
    def run():
        pipeline = import_module("evaluator agent.pipeline")
        return pipeline.run_evaluation(**inputs)
    timeout = float(os.getenv("EVAL_TIMEOUT_S", "180"))
    try:
        response = await asyncio.wait_for(asyncio.to_thread(run), timeout=timeout)
    except TimeoutError as exc:
        raise RuntimeError(
            f"Evaluation exceeded {timeout:g} seconds. Your interview is saved. "
            "Retry evaluation; if it repeats, check Gemini availability and the configured model."
        ) from exc
    with diagnostics.stage("api_report_validation"):
        report = Report.model_validate(response)
        if set(item.category for item in report.category_scores) != set(DIMENSIONS):
            raise ValueError("Evaluator returned incomplete dimensions")
    return report


async def _evaluate(session_id: str, room_name: str) -> None:
    token = diagnostics.session_id.set(session_id)
    started = time.monotonic()
    logger.info("stage=evaluation status=start")
    try:
        with diagnostics.stage("load_interview"):
            record = await get_interview_record(session_id)
        answers = [row for row in record["transcript"] if row.kind == "answer" and row.text.strip() != "(no answer)"]
        logger.info("stage=load_interview transcript_rows=%d answer_rows=%d", len(record["transcript"]), len(answers))
        if not answers:
            await asyncio.to_thread(_write, session_id, room_name, "insufficient_data")
            logger.warning("stage=evaluation status=insufficient_data reason=no_recorded_answers")
            return
        report = await _generate(session_id)
        with diagnostics.stage("save_report"):
            await asyncio.to_thread(_write, session_id, room_name, "done", report)
        logger.info("stage=evaluation status=done")
    except Exception as exc:
        diagnostics.log_failure("evaluation", exc)
        # Our own timeout message is safe; provider exceptions may contain raw input.
        message = (str(exc) if isinstance(exc, RuntimeError) and isinstance(exc.__cause__, TimeoutError)
                   else diagnostics.error_details(exc))
        with diagnostics.stage("save_failure"):
            await asyncio.to_thread(_write, session_id, room_name, "failed", error=message)
    finally:
        logger.info("stage=evaluation status=end elapsed_s=%.3f", time.monotonic() - started)
        diagnostics.session_id.reset(token)


def _schedule(session_id: str, room_name: str) -> None:
    task = asyncio.create_task(_evaluate(session_id, room_name))
    _tasks.add(task)
    def done(completed: asyncio.Task) -> None:
        _tasks.discard(completed)
        if not completed.cancelled() and completed.exception():
            diagnostics.log_failure("background_task", completed.exception())
    task.add_done_callback(done)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/evaluate")
async def evaluate(request: EvaluateRequest) -> dict:
    record = await get_interview_record(request.session_id)
    session = record["session"]
    if session is None:
        raise HTTPException(status_code=404, detail="Interview session not found")
    existing = await asyncio.to_thread(_read_by_room, session.room_name)
    if existing and existing["session_id"] == request.session_id:
        return {"status": existing["status"], "room_name": session.room_name}
    await asyncio.to_thread(_write, request.session_id, session.room_name, "running")
    _schedule(request.session_id, session.room_name)
    return {"status": "running", "room_name": session.room_name}


@app.get("/interviews")
async def interviews(
    q: str = Query(default="", max_length=200),
    status: Literal["all", "done", "failed", "running", "pending", "insufficient_data", "interview_in_progress"] = "all",
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=12, ge=1, le=100),
) -> dict:
    from .history import list_history
    return await asyncio.to_thread(list_history, config.TRANSCRIPTION_DB_PATH, _db_path(),
                                   query=q, status=status, offset=offset, limit=limit)


@app.get("/evaluation/{room_name}")
async def evaluation(room_name: str) -> dict:
    row = await asyncio.to_thread(_read_by_room, room_name)
    if row is None:
        async with _recovery_lock:
            row = await asyncio.to_thread(_read_by_room, room_name)
            if row is None:
                session = await asyncio.to_thread(_session_by_room, room_name)
                if session is None:
                    raise HTTPException(status_code=404, detail="Interview room not found")
                if session["status"] == "in_progress":
                    return {"status": "interview_in_progress", "report": None, "room_name": room_name,
                            "updated_at": datetime.now(timezone.utc).isoformat()}
                await asyncio.to_thread(_write, session["id"], room_name, "running")
                _schedule(session["id"], room_name)
                row = await asyncio.to_thread(_read_by_room, room_name)
    return {"status": row["status"], "report": json.loads(row["report_json"]) if row["report_json"] else None,
            "room_name": room_name, "updated_at": row["updated_at"], "error": row["error"]}


@app.post("/retry/{room_name}")
async def retry(room_name: str) -> dict:
    async with _recovery_lock:
        row = await asyncio.to_thread(_read_by_room, room_name)
        if row is None:
            raise HTTPException(status_code=404, detail="Evaluation not found")
        if row["status"] == "running":
            return {"status": "running", "room_name": room_name}
        await asyncio.to_thread(_write, row["session_id"], room_name, "running")
        _schedule(row["session_id"], room_name)
    return {"status": "running", "room_name": room_name}
