"""LangGraph nodes for the interview workflow."""

from __future__ import annotations

import logging
from typing import Optional, Dict, Any

from langgraph.types import interrupt, Command
from langchain_core.messages import HumanMessage, AIMessage
from langgraph.types import interrupt as langgraph_interrupt

from vision_agent.agent import analyze as analyze_vision
from prob_agent.probe_agent.agent import ProbeGenerator
from prob_agent.probe_agent.session import ProbeSession
from prob_agent.probe_agent.schemas import DiagramContext

from .state import InterviewState, is_quit_intent, diagram_analysis_to_context
from .publisher import LiveKitQuestionPublisher, ConsoleQuestionPublisher

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────────────────────
# Node 1: Voice Input
# ──────────────────────────────────────────────────────────────────────────────

def voice_input_node(state: InterviewState) -> InterviewState:
    """
    Entry point: receives transcript from LiveKit STT.
    
    In practice, this is called when STT produces a final transcript.
    The transcript is already in state from the voice agent handler.
    """
    logger.info("[ENTER] voice_input_node")
    logger.debug(f"[STATE] transcript_len={len(state.get('transcript', ''))}, "
                f"has_image={state.get('image') is not None}, "
                f"questions_asked={state.get('questions_asked', 0)}, "
                f"is_complete={state.get('is_complete')}")
    
    result = state
    
    logger.info("[EXIT] voice_input_node -> returning state unchanged")
    logger.debug(f"[STATE_OUT] transcript='{result.get('transcript', '')[:50]}'")
    return result


# ──────────────────────────────────────────────────────────────────────────────
# Node 2: Vision Analysis (conditional - runs if image present)
# ──────────────────────────────────────────────────────────────────────────────

def vision_analysis_node(state: InterviewState) -> InterviewState:
    """
    Analyze diagram image if provided.
    Converts DiagramAnalysis -> DiagramContext for Probe Agent.
    """
    logger.info("[ENTER] vision_analysis_node")
    logger.debug(f"[STATE_IN] has_image={state.get('image') is not None}, error={state.get('error')}")
    
    image = state.get("image")
    
    if image is None:
        logger.info("[Node] vision_analysis: no image, skipping")
        result = {**state, "diagram_analysis": None, "diagram_context": None}
        logger.info("[EXIT] vision_analysis_node -> skipped (no image)")
        return result
    
    try:
        logger.info("[Node] vision_analysis: starting diagram analysis...")
        logger.debug(f"[IMAGE] size={len(image)} bytes")
        
        analysis = analyze_vision(image)
        logger.debug(f"[VISION] analysis complete: valid={analysis.is_valid_diagram}, "
                    f"components={len(analysis.component_map.components) if analysis.component_map else 0}")
        
        if not analysis.is_valid_diagram:
            logger.warning(f"[Node] vision_analysis: invalid diagram - {analysis.invalid_reason}")
            result = {
                **state,
                "diagram_analysis": analysis,
                "diagram_context": None,
                "error": f"Invalid diagram: {analysis.invalid_reason}",
            }
            logger.info("[EXIT] vision_analysis_node -> invalid diagram")
            return result
        
        context = diagram_analysis_to_context(analysis)
        comp_count = len(context.component_map.components) if context.component_map else 0
        conn_count = len(context.component_map.connections) if context.component_map else 0
        logger.info(f"[Node] vision_analysis: success - {comp_count} components, {conn_count} connections")
        logger.debug(f"[CONTEXT] pattern={context.detected_architecture_pattern}, "
                    f"hand_drawn={context.is_hand_drawn}, unclear={len(context.unclear_elements)}")
        
        result = {
            **state,
            "diagram_analysis": analysis,
            "diagram_context": context,
        }
        logger.info("[EXIT] vision_analysis_node -> success")
        return result
        
    except Exception as e:
        logger.error(f"[Node] vision_analysis failed: {e}", exc_info=True)
        result = {**state, "error": f"Vision analysis failed: {e}"}
        logger.info("[EXIT] vision_analysis_node -> error")
        return result


def should_run_vision(state: InterviewState) -> str:
    """Conditional edge: run vision if image present and no error."""
    logger.debug(f"[EDGE] should_run_vision: image={state.get('image') is not None}, "
                f"error={state.get('error')}")
    if state.get("image") is not None and not state.get("error"):
        logger.debug("[EDGE] should_run_vision -> run_vision")
        return "run_vision"
    logger.debug("[EDGE] should_run_vision -> skip_vision")
    return "skip_vision"


