import asyncio
import sqlite3
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from simple_voice_interview import agent, diagrams, probe_context
from simple_voice_interview.config import config
from simple_voice_interview.db import init_dbs, get_all_questions
from prob_agent.probe_agent.agent import ProbeGenerator
from prob_agent.probe_agent.prompts import format_diagram
from prob_agent.probe_agent.schemas import DiagramContext, ProbeQuestions


ANALYSIS = {
    'is_valid_diagram': True, 'summary': 'An API writes to a relational database.',
    'detected_architecture_pattern': 'Client-server', 'is_hand_drawn': True,
    'unclear_elements': ['The replica label is unclear.'],
    'component_map': {
        'components': [
            {'id': 'api', 'name': 'Orders API', 'type': 'application_service'},
            {'id': 'db', 'name': 'Postgres', 'type': 'database_sql'},
        ],
        'connections': [{'source_id': 'api', 'target_id': 'db', 'protocol': 'SQL',
                         'description': 'writes orders', 'bidirectional': True}],
    },
}


@pytest.mark.parametrize('has_diagram', [True, False])
def test_real_interview_start_passes_saved_vision_through_graph_to_probe(tmp_path, monkeypatch, has_diagram):
    monkeypatch.setenv('VISION_DB_PATH', str(tmp_path / 'vision.db'))
    monkeypatch.setattr(config, 'QUESTIONS_DB_PATH', str(tmp_path / 'questions.db'))
    monkeypatch.setattr(config, 'TRANSCRIPTION_DB_PATH', str(tmp_path / 'transcript.db'))
    monkeypatch.setattr(agent, 'save_transcript_line', AsyncMock())
    monkeypatch.setattr(agent, 'speak_with_timeout', AsyncMock(return_value=True))
    loop = AsyncMock()
    monkeypatch.setattr(agent, 'run_question_loop', loop)
    questions = ProbeQuestions(questions=[dict(question=f'Question {i}?', target='tradeoff',
        rationale='Grounded probe', evidence='Orders API') for i in range(5)])
    invoke = AsyncMock(return_value={'structured_response': questions})
    monkeypatch.setattr(ProbeGenerator, '_build_agent', lambda self: SimpleNamespace(ainvoke=invoke))
    async def run():
        await init_dbs()
        # An unrelated room must never leak into the current interview.
        await diagrams.save_diagram('other-room', ANALYSIS)
        if has_diagram:
            await diagrams.save_diagram('room', ANALYSIS)
        state = agent.SimpleAgentState(session_id='session', room_name='room', candidate_identity='candidate')
        state.phase = 'opening'
        state.opening_transcript = 'I use a relational database for orders.'
        await agent.start_interview(state, SimpleNamespace(), SimpleNamespace())
        saved = await get_all_questions('session')
        assert len(saved) == 5
    asyncio.run(run())
    invoke.assert_awaited_once()
    loop.assert_awaited_once()
    prompt = invoke.call_args.args[0]['messages'][0]['content']
    assert 'I use a relational database for orders.' in prompt
    if has_diagram:
        assert 'Orders API [api] <-> Postgres [db]: SQL | writes orders' in prompt
        assert 'Client-server' in prompt
        assert 'The replica label is unclear.' in prompt
    else:
        assert 'No diagram provided' in prompt
        assert 'Postgres' not in prompt


@pytest.mark.parametrize('saved', [
    None,
    {'is_valid_diagram': False, 'summary': 'Not a diagram', 'invalid_reason': 'Photograph'},
    {'is_valid_diagram': True, 'summary': 'Malformed', 'component_map': {'components': 'wrong'}},
])
def test_missing_invalid_or_malformed_diagram_falls_back(monkeypatch, saved):
    monkeypatch.setattr(probe_context, 'get_diagram', AsyncMock(return_value=saved))
    assert asyncio.run(probe_context.load_probe_diagram('room')) is None


@pytest.mark.parametrize('failure', [sqlite3.OperationalError('locked'), TimeoutError()])
def test_failed_read_falls_back(monkeypatch, failure):
    monkeypatch.setattr(probe_context, 'get_diagram', AsyncMock(side_effect=failure))
    assert asyncio.run(probe_context.load_probe_diagram('room')) is None


def test_unknown_connection_reference_rejected(monkeypatch):
    analysis = deepcopy(ANALYSIS)
    analysis['component_map']['connections'][0]['target_id'] = 'invented'
    monkeypatch.setattr(probe_context, 'get_diagram', AsyncMock(return_value=analysis))
    assert asyncio.run(probe_context.load_probe_diagram('room')) is None


def test_formatter_keeps_legacy_connection_keys():
    diagram = DiagramContext(is_valid_diagram=True, component_map={
        'connections': [{'source': 'API', 'target': 'Cache', 'label': 'reads'}]})
    assert 'API -> Cache: reads' in format_diagram(diagram)
