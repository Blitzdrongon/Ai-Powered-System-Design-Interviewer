import asyncio
import importlib
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

from simple_voice_interview import evaluation_api as api


def test_validation_logs_locations_without_response_content(caplog):
    schema = importlib.import_module("evaluator agent.report_schema")
    try:
        schema.CategoryScore(category="technical_accuracy", score=None,
                             evidence=["PRIVATE TRANSCRIPT"], explanation="SECRET", limitations=None)
    except Exception as exc:
        with caplog.at_level(logging.INFO, logger="evaluation-api"):
            api.diagnostics.log_failure("report_validation", exc)
    assert "technical_accuracy: a null score needs a limitations explanation" in caplog.text
    assert "PRIVATE TRANSCRIPT" not in caplog.text
    assert "SECRET" not in caplog.text


def test_provider_errors_do_not_log_keys_or_prompts(caplog):
    with caplog.at_level(logging.INFO, logger="evaluation-api"):
        api.diagnostics.log_failure("model_request", RuntimeError("key=SECRET prompt=PRIVATE"))
    assert "reason=RuntimeError" in caplog.text
    assert "SECRET" not in caplog.text
    assert "PRIVATE" not in caplog.text


def test_stage_logs_include_session_in_worker_thread(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("EVALUATIONS_DB_PATH", str(tmp_path / "reports.db"))
    monkeypatch.setattr(api, "get_interview_record", AsyncMock(return_value={
        "transcript": [SimpleNamespace(kind="answer", text="PRIVATE")]}))
    report = api.Report(category_scores=[], strengths=[], weaknesses=[],
                        improvement_recommendations=[], study_plan=[], overall_score=None)
    async def generate(session):
        def worker():
            with api.diagnostics.stage("test_worker"):
                assert api.diagnostics.session_id.get() == "test-session"
        await asyncio.to_thread(worker)
        return report
    monkeypatch.setattr(api, "_generate", generate)
    with caplog.at_level(logging.INFO, logger="evaluation-api"):
        asyncio.run(api._evaluate("test-session", "room"))
    assert "stage=save_report status=end outcome=success" in caplog.text
    assert "stage=evaluation status=done" in caplog.text
    assert "elapsed_s=" in caplog.text
    assert "PRIVATE" not in caplog.text
    assert api.diagnostics.session_id.get() == "standalone"
