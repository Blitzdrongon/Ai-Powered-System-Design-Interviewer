import asyncio
import importlib
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from google.genai.errors import ClientError
import gemini_keys as pool


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    monkeypatch.setenv('GEMINI_API_KEYS', 'test-a,test-b,test-c,test-a')
    monkeypatch.setattr(pool, '_keys', ())
    monkeypatch.setattr(pool, '_cursor', 0)
    monkeypatch.setattr(pool, '_cooldowns', {})


def test_round_robin_thread_safe():
    with ThreadPoolExecutor(max_workers=8) as workers:
        selected = list(workers.map(lambda _: pool.next_key(), range(90)))
    assert all(selected.count(key) == 30 for key in pool.configured_keys())


def test_quota_cooldown_and_recovery(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(pool.time, 'monotonic', lambda: now[0])
    for _ in range(3):
        pool.mark_quota_exhausted(pool.next_key())
    with pytest.raises(RuntimeError, match='cooling down'):
        pool.next_key()
    now[0] += 61
    assert pool.next_key() == 'test-a'


def test_legacy_key(monkeypatch):
    monkeypatch.delenv('GEMINI_API_KEYS')
    monkeypatch.delenv('GOOGLE_API_KEYS', raising=False)
    monkeypatch.setenv('GOOGLE_API_KEY', 'legacy')
    assert pool.next_key() == pool.next_key() == 'legacy'


def test_vision_then_evaluation_share_rotation_and_quota_failover(monkeypatch):
    from vision_agent import agent as vision
    evaluator = importlib.import_module('evaluator agent.main')
    schema = importlib.import_module('evaluator agent.report_schema')
    report = schema.EvaluationReport(
        category_scores=[dict(category=c, score=8, evidence=['cache'], explanation='Supported')
                         for c in schema.CATEGORY_NAMES],
        strengths=[], weaknesses=[], improvement_recommendations=[], study_plan=[], limitations=[])
    used = []
    def vision_model(key):
        used.append(('vision', key))
        return SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(
            content='{"is_valid_diagram": false, "summary": "No diagram"}')))
    monkeypatch.setattr(vision, '_build_llm', vision_model)
    monkeypatch.setattr(vision, 'load_and_validate_image', lambda _: (b'image', 'image/png'))
    asyncio.run(vision.analyze_async(b'image'))
    def model(**kwargs):
        key = kwargs['google_api_key']
        used.append(('eval', key))
        def invoke(*args, **kw):
            if key == 'test-b':
                raise ClientError(429, {'error': {'message': 'quota'}})
            return report
        return SimpleNamespace(with_structured_output=lambda *a, **k: SimpleNamespace(invoke=invoke))
    monkeypatch.setattr(evaluator, 'ChatGoogleGenerativeAI', model)
    evaluator.evaluate({'interview_transcript': 'cache'}, evaluator.load_json_file(evaluator.CONFIG_PATH))
    assert used == [('vision', 'test-a'), ('eval', 'test-b'), ('eval', 'test-c')]
    assert pool.next_key() == 'test-a'
    assert pool.next_key() == 'test-c'


def test_all_pool_keys_are_redacted():
    evaluator = importlib.import_module('evaluator agent.main')
    assert evaluator.hide_secrets('test-a test-b test-c') == '[HIDDEN] [HIDDEN] [HIDDEN]'


def test_vision_quota_rotates_to_next_key(monkeypatch):
    from vision_agent import agent as vision
    used = []
    def model(key):
        used.append(key)
        invoke = AsyncMock(return_value=SimpleNamespace(
            content='{"is_valid_diagram": false, "summary": "No diagram"}'))
        if key == 'test-a':
            invoke.side_effect = ClientError(429, {'error': {'message': 'quota'}})
        return SimpleNamespace(ainvoke=invoke)
    monkeypatch.setattr(vision, '_build_llm', model)
    monkeypatch.setattr(vision, 'load_and_validate_image', lambda _: (b'image', 'image/png'))
    monkeypatch.setattr(vision.settings, 'retry_initial_delay', 0)
    monkeypatch.setattr(vision.settings, 'max_retries', 2)
    asyncio.run(vision.analyze_async(b'image'))
    assert used == ['test-a', 'test-b']
