"""LangGraph state schema for the interview workflow."""

from __future__ import annotations

from typing import Optional, TypedDict, Annotated, List
from langgraph.graph import add_messages
from langchain_core.messages import BaseMessage

from vision_agent.schemas import DiagramAnalysis
from prob_agent.probe_agent.schemas import DiagramContext, ProbeQuestion
from prob_agent.probe_agent.session import ProbeSession


class InterviewState(TypedDict):
    """
    State for the complete interview LangGraph workflow.
    
    Flow:
    1. Voice input (STT) -> transcript
    2. Vision analysis (if image) -> diagram_analysis -> diagram_context
    3. Probe agent generates 5 questions
    4. Interrupt per question -> TTS -> user response -> next question
    5. Loop until 5 questions OR quit signal
    """
    
    # Input from LiveKit
    transcript: str                           # Current user transcript from STT
    image: Optional[bytes]                    # Optional diagram image bytes
    
    # Vision Agent output
    diagram_analysis: Optional[DiagramAnalysis]  # Full vision output
    diagram_context: Optional[DiagramContext]    # Converted for Probe Agent
    
    # Probe Agent state
    probe_session: Optional[ProbeSession]        # Active probe session
    current_question: Optional[ProbeQuestion]    # Question being asked
    questions_asked: int                         # Count of questions asked (0-5)
    user_response: Optional[str]                 # User's answer to current question
    
    # Conversation history for context
    messages: Annotated[List[BaseMessage], add_messages]
    
    # Control flow
    is_complete: bool                          # All 5 questions asked
    quit_requested: bool                       # User said quit or disconnected
    error: Optional[str]                       # Any error message


# Quit keywords for voice detection
QUIT_KEYWORDS = {"quit", "exit", "stop", "bye", "end", "finish", "done", "that's all"}


def is_quit_intent(text: str) -> bool:
    """Check if user wants to quit the interview."""
    if not text:
        return False
    normalized = text.lower().strip().rstrip(".,!?")
    return any(keyword in normalized for keyword in QUIT_KEYWORDS)


def diagram_analysis_to_context(analysis: DiagramAnalysis) -> DiagramContext:
    """Convert Vision Agent's DiagramAnalysis to Probe Agent's DiagramContext."""
    # Build component map compatible with Probe Agent's DiagramContext
    component_map = type('ComponentMap', (), {
        'components': [c.model_dump() for c in analysis.component_map.components] if analysis.component_map else [],
        'connections': [c.model_dump() for c in analysis.component_map.connections] if analysis.component_map else [],
    })()
    
    return DiagramContext(
        is_valid_diagram=analysis.is_valid_diagram,
        invalid_reason=analysis.invalid_reason,
        summary=analysis.summary,
        detected_architecture_pattern=analysis.detected_architecture_pattern,
        component_map=component_map,
        is_hand_drawn=analysis.is_hand_drawn,
        unclear_elements=analysis.unclear_elements,
    )