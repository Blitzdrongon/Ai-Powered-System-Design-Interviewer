"""Chainlit app for text-to-text LangGraph interview workflow.
# From project root
cd "D:\ai-powered system design interviewer and evl project"
& .venv\Scripts\chainlit.exe run chainlit_langgraph.py --port 8000"""

from __future__ import annotations

import asyncio
import os
import logging
from typing import Optional, Dict, Any

import chainlit as cl
from langgraph.types import Command

from langgraph_interview import (
    create_interview_graph,
    create_default_generator,
    ConsoleQuestionPublisher,
    InterviewState,
    is_quit_intent,
)
from langgraph_interview.chainlit_publisher import ChainlitQuestionPublisher
from langgraph_interview.nodes import probe_ask_next_node

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────────────────────────
# Session Management
# ──────────────────────────────────────────────────────────────────────────────

SESSION_KEY_GRAPH = "interview_graph"
SESSION_KEY_STATE = "interview_state"
SESSION_KEY_GENERATOR = "interview_generator"
SESSION_KEY_PUBLISHER = "interview_publisher"
SESSION_KEY_THREAD_ID = "interview_thread_id"


def _get_thread_id() -> str:
    """Get unique thread ID for this Chainlit session."""
    return cl.user_session.get(SESSION_KEY_THREAD_ID, cl.context.session.id)


async def _get_or_create_graph() -> tuple:
    """
    Get or create the LangGraph interview graph and its components.
    
    Returns:
        Tuple of (graph, generator, publisher, state)
    """
    # Check if already initialized
    graph = cl.user_session.get(SESSION_KEY_GRAPH)
    if graph is not None:
        state = cl.user_session.get(SESSION_KEY_STATE)
        return graph, state
    
    logger.info("[Chainlit] Initializing new interview session")
    
    # Create generator with cache
    cache_dir = os.path.join(os.getcwd(), "cache")
    os.makedirs(cache_dir, exist_ok=True)
    generator = create_default_generator(cache_dir=cache_dir)
    
    # Create Chainlit publisher
    publisher = ChainlitQuestionPublisher(session_id=cl.context.session.id)
    
    # Create graph
    graph = create_interview_graph(generator, publisher)
    
    # Initial state
    state = InterviewState(
        transcript="",
        image=None,
        diagram_analysis=None,
        diagram_context=None,
        probe_session=None,
        current_question=None,
        questions_asked=0,
        user_response=None,
        messages=[],
        is_complete=False,
        quit_requested=False,
        error=None,
    )
    
    # Store in session
    cl.user_session.set(SESSION_KEY_GRAPH, graph)
    cl.user_session.set(SESSION_KEY_GENERATOR, generator)
    cl.user_session.set(SESSION_KEY_PUBLISHER, publisher)
    cl.user_session.set(SESSION_KEY_STATE, state)
    cl.user_session.set(SESSION_KEY_THREAD_ID, cl.context.session.id)
    
    logger.info("[Chainlit] Graph initialized")
    return graph, state


def _get_state() -> InterviewState:
    """Get current state from session."""
    state = cl.user_session.get(SESSION_KEY_STATE)
    if state is None:
        # Initialize if not exists
        state = InterviewState(
            transcript="",
            image=None,
            diagram_analysis=None,
            diagram_context=None,
            probe_session=None,
            current_question=None,
            questions_asked=0,
            user_response=None,
            messages=[],
            is_complete=False,
            quit_requested=False,
            error=None,
        )
        cl.user_session.set(SESSION_KEY_STATE, state)
    return state


def _update_state(updates: Dict[str, Any]) -> None:
    """Update state in session."""
    state = _get_state()
    state.update(updates)
    cl.user_session.set(SESSION_KEY_STATE, state)


def _reset_interview() -> None:
    """Reset interview session."""
    keys_to_clear = [
        SESSION_KEY_GRAPH,
        SESSION_KEY_STATE,
        SESSION_KEY_GENERATOR,
        SESSION_KEY_PUBLISHER,
        SESSION_KEY_THREAD_ID,
    ]
    for key in keys_to_clear:
        cl.user_session.set(key, None)
    logger.info("[Chainlit] Interview session reset")


# ──────────────────────────────────────────────────────────────────────────────
# Graph Execution
# ──────────────────────────────────────────────────────────────────────────────