# ──────────────────────────────────────────────────────────────────────────────
# Node 3: Probe Start - Initialize session and generate 5 questions
# ──────────────────────────────────────────────────────────────────────────────

async def probe_start_node(
    state: InterviewState,
    *,
    generator: ProbeGenerator,
    publisher: Optional[LiveKitQuestionPublisher] = None,
) -> InterviewState:
    """
    Initialize ProbeSession and generate all 5 questions.
    
    Uses LiveKit publisher if available, otherwise ConsolePublisher.
    """
    logger.info("[ENTER] probe_start_node")
    logger.debug(f"[STATE_IN] transcript_len={len(state.get('transcript', ''))}, "
                f"has_diagram={state.get('diagram_context') is not None}")
    
    transcript = state.get("transcript", "")
    diagram = state.get("diagram_context")
    
    if not transcript.strip():
        logger.warning("[Node] probe_start: empty transcript")
        result = {**state, "error": "No transcript provided for probe generation"}
        logger.info("[EXIT] probe_start_node -> error (empty transcript)")
        return result
    
    # Use provided publisher or fallback to console
    if publisher is None:
        publisher = ConsoleQuestionPublisher()
        logger.debug("[PUBLISHER] Using ConsoleQuestionPublisher (fallback)")
    else:
        logger.debug("[PUBLISHER] Using LiveKitQuestionPublisher")
    
    try:
        logger.info("[Node] probe_start: initializing ProbeSession...")
        logger.debug(f"[GENERATOR] model={generator.model_name}, cache_dir={generator._cache_dir}")
        
        session = ProbeSession(generator, publisher)
        logger.debug("[SESSION] Created, calling start()...")
        
        await session.start(transcript, diagram)
        
        logger.info(f"[Node] probe_start: generated {session.remaining} questions")
        logger.debug(f"[SESSION] remaining={session.remaining}, started={session._started}")
        
        result = {
            **state,
            "probe_session": session,
            "questions_asked": 0,
            "is_complete": False,
            "quit_requested": False,
        }
        logger.info("[EXIT] probe_start_node -> success")
        logger.debug(f"[STATE_OUT] questions_asked=0, is_complete=False, quit_requested=False")
        return result
        
    except Exception as e:
        logger.error(f"[Node] probe_start failed: {e}", exc_info=True)
        result = {**state, "error": f"Probe start failed: {e}"}
        logger.info("[EXIT] probe_start_node -> error")
        return result


# ──────────────────────────────────────────────────────────────────────────────
# Node 4: Probe Ask Next - INTERRUPT HERE
# ──────────────────────────────────────────────────────────────────────────────

async def probe_ask_next_node(state: InterviewState) -> Command:
    """
    Get next question, publish it, and INTERRUPT for user response.
    
    This is where LangGraph pauses. The interrupt value contains the question
    for LiveKit to speak via TTS. Graph resumes when user responds.
    """
    logger.info("[ENTER] probe_ask_next_node")
    logger.debug(f"[STATE_IN] questions_asked={state.get('questions_asked', 0)}, "
                f"has_session={state.get('probe_session') is not None}")
    
    session = state.get("probe_session")
    questions_asked = state.get("questions_asked", 0)
    
    if session is None:
        logger.error("[Node] probe_ask_next: no probe session!")
        cmd = Command(
            goto="end",
            update={**state, "error": "No probe session", "is_complete": True}
        )
        logger.info("[EXIT] probe_ask_next_node -> end (no session)")
        return cmd
    
    logger.debug(f"[SESSION] remaining={session.remaining}, started={session._started}")
    
    # Check if we've asked all 5 questions
    if questions_asked >= 5 or session.remaining == 0:
        logger.info("[Node] probe_ask_next: all 5 questions asked")
        cmd = Command(
            goto="end",
            update={**state, "is_complete": True, "current_question": None}
        )
        logger.info("[EXIT] probe_ask_next_node -> end (all questions done)")
        return cmd
    
    # Get next question (this publishes it via the publisher)
    logger.debug("[SESSION] Calling ask_next()...")
    question = await session.ask_next()
    
    if question is None:
        logger.info("[Node] probe_ask_next: ask_next returned None")
        cmd = Command(
            goto="end",
            update={**state, "is_complete": True, "current_question": None}
        )
        logger.info("[EXIT] probe_ask_next_node -> end (no question)")
        return cmd
    
    index = questions_asked + 1
    logger.info(f"[Node] probe_ask_next: got question {index}/5")
    logger.debug(f"[QUESTION] target={question.target}, text='{question.question[:80]}...'")
    logger.debug(f"[QUESTION] rationale='{question.rationale[:60]}...'")
    
    # INTERRUPT: Yield question to LiveKit for TTS
    # Graph pauses here. Resumes when user responds via Command(resume=...)
    interrupt_value = {
        "type": "question",
        "question": question.question,
        "index": index,
        "total": 5,
        "target": question.target,
        "rationale": question.rationale,
    }
    
    logger.info(f"[INTERRUPT] Yielding question {index}/5, graph will pause")
    logger.debug(f"[INTERRUPT_DATA] {interrupt_value}")
    
    # Use langgraph's interrupt function - this pauses the graph
    # The value returned from interrupt() is the resume value from Command(resume=...)
    user_response = langgraph_interrupt(interrupt_value)
    
    logger.info(f"[RESUME] Graph resumed with user_response: '{user_response[:100] if user_response else ''}'")
    
    # Return state update with user response - goes to wait_response
    return Command(
        goto="wait_response",
        update={
            **state,
            "current_question": question,
            "questions_asked": index,
            "user_response": user_response,
        }
    )


