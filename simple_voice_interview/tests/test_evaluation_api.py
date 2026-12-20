"""HTTP contract for the report page; no Groq or LiveKit calls."""
import asyncio

from fastapi.testclient import TestClient

from simple_voice_interview import evaluation_api
from simple_voice_interview.config import config
from simple_voice_interview.db import create_session, init_dbs, save_transcript, update_session_status


def test_evaluation_routes_resolve_room_from_record(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "QUESTIONS_DB_PATH", str(tmp_path / "questions.db"))
    monkeypatch.setattr(config, "TRANSCRIPTION_DB_PATH", str(tmp_path / "transcription.db"))
    monkeypatch.setenv("EVALUATIONS_DB_PATH", str(tmp_path / "evaluations.db"))
    asyncio.run(init_dbs())
    asyncio.run(create_session("session-1", "interview-room"))
    asyncio.run(save_transcript("session-1", "candidate", "answer", "I chose a relational database", 1))
    scheduled = []
    monkeypatch.setattr(evaluation_api, "_schedule", lambda *args: scheduled.append(args))

    with TestClient(evaluation_api.app) as client:
        assert client.get("/evaluation/interview-room").json()["status"] == "interview_in_progress"
        asyncio.run(update_session_status("session-1", "completed"))
        assert client.get("/evaluation/interview-room").json()["status"] == "running"
        assert scheduled == [("session-1", "interview-room")]
        assert client.get("/evaluation/interview-room").json()["status"] == "running"
        assert len(scheduled) == 1
        start = client.post("/evaluate", json={"session_id": "session-1"})
        assert start.status_code == 200
        assert start.json() == {"status": "running", "room_name": "interview-room"}
        result = client.get("/evaluation/interview-room")
        assert result.status_code == 200
        assert result.json()["status"] == "running"
        assert result.json()["room_name"] == "interview-room"
        assert client.post("/evaluate", json={"session_id": "missing"}).status_code == 404
