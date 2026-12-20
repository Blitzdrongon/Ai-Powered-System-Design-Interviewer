from __future__ import annotations

import asyncio
from collections import deque
from typing import Protocol, Optional

from .schemas import DiagramContext, ProbeQuestion, ProbeQuestions


class QuestionGenerator(Protocol):
    """Protocol for question generators (allows fake generators in tests)."""

    async def generate(
        self, transcript: str, diagram: Optional[DiagramContext]
    ) -> ProbeQuestions: ...


class QuestionPublisher(Protocol):
    """Protocol for publishing questions (allows ConsoleQuestionPublisher or future LiveKit publisher)."""

    async def publish(self, text: str, index: int, total: int) -> None: ...


class ProbeSession:
    """
    Manages a probe session: generates all 5 questions once, then releases them one at a time.
    """

    def __init__(
        self,
        generator: QuestionGenerator,
        publisher: QuestionPublisher,
    ) -> None:
        self._generator = generator
        self._publisher = publisher
        self._queue: deque[ProbeQuestion] = deque()
        self._started = False

    async def start(
        self, transcript: str, diagram: Optional[DiagramContext] = None
    ) -> None:
        """Generate all 5 questions and fill the internal queue."""
        if self._started:
            return
        questions_result = await self._generator.generate(transcript, diagram)
        self._queue = deque(questions_result.questions)
        self._started = True

    async def ask_next(self) -> Optional[ProbeQuestion]:
        """Pop the next question, publish it, and return it. Returns None when empty."""
        if not self._queue:
            return None

        question = self._queue.popleft()
        index = 5 - len(self._queue)
        total = 5
        await self._publisher.publish(question.question, index, total)
        return question

    @property
    def remaining(self) -> int:
        """Number of questions remaining in the queue."""
        return len(self._queue)