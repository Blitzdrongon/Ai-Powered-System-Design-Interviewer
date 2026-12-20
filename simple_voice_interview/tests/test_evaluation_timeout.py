import asyncio
import importlib
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

from simple_voice_interview import evaluation_api as api


def test_timeout_persists_actionable_error(monkeypatch, tmp_path):
    pipeline = importlib.import_module("evaluator agent.pipeline")
    monkeypatch.setenv("EVAL_TIMEOUT_S", "0.01")
    monkeypatch.setenv("EVALUATIONS_DB_PATH", str(tmp_path / "reports.db"))
    monkeypatch.setattr(api, "build_evaluator_input", AsyncMock(return_value={}))
    monkeypatch.setattr(api, "get_interview_record", AsyncMock(return_value={
        "transcript": [SimpleNamespace(kind="answer", text="Use a cache.")]}))
    monkeypatch.setattr(pipeline, "run_evaluation", lambda **kwargs: time.sleep(0.05))
    asyncio.run(api._evaluate("session", "room"))
    row = api._read_by_room("room")
    assert row["status"] == "failed"
    assert "exceeded 0.01 seconds" in row["error"]
    assert "interview is saved" in row["error"]


def test_retry_does_not_duplicate_running_evaluation(monkeypatch, tmp_path):
    monkeypatch.setenv("EVALUATIONS_DB_PATH", str(tmp_path / "reports.db"))
    api._write("session", "room", "failed", error="Timeout")
    scheduled = []
    monkeypatch.setattr(api, "_schedule", lambda *args: scheduled.append(args))
    async def run():
        await api.retry("room")
        await api.retry("room")
    asyncio.run(run())
    assert scheduled == [("session", "room")]
