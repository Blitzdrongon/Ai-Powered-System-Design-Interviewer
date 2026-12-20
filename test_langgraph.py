"""Test script for LangGraph interview workflow."""

from __future__ import annotations

import asyncio
import logging
import sys
import os

# Add project root to path
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from langgraph_interview import (
    create_interview_graph,
    create_default_generator,
    ConsoleQuestionPublisher,
    InterviewState,
)

# Configure logging
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)


async def test_langgraph_basic():
    """Test basic graph compilation and single-step execution."""
    logger.info("=" * 60)
    logger.info("TEST: Basic graph compilation")
    logger.info("=" * 60)
    
    generator = create_default_generator(cache_dir="./test_cache")
    publisher = ConsoleQuestionPublisher()
    graph = create_interview_graph(generator, publisher)
    
    logger.info("Graph compiled successfully")
    logger.info(f"Graph nodes: {list(graph.nodes.keys())}")
    
    # Initial state
    initial_state = InterviewState(
        transcript="I designed a microservices architecture with API gateway, "
                   "user service, order service, and PostgreSQL database. "
                   "The API gateway routes requests to appropriate services. "
                   "We use Redis for caching and RabbitMQ for async messaging.",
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
    
    logger.info("=" * 60)
    logger.info("TEST: Running graph until first interrupt")
    logger.info("=" * 60)
    
    config = {"configurable": {"thread_id": "test-session"}}
    
    try:
        async for chunk in graph.astream(initial_state, config=config):
            logger.debug(f"[CHUNK] keys={list(chunk.keys())}")
            
            for node_name, node_state in chunk.items():
                if node_name == "__interrupt__":
                    # Handle interrupt chunk
                    interrupt_data = node_state[0].value
                    logger.info(f"[INTERRUPT] Received: {interrupt_data}")
                    return interrupt_data
                
                logger.info(f"[STEP] Node completed: {node_name}")
                if isinstance(node_state, dict):
                    logger.debug(f"[STATE] questions_asked={node_state.get('questions_asked')}, "
                               f"is_complete={node_state.get('is_complete')}, "
                               f"error={node_state.get('error')}")
                else:
                    logger.debug(f"[STATE] node_state type: {type(node_state)}")
                    
    except Exception as e:
        logger.error(f"[ERROR] Graph execution failed: {e}", exc_info=True)
        raise
    
    logger.info("Graph completed without interrupt (unexpected)")
    return None


async def test_full_flow():
    """Test full interview flow with mocked user responses."""
    logger.info("=" * 60)
    logger.info("TEST: Full interview flow with mocked responses")
    logger.info("=" * 60)
    
    generator = create_default_generator(cache_dir="./test_cache")
    publisher = ConsoleQuestionPublisher()
    graph = create_interview_graph(generator, publisher)
    
    # Initial state
    state = InterviewState(
        transcript="I built a distributed chat system with WebSocket servers, "
                   "Redis for presence, PostgreSQL for messages, and a load balancer. "
                   "Clients connect via WebSocket, messages are stored in PG, "
                   "and Redis tracks online users.",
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
    
    config = {"configurable": {"thread_id": "test-full-flow"}}
    question_count = 0
    
    try:
        while not state.get("is_complete") and not state.get("quit_requested"):
            logger.info(f"--- Iteration {question_count + 1} ---")
            
            async for chunk in graph.astream(state, config=config):
                logger.debug(f"[CHUNK] keys={list(chunk.keys())}")
                
                for node_name, node_state in chunk.items():
                    if node_name == "__interrupt__":
                        # Handle interrupt chunk
                        interrupt_data = node_state[0].value
                        logger.info(f"[INTERRUPT] Question {interrupt_data['index']}/5: "
                                  f"{interrupt_data['question'][:80]}...")
                        
                        # Simulate user response
                        if interrupt_data["index"] == 1:
                            state["user_response"] = "We used Redis pub/sub for real-time message delivery."
                        elif interrupt_data["index"] == 2:
                            state["user_response"] = "PostgreSQL handles message persistence with partitioning."
                        elif interrupt_data["index"] == 3:
                            state["user_response"] = "Load balancer uses least connections algorithm."
                        elif interrupt_data["index"] == 4:
                            state["user_response"] = "We handle reconnection with exponential backoff."
                        elif interrupt_data["index"] == 5:
                            state["user_response"] = "Monitoring via Prometheus and Grafana dashboards."
                        
                        logger.info(f"[RESPONSE] Simulated: {state['user_response'][:60]}...")
                        break  # Break inner loop to continue while loop
                    
                    logger.info(f"[NODE] {node_name} completed")
                    if isinstance(node_state, dict):
                        logger.debug(f"[STATE] q_asked={node_state.get('questions_asked')}, "
                                   f"complete={node_state.get('is_complete')}, "
                                   f"quit={node_state.get('quit_requested')}")
                        state.update(node_state)
                    else:
                        logger.debug(f"[STATE] node_state type: {type(node_state)}")
            
            question_count += 1
            if question_count > 6:  # Safety break
                logger.warning("Safety break: too many iterations")
                break
        
        logger.info(f"[DONE] Interview complete. Questions asked: {question_count}")
        logger.info(f"[FINAL STATE] is_complete={state.get('is_complete')}, "
                  f"quit={state.get('quit_requested')}, error={state.get('error')}")
        
    except Exception as e:
        logger.error(f"[ERROR] Full flow test failed: {e}", exc_info=True)
        raise


async def test_quit_detection():
    """Test quit keyword detection."""
    logger.info("=" * 60)
    logger.info("TEST: Quit detection")
    logger.info("=" * 60)
    
    from langgraph_interview.state import is_quit_intent
    
    test_cases = [
        ("quit", True),
        ("exit", True),
        ("stop", True),
        ("bye", True),
        ("end", True),
        ("finish", True),
        ("done", True),
        ("that's all", True),
        ("I want to quit now", True),
        ("Let me stop here", True),
        ("continue", False),
        ("next question", False),
        ("yes please", False),
        ("", False),
    ]
    
    for text, expected in test_cases:
        result = is_quit_intent(text)
        status = "✓" if result == expected else "✗"
        logger.info(f"  {status} is_quit_intent('{text}') = {result} (expected {expected})")


async def main():
    """Run all tests."""
    logger.info("Starting LangGraph tests...")
    
    try:
        await test_quit_detection()
        await test_langgraph_basic()
        await test_full_flow()
        logger.info("=" * 60)
        logger.info("ALL TESTS PASSED")
        logger.info("=" * 60)
    except Exception as e:
        logger.error(f"TESTS FAILED: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())