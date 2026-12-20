from __future__ import annotations

import asyncio
from collections import deque
from typing import Optional
from unittest.mock import AsyncMock

import pytest

from probe_agent.schemas import (
    ComponentMap,
    DiagramContext,
    ProbeQuestion,
    ProbeQuestions,
    QuestionTarget,
)
from probe_agent.prompts import format_diagram
from probe_agent.publisher import build_payload, ConsoleQuestionPublisher
from probe_agent.session import ProbeSession, QuestionGenerator, QuestionPublisher


class FakeGenerator:
    """Fake generator that returns a fixed set of questions for testing."""

    def __init__(self, questions: Optional[ProbeQuestions] = None):
        self._questions = questions or self._default_questions()

    @staticmethod
    def _default_questions() -> ProbeQuestions:
        return ProbeQuestions(
            questions=[
                ProbeQuestion(
                    question="How do you handle hash collisions with MD5?",
                    target="gap",
                    rationale="Candidate uses MD5 hash without collision handling",
                    evidence="transcript: 'hash of the original URL — we use MD5 and take the first 8 characters'",
                ),
                ProbeQuestion(
                    question="What happens when the single Postgres instance fails?",
                    target="failure_mode",
                    rationale="Single Postgres is a SPOF",
                    evidence="diagram: single PostgreSQL node",
                ),
                ProbeQuestion(
                    question="How does the unlabeled arrow between Redis and Postgres work?",
                    target="contradiction",
                    rationale="Diagram shows unlabeled connection",
                    evidence="diagram: unclear_elements includes 'unlabeled arrow between Redis and Postgres'",
                ),
                ProbeQuestion(
                    question="What's your write throughput estimate for the API tier?",
                    target="scale",
                    rationale="Candidate says 'add more API servers' but DB is single node",
                    evidence="transcript: 'scales easily — we can just add more API servers'",
                ),
                ProbeQuestion(
                    question="Why choose Postgres over a distributed database for hundred million URLs?",
                    target="tradeoff",
                    rationale="Candidate says 'Postgres because it's reliable' without trade-off analysis",
                    evidence="transcript: 'Postgres because it's reliable'",
                ),
            ]
        )

    async def generate(
        self, transcript: str, diagram: Optional[DiagramContext]
    ) -> ProbeQuestions:
        return self._questions


class RecordingPublisher:
    """Publisher that records all published questions for verification."""

    def __init__(self):
        self.published: list[tuple[str, int, int]] = []

    async def publish(self, text: str, index: int, total: int) -> None:
        self.published.append((text, index, total))


@pytest.mark.asyncio
async def test_session_publishes_one_per_ask_next():
    """Test that nothing is published after start(), and each ask_next() publishes exactly one."""
    generator = FakeGenerator()
    publisher = RecordingPublisher()
    session = ProbeSession(generator, publisher)

    transcript = "test transcript"
    diagram = None

    # Nothing published after start
    await session.start(transcript, diagram)
    assert publisher.published == []

    # First ask_next publishes one
    q1 = await session.ask_next()
    assert q1 is not None
    assert len(publisher.published) == 1
    text, index, total = publisher.published[0]
    assert index == 1
    assert total == 5
    assert text == q1.question

    # Second ask_next publishes second
    q2 = await session.ask_next()
    assert q2 is not None
    assert len(publisher.published) == 2
    text, index, total = publisher.published[1]
    assert index == 2
    assert total == 5

    # Exhaust all 5
    for i in range(3, 6):
        q = await session.ask_next()
        assert q is not None
        assert len(publisher.published) == i
        text, index, total = publisher.published[i - 1]
        assert index == i
        assert total == 5

    # After 5, ask_next returns None
    q6 = await session.ask_next()
    assert q6 is None
    assert len(publisher.published) == 5


@pytest.mark.asyncio
async def test_probe_questions_rejects_four_questions():
    """ProbeQuestions should reject lists with fewer than 5 questions."""
    with pytest.raises(Exception):  # Pydantic validation error
        ProbeQuestions(
            questions=[
                ProbeQuestion(
                    question="Q1", target="gap", rationale="r", evidence="e"
                ),
                ProbeQuestion(
                    question="Q2", target="gap", rationale="r", evidence="e"
                ),
                ProbeQuestion(
                    question="Q3", target="gap", rationale="r", evidence="e"
                ),
                ProbeQuestion(
                    question="Q4", target="gap", rationale="r", evidence="e"
                ),
            ]
        )


@pytest.mark.asyncio
async def test_probe_questions_rejects_six_questions():
    """ProbeQuestions should reject lists with more than 5 questions."""
    with pytest.raises(Exception):
        ProbeQuestions(
            questions=[
                ProbeQuestion(
                    question="Q1", target="gap", rationale="r", evidence="e"
                ),
                ProbeQuestion(
                    question="Q2", target="gap", rationale="r", evidence="e"
                ),
                ProbeQuestion(
                    question="Q3", target="gap", rationale="r", evidence="e"
                ),
                ProbeQuestion(
                    question="Q4", target="gap", rationale="r", evidence="e"
                ),
                ProbeQuestion(
                    question="Q5", target="gap", rationale="r", evidence="e"
                ),
                ProbeQuestion(
                    question="Q6", target="gap", rationale="r", evidence="e"
                ),
            ]
        )


def test_build_payload_exact_shape():
    """build_payload should return the exact JSON shape."""
    payload_bytes = build_payload("Test question", 3, 5)
    payload = payload_bytes.decode("utf-8")
    import json

    data = json.loads(payload)
    assert data == {
        "type": "question",
        "index": 3,
        "total": 5,
        "text": "Test question",
    }


def test_format_diagram_invalid_contains_transcript_only():
    """format_diagram on invalid diagram should mention transcript only and not component_map."""
    diagram = DiagramContext(
        is_valid_diagram=False,
        invalid_reason="Not a system design diagram",
        component_map=ComponentMap(),
    )
    result = format_diagram(diagram)
    assert "is_valid_diagram: false" in result
    assert "transcript only" in result.lower()
    assert "component_map" not in result.lower()


def test_format_diagram_valid_contains_components():
    """format_diagram on valid diagram should contain component names."""
    diagram = DiagramContext(
        is_valid_diagram=True,
        summary="Test architecture",
        detected_architecture_pattern="test-pattern",
        component_map=ComponentMap(
            components=[{"name": "API Server", "type": "service", "description": "Handles requests"}],
            connections=[],
        ),
        is_hand_drawn=False,
        unclear_elements=[],
    )
    result = format_diagram(diagram)
    assert "is_valid_diagram: true" in result
    assert "API Server" in result
    assert "test-pattern" in result


def test_format_diagram_none_returns_transcript_only():
    """format_diagram with None should return transcript-only message."""
    result = format_diagram(None)
    assert "transcript only" in result.lower()


if __name__ == "__main__":
    pytest.main([__file__, "-v"])