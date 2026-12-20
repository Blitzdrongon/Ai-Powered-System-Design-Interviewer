"""Build evaluator agent input from databases.

Reads ONLY from the databases, using the existing get_interview_record.
No data is passed from the live agent process.
"""

import os
from typing import Any

from .db import get_interview_record, get_all_questions, get_transcript
from .diagrams import get_diagram


async def build_evaluator_input(session_id: str) -> dict[str, Any]:
    """Build evaluator agent input from databases.

    Args:
        session_id: The interview session ID.

    Returns:
        Dict with keys:
        - transcript: list of turn dicts {"speaker": "Interviewer"|"Candidate", "text": str}
        - vision_analysis: saved structured diagram analysis, or None
        - question_and_context: {"question": str, "role": str, "expected_concepts": list}
    """
    record = await get_interview_record(session_id)
    
    session = record.get("session")
    questions = record.get("questions", [])
    transcript_rows = record.get("transcript", [])
    
    # Build transcript turns
    turns = _build_transcript_turns(transcript_rows)
    
    # Build question_and_context from questions (text only, no rationale/evidence/target)
    question_and_context = _build_question_and_context(questions)
    
    return {
        "transcript": turns,
        "vision_analysis": await get_diagram(session.room_name) if session else None,
        "question_and_context": question_and_context,
    }


def _build_transcript_turns(transcript_rows: list) -> list[dict[str, str]]:
    """Convert transcript rows to turn format for evaluator.
    
    Rules:
    - Merge consecutive explanation rows into single "Candidate" turn
    - Skip system rows
    - Keep greeting, questions, answers, closing
    - Unanswered answers -> "Candidate: (no answer)"
    """
    turns = []
    pending_explanation = []
    
    for row in transcript_rows:
        speaker = row.speaker
        kind = row.kind
        text = row.text
        question_index = row.question_index
        
        if kind == "system":
            # Skip system messages (filler, etc.)
            continue
        
        if kind == "explanation":
            # Accumulate explanation parts
            pending_explanation.append(text)
            continue
        
        # Flush any pending explanation before other kinds
        if pending_explanation:
            merged_text = " ".join(pending_explanation)
            turns.append({"speaker": "Candidate", "text": merged_text})
            pending_explanation = []
        
        if kind == "greeting":
            turns.append({"speaker": "Interviewer", "text": text})
        elif kind == "question":
            turns.append({"speaker": "Interviewer", "text": text})
        elif kind == "answer":
            if text.strip() == "(no answer)":
                turns.append({"speaker": "Candidate", "text": "(no answer)"})
            else:
                turns.append({"speaker": "Candidate", "text": text})
        elif kind == "closing":
            turns.append({"speaker": "Interviewer", "text": text})
        # Skip unknown kinds
    
    # Flush any remaining explanation at the end
    if pending_explanation:
        merged_text = " ".join(pending_explanation)
        turns.append({"speaker": "Candidate", "text": merged_text})
    
    return turns


def _build_question_and_context(questions: list) -> dict[str, Any]:
    """Build question_and_context from questions list.
    
    Uses question texts only, never rationale/evidence/target.
    """
    if not questions:
        return {
            "question": "",
            "role": "Software Engineer",
            "expected_concepts": [],
        }
    
    # Use the first question's text as the primary question
    # (All questions are related to the same design problem)
    question_texts = [q.text for q in questions if q.text]
    
    return {
        "question": " | ".join(question_texts),
        "role": "Software Engineer",
        "expected_concepts": [],
    }


# Allow calling from different working directory (absolute DB paths handled by config)
if __name__ == "__main__":
    import asyncio
    import sys
    
    async def test():
        if len(sys.argv) > 1:
            session_id = sys.argv[1]
            result = await build_evaluator_input(session_id)
            import json
            print(json.dumps(result, indent=2))
        else:
            print("Usage: python evaluation_input.py <session_id>")
    
    asyncio.run(test())