async def _run_graph_step(state: InterviewState) -> Optional[Dict[str, Any]]:
    """
    Run graph until next interrupt or completion.
    
    Returns:
        Interrupt data if graph paused, None if completed
    """
    graph = cl.user_session.get(SESSION_KEY_GRAPH)
    if graph is None:
        logger.error("[Chainlit] Graph not initialized")
        return None
    
    thread_id = _get_thread_id()
    config = {"configurable": {"thread_id": thread_id}}
    
    interrupt_data = None
    
    try:
        async for chunk in graph.astream(state, config=config):
            logger.debug(f"[Chainlit] Chunk keys: {list(chunk.keys())}")
            
            for node_name, node_state in chunk.items():
                if node_name == "__interrupt__":
                    # Handle interrupt - graph paused for user response
                    interrupt_data = node_state[0].value
                    logger.info(f"[Chainlit] Interrupt received: {interrupt_data.get('index', '?')}/5")
                    
                    # Update state with interrupt info
                    if isinstance(node_state[0], dict):
                        # Some LangGraph versions return dict
                        pass
                    
                    # Store that we're waiting for response
                    _update_state({"waiting_for_response": True})
                    
                    # Break out of both loops
                    break
                
                # Update state with node output
                if isinstance(node_state, dict):
                    _update_state(node_state)
                    logger.debug(f"[Chainlit] Node '{node_name}' completed, questions_asked={node_state.get('questions_asked', 0)}")
                    
                    # Check for completion
                    if node_state.get("is_complete") or node_name == "end":
                        logger.info("[Chainlit] Interview completed")
                        _update_state({"interview_ended": True})
                        return None
            
            # If we got interrupt data, break out of the async for loop
            if interrupt_data:
                break
        
        # Return interrupt data if we got one, None otherwise
        return interrupt_data
        
    except Exception as e:
        logger.error(f"[Chainlit] Graph execution error: {e}", exc_info=True)
        _update_state({"error": f"Graph execution error: {e}"})
        return {"error": str(e)}


async def _handle_user_message(message: cl.Message) -> None:
    """Process user message and continue graph."""
    state = _get_state()
    
    # Check for quit intent
    user_text = message.content or ""
    if is_quit_intent(user_text):
        logger.info("[Chainlit] Quit detected")
        _update_state({"quit_requested": True, "is_complete": True, "user_response": user_text})
        
        # Run graph to completion
        graph = cl.user_session.get(SESSION_KEY_GRAPH)
        if graph:
            thread_id = _get_thread_id()
            config = {"configurable": {"thread_id": thread_id}}
            async for chunk in graph.astream(state, config=config):
                for node_name, node_state in chunk.items():
                    if isinstance(node_state, dict):
                        _update_state(node_state)
        
        await cl.Message(content="👋 Interview ended. Thank you for your time!").send()
        _reset_interview()
        return
    
    # Handle image attachment
    image_bytes = None
    if message.elements:
        for element in message.elements:
            if isinstance(element, cl.Image) or (hasattr(element, 'mime') and element.mime and element.mime.startswith('image/')):
                # Get image bytes
                if hasattr(element, 'path') and element.path:
                    with open(element.path, 'rb') as f:
                        image_bytes = f.read()
                elif hasattr(element, 'content') and element.content:
                    image_bytes = element.content
                logger.info(f"[Chainlit] Image uploaded: {len(image_bytes)} bytes")
                break
    
    # Update state with user input
    updates = {
        "transcript": user_text,
        "user_response": user_text,
        "waiting_for_response": False,
    }
    if image_bytes:
        updates["image"] = image_bytes
    
    # Add to messages
    messages = state.get("messages", [])
    messages.append({"role": "user", "content": user_text})
    updates["messages"] = messages
    
    _update_state(updates)
    
    # Run graph step
    interrupt_data = await _run_graph_step(state)
    
    if interrupt_data and "error" in interrupt_data:
        await cl.Message(content=f"❌ Error: {interrupt_data['error']}").send()


# ──────────────────────────────────────────────────────────────────────────────
# Chainlit Event Handlers
# ──────────────────────────────────────────────────────────────────────────────

@cl.on_chat_start
async def on_chat_start():
    """Initialize interview when chat starts."""
    logger.info("[Chainlit] Chat started")
    
    # Initialize graph
    await _get_or_create_graph()
    
    # Send welcome message
    await cl.Message(
        content="""# 🎯 System Design Mock Interview

Welcome! I'll be your interviewer for a system design session.

**How it works:**
1. Describe a system you've designed (or want to design)
2. Optionally upload an architecture diagram 📎
3. I'll ask 5 probing questions - one at a time
4. Answer each question to continue

**To quit anytime:** Type "quit", "exit", "stop", "bye", "end", or "finish"

---

**Let's begin!** Please describe a system you've worked on:
- What problem does it solve?
- What's the architecture?
- Key components and data flows?
- Scale and challenges?
""",
        author="Interviewer"
    ).send()


@cl.on_message
async def on_message(message: cl.Message):
    """Handle incoming user messages."""
    state = _get_state()
    
    # Check if interview already ended
    if state.get("interview_ended") or state.get("is_complete"):
        await cl.Message(
            content="This interview has ended. Start a new chat to begin again.",
            author="System"
        ).send()
        return
    
    # Process message
    await _handle_user_message(message)


@cl.on_stop
async def on_stop():
    """Cleanup when chat stops."""
    logger.info("[Chainlit] Chat stopped")
    _reset_interview()


@cl.on_chat_end
async def on_chat_end():
    """Cleanup when chat ends."""
    logger.info("[Chainlit] Chat ended")
    _reset_interview()


# ──────────────────────────────────────────────────────────────────────────────
# Main Entry
# ──────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    # This allows running with: python chainlit_langgraph.py
    # But normally you'd run: chainlit run chainlit_langgraph.py
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "run":
        cl.run()
    else:
        print("Run with: chainlit run chainlit_langgraph.py")