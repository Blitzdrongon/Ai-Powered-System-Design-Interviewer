"""Run the real entrypoint with local fakes; no LiveKit/model network requests."""
import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from simple_voice_interview import agent


@pytest.mark.parametrize('failure,reason', [
    (RuntimeError('room disconnected while waiting for participant'), 'room_disconnected_before_candidate'),
    (RuntimeError('room is not connected'), 'room_disconnected_before_candidate'),
    (asyncio.TimeoutError(), 'candidate_timeout'),
])
def test_join_failure_shuts_down_entrypoint(monkeypatch, caplog, failure, reason):
    init = AsyncMock()
    close = AsyncMock()
    create = AsyncMock()
    monkeypatch.setattr(agent, 'init_dbs', init)
    monkeypatch.setattr(agent, 'close_dbs', close)
    monkeypatch.setattr(agent, 'create_session', create)
    ctx = SimpleNamespace(room=SimpleNamespace(name='cancelled-room'), connect=AsyncMock(),
                          wait_for_participant=AsyncMock(side_effect=failure), shutdown=Mock())
    with caplog.at_level(logging.INFO):
        asyncio.run(agent.simple_voice_agent_session(ctx))
    ctx.connect.assert_awaited_once()
    ctx.shutdown.assert_called_once_with(reason=reason)
    close.assert_awaited_once()
    create.assert_not_awaited()
    assert 'session=cancelled-room-' in caplog.text


def test_unrelated_runtime_errors_are_not_suppressed(monkeypatch):
    monkeypatch.setattr(agent, 'init_dbs', AsyncMock())
    ctx = SimpleNamespace(room=SimpleNamespace(name='room'), connect=AsyncMock(),
                          wait_for_participant=AsyncMock(side_effect=RuntimeError('unexpected bug')), shutdown=Mock())
    with pytest.raises(RuntimeError, match='unexpected bug'):
        asyncio.run(agent.simple_voice_agent_session(ctx))
    ctx.shutdown.assert_not_called()
