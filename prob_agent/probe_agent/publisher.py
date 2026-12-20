from __future__ import annotations

import json
from typing import Protocol

from .session import QuestionPublisher


QUESTION_TOPIC = "interview.question"


def build_payload(text: str, index: int, total: int) -> bytes:
    """Build the JSON payload for a question (UTF-8 encoded)."""
    payload = {
        "type": "question",
        "index": index,
        "total": total,
        "text": text,
    }
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


class ConsoleQuestionPublisher:
    """
    Publisher that prints the exact payload that will later go over the LiveKit data channel.
    """

    def __init__(self, topic: str = QUESTION_TOPIC) -> None:
        self.topic = topic

    async def publish(self, text: str, index: int, total: int) -> None:
        payload = build_payload(text, index, total)
        print(f"[{self.topic}] {payload.decode('utf-8')}")