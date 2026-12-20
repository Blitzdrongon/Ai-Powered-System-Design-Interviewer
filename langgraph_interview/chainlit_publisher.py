"""Chainlit publisher for probe questions - displays questions in Chainlit UI."""

from __future__ import annotations

import chainlit as cl
from prob_agent.probe_agent.session import QuestionPublisher


class ChainlitQuestionPublisher:
    """
    Publishes questions via Chainlit UI.
    
    Implements QuestionPublisher protocol for use with ProbeSession.
    """
    
    def __init__(self, session_id: str = "default") -> None:
        self._session_id = session_id
    
    async def publish(self, text: str, index: int, total: int) -> None:
        """
        Publish question to Chainlit UI.
        
        Called from ProbeSession.ask_next() for each question.
        """
        message_content = f"**Question {index}/{total}:**\n\n{text}"
        
        # Send as a Chainlit message
        await cl.Message(content=message_content).send()
        
        # Also store in user session for potential UI state
        cl.user_session.set(f"current_question_{self._session_id}", {
            "text": text,
            "index": index,
            "total": total,
        })


class ConsoleQuestionPublisher:
    """Fallback publisher for testing without Chainlit."""
    
    def __init__(self, topic: str = "interview.question") -> None:
        self.topic = topic
    
    async def publish(self, text: str, index: int, total: int) -> None:
        import json
        payload = {
            "type": "question",
            "index": index,
            "total": total,
            "text": text,
        }
        print(f"[{self.topic}] {json.dumps(payload, ensure_ascii=False)}")