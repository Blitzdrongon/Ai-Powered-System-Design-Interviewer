"""Compile the interview LangGraph."""

from __future__ import annotations

from typing import Optional

from langgraph.graph import StateGraph, START, END

from .state import InterviewState
from .nodes import (
    voice_input_node,
    vision_analysis_node,
    should_run_vision,
    probe_start_node,
    probe_ask_next_node,
    wait_response_node,
    should_continue,
    end_node,
)
from prob_agent.probe_agent.agent import ProbeGenerator
from .publisher import LiveKitQuestionPublisher


def create_interview_graph(
    generator: ProbeGenerator,
    publisher: Optional[LiveKitQuestionPublisher] = None,
):
    """
    Create and compile the interview LangGraph.
    
    Args:
        generator: ProbeGenerator instance (with Groq model)
        publisher: LiveKitQuestionPublisher for TTS + data channel
    
    Returns:
        Compiled LangGraph ready for streaming execution
    """
    
    graph = StateGraph(InterviewState)
    
    # Add nodes
    graph.add_node("voice_input", voice_input_node)
    graph.add_node("vision_analysis", vision_analysis_node)
    
    async def probe_start_wrapper(state: InterviewState) -> InterviewState:
        return await probe_start_node(state, generator=generator, publisher=publisher)
    
    graph.add_node("probe_start", probe_start_wrapper)
    graph.add_node("probe_ask_next", probe_ask_next_node)
    graph.add_node("wait_response", wait_response_node)
    graph.add_node("end", end_node)
    
    # Edges
    graph.add_edge(START, "voice_input")
    graph.add_conditional_edges(
        "voice_input",
        should_run_vision,
        {
            "run_vision": "vision_analysis",
            "skip_vision": "probe_start",
        },
    )
    graph.add_edge("vision_analysis", "probe_start")
    graph.add_edge("probe_start", "probe_ask_next")
    
    # The interrupt happens in probe_ask_next, goes to wait_response
    graph.add_edge("probe_ask_next", "wait_response")
    
    # Conditional: continue asking or end
    graph.add_conditional_edges(
        "wait_response",
        should_continue,
        {
            "continue": "probe_ask_next",
            "end": "end",
        },
    )
    graph.add_edge("end", END)
    
    return graph.compile()


# Convenience function for creating generator with defaults
def create_default_generator(cache_dir: str = "./cache") -> ProbeGenerator:
    """Create ProbeGenerator with default Groq model and disk cache."""
    return ProbeGenerator(cache_dir=cache_dir)