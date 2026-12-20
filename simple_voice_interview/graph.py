"""Tiny LangGraph for question generation (no checkpointer, runs once)."""

import asyncio
import logging
import os
import time
import traceback
from dataclasses import dataclass, field
from typing import Any, Optional

from langgraph.graph import StateGraph, END

from .config import config
from prob_agent.probe_agent.agent import ProbeGenerator
from prob_agent.probe_agent.schemas import DiagramContext, ProbeQuestions, ProbeQuestion

logger = logging.getLogger(__name__)

# Thread pool for blocking Groq calls


# ═════════════════════════════════════════════════════════════════════════════
# State
# ════════════════════════════════════════════════════════════════════════════


@dataclass(slots=True)
class GraphState:
    session_id: str
    transcript: str
    diagram_context: Optional[DiagramContext] = None
    questions: Optional[ProbeQuestions] = None
    error: Optional[str] = None
    source: str = "probe"  # "probe" or "fallback"
    latency_ms: int = 0


# ═════════════════════════════════════════════════════════════════════════════
# Nodes
# ════════════════════════════════════════════════════════════════════════════


def build_context(state: GraphState) -> GraphState:
    """No-op: transcript and diagram already in state."""
    step_start = time.time()
    logger.info(f"[Graph] step=build_context START transcript={len(state.transcript)} chars, diagram={'yes' if state.diagram_context else 'no'}")
    logger.info(f"[Graph] step=build_context END elapsed={time.time() - step_start:.3f}s")
    return state


def _make_fallback_questions() -> ProbeQuestions:
    """Create fallback ProbeQuestions."""
    return ProbeQuestions(questions=[
        ProbeQuestion(question=q, target="gap", rationale="fallback", evidence="fallback")
        for q in config.FALLBACK_QUESTIONS
    ])


def _generate_questions_sync(transcript: str, diagram_context: Optional[DiagramContext]):
    """Compatibility seam used by tests; returns the async generator call."""
    return ProbeGenerator().generate(transcript, diagram_context)


# Export for agent fallback
__all__ = ['run_graph', 'GraphState', '_make_fallback_questions']


async def generate_questions(state: GraphState) -> GraphState:
    """Run ProbeGenerator.generate in thread pool with timeout; on failure, use fallbacks."""
    node_start = time.time()
    logger.info("[Graph] step=generate_questions START")
    
    # ProbeGenerator reads the singular name; deployments may supply a comma-separated pool.
    groq_keys = os.getenv("GROQ_API_KEYS", "").split(",")
    groq_keys = [k.strip() for k in groq_keys if k.strip()]
    if not os.getenv("GROQ_API_KEY") and groq_keys:
        os.environ["GROQ_API_KEY"] = groq_keys[0]
    groq_model = os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")
    logger.info("[Probe] initializing ProbeGenerator model=%s credential_configured=%s", groq_model, bool(os.getenv("GROQ_API_KEY")))
    
    logger.info(f"[Probe] generating questions (transcript_words={len(state.transcript.split())}, diagram={'yes' if state.diagram_context else 'no'})")
    start = time.time()

    try:
        questions = await asyncio.wait_for(
            _generate_questions_sync(state.transcript, state.diagram_context),
            timeout=config.GEN_TIMEOUT_S,
        )
        state.questions = questions
        state.source = "probe"
        logger.info(f"[Probe] done in {time.time() - start:.1f}s source=probe")

    except asyncio.TimeoutError:
        logger.error(f"[Probe] FAILED reason=timeout after {config.GEN_TIMEOUT_S}s")
        state.error = f"timeout after {config.GEN_TIMEOUT_S}s"
        state.questions = _make_fallback_questions()
        state.source = "fallback"
        logger.info("[Probe] using FALLBACK questions")

    except Exception as e:
        logger.error(f"[Probe] FAILED reason={type(e).__name__}")
        logger.exception(f"[Probe] Exception details: {e}")
        state.error = str(e)
        state.questions = _make_fallback_questions()
        state.source = "fallback"
        logger.info("[Probe] using FALLBACK questions")

    state.latency_ms = int((time.time() - start) * 1000)
    logger.info(f"[Graph] step=generate_questions END elapsed={time.time() - node_start:.1f}s source={state.source} latency={state.latency_ms}ms")
    return state


