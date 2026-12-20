"""LiveKit publisher for probe questions - sends to data channel AND triggers TTS."""

from __future__ import annotations

import json
import logging
from typing import Optional

from livekit import agents
from livekit.agents import AgentSession

from prob_agent.probe_agent.session import QuestionPublisher

logger = logging.getLogger(__name__)

QUESTION_TOPIC = "interview.question"


class LiveKitQuestionPublisher:
    """
    Publishes questions via LiveKit:
    1. Data channel (for frontend display)
    2. TTS via session.generate_reply() (for voice output)
    """
    
    def __init__(
        self,
        session: AgentSession,
        room: agents.JobContext,
        topic: str = QUESTION_TOPIC,
    ) -> None:
        self._session = session
        self._room = room
        self._topic = topic
    
    def _build_payload(self, text: str, index: int, total: int) -> bytes:
        """Build JSON payload for data channel."""
        payload = {
            "type": "question",
            "index": index,
            "total": total,
            "text": text,
        }
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")
    
    async def publish(self, text: str, index: int, total: int) -> None:
        """
        Publish question via data channel AND speak via TTS.
        
        This is called from ProbeSession.ask_next() for each question.
        """
        # 1. Send via data channel for frontend display
        payload = self._build_payload(text, index, total)
        try:
            await self._room.room.local_participant.publish_data(
                payload,
                reliable=True,
                topic=self._topic,
            )
            logger.info(f"[LiveKit] Published question {index}/{total} to data channel")
        except Exception as e:
            logger.warning(f"[LiveKit] Failed to publish to data channel: {e}")
        
        # 2. Speak via TTS using the agent session
        try:
            # Use generate_reply with instructions to speak the question
            await self._session.generate_reply(
                instructions=f"Ask the candidate this interview question naturally: {text}"
            )
            logger.info(f"[LiveKit] TTS completed for question {index}/{total}")
        except Exception as e:
            logger.error(f"[LiveKit] TTS failed for question {index}/{total}: {e}")
            raise


class ConsoleQuestionPublisher:
    """Fallback publisher for testing without LiveKit."""
    
    def __init__(self, topic: str = QUESTION_TOPIC) -> None:
        self.topic = topic
    
    async def publish(self, text: str, index: int, total: int) -> None:
        payload = {
            "type": "question",
            "index": index,
            "total": total,
            "text": text,
        }
        print(f"[{self.topic}] {json.dumps(payload, ensure_ascii=False)}")