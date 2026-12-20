import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from groq.resources.chat.completions import AsyncCompletions
from pydantic import ValidationError
from prob_agent.probe_agent.agent import ProbeGenerator


@pytest.mark.parametrize('count', [5, 4])
def test_probe_sends_json_without_tool_calls_and_validates(monkeypatch, count):
    monkeypatch.setenv('GROQ_API_KEY', 'test-placeholder')
    payload = {'questions': [dict(question=f'Why choice {i}?', target='tradeoff',
                                rationale='Clarify choice', evidence='API') for i in range(count)]}
    create = AsyncMock(return_value={
        'id': 'test', 'object': 'chat.completion', 'created': 0, 'model': 'test',
        'choices': [{'index': 0, 'finish_reason': 'stop',
                     'message': {'role': 'assistant', 'content': json.dumps(payload)}}],
    })
    monkeypatch.setattr(AsyncCompletions, 'create', create)
    generator = ProbeGenerator()
    if count == 5:
        result = asyncio.run(generator.generate('I use an API.'))
        assert len(result.questions) == 5
        assert asyncio.run(generator.generate('I use an API.')) == result
    else:
        with pytest.raises(ValidationError):
            asyncio.run(generator.generate('I use an API.'))
        assert not generator._memory_cache
    create.assert_awaited_once()
    request = create.call_args.kwargs
    assert request['response_format'] == {'type': 'json_object'}
    assert 'tools' not in request
    assert 'tool_choice' not in request
    assert '"minItems": 5' in request['messages'][0]['content']