async def save_questions(state: GraphState) -> GraphState:
    """Persist questions to questions.db (idempotent)."""
    node_start = time.time()
    logger.info("[Graph] step=save_questions START")
    from .db import save_question

    if not state.questions:
        logger.error("[Graph] save_questions: no questions to save")
        return state

    for i, q in enumerate(state.questions.questions, 1):
        logger.info(f"[Graph] save_questions: saving question {i}")
        await save_question(
            session_id=state.session_id,
            question_index=i,
            text=q.question,
            target=getattr(q, 'target', None),
            rationale=getattr(q, 'rationale', None),
            evidence=getattr(q, 'evidence', None),
            source=state.source,
        )

    logger.info(f"[DB] questions.db saved {len(state.questions.questions)} rows session={state.session_id}")
    logger.info(f"[Graph] step=save_questions END elapsed={time.time() - node_start:.1f}s")
    return state


# ══════════════════════════════════════════════════════════════════════════════
# Graph
# ════════════════════════════════════════════════════════════════════════════


def build_graph() -> StateGraph:
    """Build and compile the graph (no checkpointer)."""
    step_start = time.time()
    logger.info("[Graph] build_graph START")
    
    logger.info("[Graph] build_graph: creating StateGraph(GraphState)")
    graph = StateGraph(GraphState)
    logger.info("[Graph] build_graph: StateGraph created")

    logger.info("[Graph] build_graph: adding node 'build_context'")
    graph.add_node("build_context", build_context)
    logger.info("[Graph] build_graph: node 'build_context' added")

    logger.info("[Graph] build_graph: adding node 'generate_questions'")
    graph.add_node("generate_questions", generate_questions)
    logger.info("[Graph] build_graph: node 'generate_questions' added")

    logger.info("[Graph] build_graph: adding node 'save_questions'")
    graph.add_node("save_questions", save_questions)
    logger.info("[Graph] build_graph: node 'save_questions' added")

    logger.info("[Graph] build_graph: setting entry point 'build_context'")
    graph.set_entry_point("build_context")
    logger.info("[Graph] build_graph: entry point set")

    logger.info("[Graph] build_graph: adding edge build_context -> generate_questions")
    graph.add_edge("build_context", "generate_questions")
    logger.info("[Graph] build_graph: edge added")

    logger.info("[Graph] build_graph: adding edge generate_questions -> save_questions")
    graph.add_edge("generate_questions", "save_questions")
    logger.info("[Graph] build_graph: edge added")

    logger.info("[Graph] build_graph: adding edge save_questions -> END")
    graph.add_edge("save_questions", END)
    logger.info("[Graph] build_graph: edge added")

    logger.info("[Graph] build_graph: calling graph.compile()")
    compiled = graph.compile()
    logger.info(f"[Graph] build_graph END - graph compiled elapsed={time.time() - step_start:.3f}s")
    return compiled


async def run_graph(
    session_id: str,
    transcript: str,
    diagram_context: Optional[DiagramContext] = None,
) -> GraphState:
    """Run the graph once and return final state."""
    total_start = time.time()
    logger.info("[Graph] run_graph START")
    
    logger.info("[Graph] run_graph: calling build_graph()")
    graph = build_graph()
    logger.info(f"[Graph] run_graph: build_graph() returned elapsed={time.time() - total_start:.3f}s")
    
    logger.info("[Graph] run_graph: creating initial GraphState")
    initial = GraphState(
        session_id=session_id,
        transcript=transcript,
        diagram_context=diagram_context,
    )
    logger.info(f"[Graph] run_graph: initial GraphState created elapsed={time.time() - total_start:.3f}s")
    
    logger.info("[Graph] run_graph: calling graph.ainvoke()")
    invoke_start = time.time()
    result = await graph.ainvoke(initial)
    logger.info(f"[Graph] run_graph: graph.ainvoke() returned elapsed={time.time() - invoke_start:.3f}s total={time.time() - total_start:.3f}s")
    
    logger.info("[Graph] run_graph: creating final GraphState from result")
    final_state = GraphState(**result)
    logger.info(f"[Graph] run_graph END total_elapsed={time.time() - total_start:.3f}s")
    return final_state
