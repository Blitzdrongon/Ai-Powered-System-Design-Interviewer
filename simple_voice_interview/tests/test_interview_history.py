import asyncio
import sqlite3
from contextlib import closing

from fastapi.testclient import TestClient
from simple_voice_interview import evaluation_api as api
from simple_voice_interview.config import config
from simple_voice_interview.db import create_session, init_dbs, update_session_status


def test_history_includes_sessions_filters_pages_and_never_schedules(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'QUESTIONS_DB_PATH', str(tmp_path / 'questions.db'))
    monkeypatch.setattr(config, 'TRANSCRIPTION_DB_PATH', str(tmp_path / 'transcription.db'))
    monkeypatch.setenv('EVALUATIONS_DB_PATH', str(tmp_path / 'evaluations.db'))
    asyncio.run(init_dbs())
    for index in range(4):
        asyncio.run(create_session(f's{index}', f'room-{index}'))
    asyncio.run(update_session_status('s1', 'completed'))
    api._write('s2', 'room-2', 'failed', error='PRIVATE ERROR')
    api._write('s3', 'room-3', 'done', api.Report(category_scores=[], strengths=['PRIVATE'],
        weaknesses=[], improvement_recommendations=[], study_plan=[], overall_score=0))
    with closing(sqlite3.connect(config.TRANSCRIPTION_DB_PATH)) as conn, conn:
        for index in range(4):
            conn.execute('UPDATE sessions SET started_at=? WHERE id=?', (f'2026-11-{20+index}T10:00:00+00:00', f's{index}'))
    def no_schedule(*args):
        raise AssertionError('History must not start model work')
    monkeypatch.setattr(api, '_schedule', no_schedule)
    with TestClient(api.app) as client:
        result = client.get('/interviews?limit=2').json()
        assert result['total'] == 4
        assert [row['room_name'] for row in result['items']] == ['room-3', 'room-2']
        assert result['items'][0]['overall_score'] == 0
        assert 'PRIVATE' not in str(result)
        assert [r['status'] for r in client.get('/interviews?offset=2').json()['items']] == ['pending', 'interview_in_progress']
        assert client.get('/interviews?q=ROOM-2&status=failed').json()['total'] == 1
        assert client.get('/interviews?q=missing').json()['items'] == []
        assert client.get('/interviews?offset=-1').status_code == 422
        assert client.get('/interviews?limit=101').status_code == 422
        assert client.get('/interviews?status=invalid').status_code == 422


def test_empty_history_does_not_create_databases(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'TRANSCRIPTION_DB_PATH', str(tmp_path / 'transcription.db'))
    monkeypatch.setenv('EVALUATIONS_DB_PATH', str(tmp_path / 'evaluations.db'))
    with TestClient(api.app) as client:
        assert client.get('/interviews').json()['total'] == 0
    assert not (tmp_path / 'transcription.db').exists()
    assert not (tmp_path / 'evaluations.db').exists()


def test_report_without_session_and_malformed_report(tmp_path, monkeypatch):
    monkeypatch.setattr(config, 'TRANSCRIPTION_DB_PATH', str(tmp_path / 'missing.db'))
    monkeypatch.setenv('EVALUATIONS_DB_PATH', str(tmp_path / 'evaluations.db'))
    api._write('orphan', 'saved-room', 'done')
    with closing(sqlite3.connect(tmp_path / 'evaluations.db')) as conn, conn:
        conn.execute("UPDATE evaluations SET report_json='invalid json'")
    with TestClient(api.app) as client:
        row = client.get('/interviews').json()['items'][0]
        assert row['room_name'] == 'saved-room'
        assert row['overall_score'] is None
        assert row['started_at'] is None
