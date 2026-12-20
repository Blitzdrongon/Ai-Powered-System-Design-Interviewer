import asyncio
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient
from simple_voice_interview import diagrams, evaluation_input
from simple_voice_interview.config import config
from simple_voice_interview.evaluation_api import app


def test_upload_saved_and_loaded_for_evaluator(tmp_path, monkeypatch):
    monkeypatch.setenv("VISION_DB_PATH", str(tmp_path / "vision_analysis.db"))
    monkeypatch.setattr(config, "TRANSCRIPTION_DB_PATH", str(tmp_path / "transcript.db"))
    analysis = {"is_valid_diagram": True, "summary": "A database behind an API", "component_map": {"components": [], "connections": []}}
    analyze = AsyncMock(return_value=SimpleNamespace(model_dump=lambda **_: analysis))
    monkeypatch.setitem(sys.modules, "vision_agent.agent", SimpleNamespace(analyze_async=analyze))
    monkeypatch.setitem(sys.modules, "vision_agent.errors", SimpleNamespace(InvalidImageError=ValueError))
    with TestClient(app) as client:
        response = client.post("/diagrams/room-one", files={"file": ("design.png", b"fake-image", "image/png")})
        assert response.status_code == 200
        assert response.json()["analysis"] == analysis
    analyze.assert_awaited_once_with(b"fake-image")
    monkeypatch.setattr(evaluation_input, "get_interview_record", AsyncMock(return_value={
        "session": SimpleNamespace(room_name="room-one"), "questions": [], "transcript": []}))
    assert asyncio.run(evaluation_input.build_evaluator_input("session-one"))["vision_analysis"] == analysis
    assert asyncio.run(diagrams.get_diagram("different-room")) is None


def test_upload_rejects_non_image():
    with TestClient(app) as client:
        response = client.post("/diagrams/room-one", files={"file": ("text.txt", b"text", "text/plain")})
        assert response.status_code == 415
