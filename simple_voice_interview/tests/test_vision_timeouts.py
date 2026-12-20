import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from vision_agent import agent
from simple_voice_interview.evaluation_api import app


@pytest.fixture(autouse=True)
def mock_vision_credentials(monkeypatch):
    # Key selection runs before the mocked model is called, even on a fresh clone.
    monkeypatch.setenv("GEMINI_API_KEYS", "vision-test-key")


@pytest.fixture
def model(monkeypatch):
    model = SimpleNamespace(ainvoke=AsyncMock(return_value=SimpleNamespace(
        content='{"is_valid_diagram": false, "summary": "Not a diagram", "invalid_reason": "Not a diagram"}')))
    monkeypatch.setattr(agent, '_build_llm', lambda *args: model)
    monkeypatch.setattr(agent, 'load_and_validate_image', lambda _: (b'image', 'image/png'))
    monkeypatch.setattr(agent.settings, 'retry_initial_delay', 0)
    monkeypatch.setattr(agent.settings, 'max_retries', 1)
    return model


def test_transient_failure_retries_then_succeeds(model):
    model.ainvoke.side_effect = [RuntimeError('503 UNAVAILABLE'), model.ainvoke.return_value]
    assert not asyncio.run(agent.analyze_async(b'image')).is_valid_diagram
    assert model.ainvoke.await_count == 2
    assert model.ainvoke.call_args.kwargs['automatic_function_calling'] == {'disable': True}


def test_total_timeout_cancels_inflight_request(model, monkeypatch):
    cancelled = []
    async def slow(*args, **kwargs):
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.append(True)
    model.ainvoke.side_effect = slow
    monkeypatch.setattr(agent.settings, 'total_timeout_s', 0.02)
    with pytest.raises(TimeoutError):
        asyncio.run(agent.analyze_async(b'image'))
    assert cancelled == [True]
    assert model.ainvoke.await_count == 1


def test_request_timeout_retries_only_within_attempt_limit(model, monkeypatch):
    async def slow(*args, **kwargs):
        await asyncio.sleep(10)
    model.ainvoke.side_effect = slow
    monkeypatch.setattr(agent.settings, 'request_timeout_s', 0.01)
    with pytest.raises(agent.VisionAgentAPIError):
        asyncio.run(agent.analyze_async(b'image'))
    assert model.ainvoke.await_count == 2


def test_model_configuration_disables_nested_retries(monkeypatch):
    captured = {}
    monkeypatch.setattr(agent, 'ChatGoogleGenerativeAI', lambda **kw: captured.update(kw))
    agent._build_llm()
    assert captured['max_retries'] == 1
    assert captured['timeout'] > 0
    assert captured['temperature'] is None
    assert captured['top_p'] is None


def test_upload_timeout_returns_actionable_504(monkeypatch):
    monkeypatch.setattr(agent, 'analyze_async', AsyncMock(side_effect=TimeoutError()))
    with TestClient(app) as client:
        response = client.post('/diagrams/test-room', files={'file': ('diagram.png', b'image', 'image/png')})
    assert response.status_code == 504
    assert 'Retry or remove the image' in response.json()['detail']


def test_upload_preserves_provider_unavailable_status(monkeypatch):
    from google.genai.errors import ServerError
    provider = ServerError(503, {'error': {'message': 'busy'}})
    wrapped = agent.VisionAgentAPIError('provider unavailable')
    wrapped.__cause__ = provider
    monkeypatch.setattr(agent, 'analyze_async', AsyncMock(side_effect=wrapped))
    with TestClient(app) as client:
        response = client.post('/diagrams/test-room', files={'file': ('diagram.png', b'image', 'image/png')})
    assert response.status_code == 503
    assert response.headers['retry-after'] == '30'
    assert 'temporarily unavailable' in response.json()['detail']


def test_sdk_request_has_no_afc_or_sampling_warning(monkeypatch):
    import warnings
    from langchain_core.messages import HumanMessage
    monkeypatch.setattr(agent.settings, 'google_api_key', 'test-placeholder')
    monkeypatch.setattr(agent.settings, 'vision_model', 'gemini-3.6-flash')
    with warnings.catch_warnings(record=True) as caught:
        llm = agent._build_llm()
        request = llm._prepare_request([HumanMessage(content='test')],
                                      automatic_function_calling={'disable': True})
    assert not any('fixed sampling' in str(w.message) for w in caught)
    assert request['config'].automatic_function_calling.disable is True
    assert request['config'].http_options.retry_options.attempts == 1