# ──────────────────────────────────────────────────────────────────────────────
# Node 5: Wait Response - Resume point after interrupt
# ──────────────────────────────────────────────────────────────────────────────

def wait_response_node(state: InterviewState) -> InterviewState:
    """
    Resume point after interrupt.
    
    The user's response comes in via Command(resume=user_response).
    Check for quit intent, then loop back to ask next question.
    """
    logger.info("[ENTER] wait_response_node")
    logger.debug(f"[STATE_IN] user_response='{state.get('user_response', '')[:80]}', "
                f"questions_asked={state.get('questions_asked', 0)}")
    
    user_response = state.get("user_response", "")
    logger.debug(f"[RESPONSE] Received: '{user_response[:100]}'")
    
    # Check for quit intent
    if is_quit_intent(user_response):
        logger.info("[Node] wait_response: quit intent detected")
        result = {**state, "quit_requested": True, "is_complete": True}
        logger.info("[EXIT] wait_response_node -> quit requested")
        return result
    
    # Add to conversation history
    messages = state.get("messages", [])
    messages.append(HumanMessage(content=user_response))
    if state.get("current_question"):
        messages.append(AIMessage(content=state["current_question"].question))
    
    logger.debug(f"[HISTORY] Added user + assistant message, total={len(messages)}")
    
    result = {
        **state,
        "messages": messages,
        "user_response": None,  # Clear for next iteration
    }
    logger.info("[EXIT] wait_response_node -> continue to next question")
    logger.debug(f"[STATE_OUT] user_response cleared, messages={len(messages)}")
    return result


def should_continue(state: InterviewState) -> str:
    """Conditional edge: continue asking or end."""
    quit_req = state.get("quit_requested")
    complete = state.get("is_complete")
    error = state.get("error")
    
    logger.debug(f"[EDGE] should_continue: quit={quit_req}, complete={complete}, error={error}")
    
    if quit_req or complete:
        logger.debug("[EDGE] should_continue -> end")
        return "end"
    if error:
        logger.debug("[EDGE] should_continue -> end (error)")
        return "end"
    logger.debug("[EDGE] should_continue -> continue")
    return "continue"


# ──────────────────────────────────────────────────────────────────────────────
# Node 6: End
# ──────────────────────────────────────────────────────────────────────────────

def end_node(state: InterviewState) -> InterviewState:
    """Final node - interview complete."""
    logger.info("[ENTER] end_node")
    logger.debug(f"[STATE_IN] quit={state.get('quit_requested')}, "
                f"complete={state.get('is_complete')}, error={state.get('error')}")
    
    if state.get("quit_requested"):
        logger.info("[Node] end: user quit early")
    elif state.get("is_complete"):
        logger.info("[Node] end: all 5 questions completed")
    elif state.get("error"):
        logger.error(f"[Node] end: error - {state['error']}")
    else:
        logger.info("[Node] end: completed (unknown reason)")
    
    logger.info("[EXIT] end_node -> final state")
    return state