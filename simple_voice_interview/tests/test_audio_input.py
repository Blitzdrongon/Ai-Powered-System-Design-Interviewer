import asyncio
import logging
from types import SimpleNamespace

from simple_voice_interview.agent import monitor_audio_input


def test_audio_monitor_preserves_frames_and_logs_signal(caplog):
    frames = [SimpleNamespace(data=[0, -100, 200]), SimpleNamespace(data=[400, -200])]
    async def source():
        for frame in frames:
            yield frame
    async def run():
        return [frame async for frame in monitor_audio_input(source(), 'audio-test')]
    with caplog.at_level(logging.INFO):
        result = asyncio.run(run())
    assert len(result) == 2
    assert all(actual is expected for actual, expected in zip(result, frames))
    assert 'input_frames=1 peak=200 session=audio-test' in caplog.text
