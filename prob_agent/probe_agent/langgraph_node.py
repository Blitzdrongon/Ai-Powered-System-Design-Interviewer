from __future__ import annotations

from typing import TypedDict, Optional, Annotated
from langgraph.graph import add_messages
from langchain_core.messages import BaseMessage

from .schemas import DiagramContext, ProbeQuestion
from .agent import ProbeGenerator
from .session import ProbeSession
from .publisher import QuestionPublisher


class ProbeAgentState(TypedDict):
    """State schema for the probe agent node in LangGraph."""
    transcript: str
    diagram: Optional[DiagramContext]
    probe_session: Optional[ProbeSession]
    current_question: Optional[ProbeQuestion]
    questions_asked: int
    messages: Annotated[list[BaseMessage], add_messages]


def create_probe_generator_node(
    model_name: Optional[str] = None,
    cache_dir: Optional[str] = None,
) -> ProbeGenerator:
    """Factory to create a ProbeGenerator for use in LangGraph nodes."""
    return ProbeGenerator(model_name=model_name, cache_dir=cache_dir)


async def probe_start_node(
    state: ProbeAgentState,
    *,
    generator: ProbeGenerator,
) -> ProbeAgentState:
    """
    LangGraph node: Initialize the probe session and generate all 5 questions.
    
    Usage in LangGraph:
        graph.add_node("probe_start", lambda s: probe_start_node(s, generator=gen))
    """
    transcript = state["transcript"]
    diagram = state.get("diagram")
    
    publisher = state.get("publisher")
    if publisher is None:
        from .publisher import ConsoleQuestionPublisher
        publisher = ConsoleQuestionPublisher()
    
    session = ProbeSession(generator, publisher)
    await session.start(transcript, diagram)
    
    return {
        "probe_session": session,
        "questions_asked": 0,
    }


async def probe_ask_next_node(
    state: ProbeAgentState,
) -> ProbeAgentState:
    """
    LangGraph node: Get the next question from the session and publish it.
    
    Usage in LangGraph:
        graph.add_node("probe_ask_next", probe_ask_next_node)
    """
    session = state.get("probe_session")
    if session is None:
        raise RuntimeError("probe_session not initialized. Run probe_start_node first.")
    
    question = await session.ask_next()
    
    if question is None:
        # No more questions
        return {
            "current_question": None,
            "questions_asked": state.get("questions_asked", 0),
        }
    
    return {
        "current_question": question,
        "questions_asked": state.get("questions_asked", 0) + 1,
    }


def probe_questions_remaining(state: ProbeAgentState) -> str:
    """
    Conditional edge function: route based on whether questions remain.
    
    Returns:
        "continue" if questions remain, "done" if all questions asked.
    """
    session = state.get("probe_session")
    if session is None or session.remaining > 0:
        return "continue"
    return "done"


def create_probe_subgraph(
    generator: ProbeGenerator,
    publisher: Optional[QuestionPublisher] = None,
):
    """
    Create a complete LangGraph subgraph for the probe agent.
    
    Returns a compiled subgraph that can be added to a parent graph.
    
    Usage:
        probe_subgraph = create_probe_subgraph(generator, publisher)
        parent_graph.add_node("probe", probe_subgraph)
    """
    from langgraph.graph import StateGraph, START, END
    
    graph = StateGraph(ProbeAgentState)
    
    # Node to initialize and generate questions
    async def start_with_publisher(state: ProbeAgentState) -> ProbeAgentState:
        if publisher is not None:
            state = {**state, "publisher": publisher}
        return await probe_start_node(state, generator=generator)
    
    graph.add_node("start", start_with_publisher)
    graph.add_node("ask_next", probe_ask_next_node)
    
    graph.add_edge(START, "start")
    graph.add_edge("start", "ask_next")
    graph.add_conditional_edges(
        "ask_next",
        probe_questions_remaining,
        {
            "continue": "ask_next",
            "done": END,
        },
    )
    
    return graph.compile()


# Convenience function for simple one-shot generation (no session)
async def probe_generate_node(
    state: ProbeAgentState,
    *,
    generator: ProbeGenerator,
) -> ProbeAgentState:
    """
    LangGraph node: Generate all 5 questions in one shot (no session/publisher).
    Returns the full ProbeQuestions object in state.
    
    Usage:
        graph.add_node("probe_generate", lambda s: probe_generate_node(s, generator=gen))
    """
    transcript = state["transcript"]
    diagram = state.get("diagram")
    
    questions = await generator.generate(transcript, diagram)
    
    return {
        "probe_questions": questions.questions,
        "questions_asked": 0,
    }