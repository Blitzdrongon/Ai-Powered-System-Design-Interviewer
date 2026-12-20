"""
LiveKit Voice Agent with LangGraph Interview Integration.

Workflow: STT -> Vision (if diagram) -> Probe Agent (5 questions via interrupt) -> TTS

cd "D:\ai-powered system design interviewer and evl project\voice_agent_livekit"
& "D:\ai-powered system design interviewer and evl project\.venv\Scripts\python.exe" agent.py dev
"""

from requests import session
import sys
import os
import logging
import asyncio
from typing import Optional

# Add project root to Python path for langgraph_interview import
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from dotenv import load_dotenv
from livekit import agents
from livekit.agents import (
    Agent,
    AgentSession,
    AgentServer,
    TurnHandlingOptions,
    inference,
    JobContext,
)

from prompts import SYSTEM_INSTRUCTIONS
from langgraph_interview import (
    create_interview_graph,
    create_default_generator,
    LiveKitQuestionPublisher,
    InterviewState,
)

# Load .env.local (LiveKit CLI convention) then .env as fallback
load_dotenv(".env.local")
load_dotenv(".env")

logger = logging.getLogger("voice-agent")
logger.setLevel(logging.INFO)


# ---------------------------------------------------------------------------
# Agent definition
# ---------------------------------------------------------------------------

class InterviewAssistant(Agent):
    """Interview assistant that runs the LangGraph workflow."""
    
    def __init__(self) -> None:
        super().__init__(instructions=SYSTEM_INSTRUCTIONS)
        # Initialize LangGraph components
        self._graph = None
        self._graph_state: Optional[InterviewState] = None
    
    def _init_graph(self, session: AgentSession, ctx: JobContext):
        """Initialize the LangGraph with LiveKit publisher."""
        generator = create_default_generator()
        publisher = LiveKitQuestionPublisher(session, ctx)
        self._graph = create_interview_graph(generator, publisher)
        
        # Initial state
        self._graph_state = InterviewState(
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


# ---------------------------------------------------------------------------
# Agent server & session wiring
# ---------------------------------------------------------------------------

server = AgentServer()


@server.rtc_session(agent_name="interview-agent")
async def voice_agent_session(ctx: JobContext):
    """
    Called when a participant joins the LiveKit room.
    Runs the LangGraph interview workflow.
    """
    
    # -- Build the voice pipeline session --
    session = AgentSession(
        # STT: AssemblyAI via LiveKit Inference
        stt=inference.STT(
            model="assemblyai/universal-3-5-pro",
            language="en",
        ),
        # LLM: Groq (gemma-4-31b-it) via LiveKit Inference
        llm=inference.LLM(
            model="google/gemma-4-31b-it",
            extra_kwargs={"max_completion_tokens": 1000}
        ),
        # TTS: Fish Audio via LiveKit Inference
        tts=inference.TTS(
            model="fishaudio/s2.1-pro",
            voice="fa4c9eb3dccc4806b382b40d61c6b10a",
        ),
        # Turn detection via LiveKit Inference
        turn_handling=TurnHandlingOptions(
            turn_detection=inference.TurnDetector(),
        ),
    )
    
    # -- Create agent and initialize graph --
    agent = InterviewAssistant()
    agent._init_graph(session, ctx)
    
    # -- Event handlers --
    @session.on("user_input_transcribed")
    def on_transcript(event):
        """Handle STT transcripts - feed to LangGraph."""
        is_final = getattr(event, "is_final", None)
        transcript = getattr(event, "transcript", str(event))
        
        if not is_final:
            return  # Only process final transcripts
        
        logger.info(f"[STT FINAL] {transcript}")
        
        if agent._graph_state and not agent._graph_state.get("is_complete"):
            # Update transcript and run graph step
            agent._graph_state["transcript"] = transcript
            if "messages" not in agent._graph_state:
                agent._graph_state["messages"] = []
            agent._graph_state["messages"].append(
                {"role": "user", "content": transcript}
            )
            
            # Run graph step asynchronously
            asyncio.create_task(_run_graph_step(agent, session))
    
    @session.on("agent_speech_committed")
    def on_agent_speech(event):
        """Log the agent's committed speech."""
        content = getattr(event, "content", str(event))
        logger.info(f"[AGENT] {content}")
    
    @session.on("participant_disconnected")
    def on_participant_disconnected(participant):
        """Handle participant disconnect as quit signal."""
        logger.info(f"[LiveKit] Participant disconnected: {participant.identity}")
        if agent._graph_state:
            agent._graph_state["quit_requested"] = True
            agent._graph_state["is_complete"] = True
    
    # -- Start the session --
    await session.start(room=ctx.room, agent=agent)
    
    # -- Generate initial greeting --
    await session.generate_reply(
        instructions="Greet the candidate warmly. Tell them this is a system design "
        "interview. Ask them to describe a system they've designed, and if they have "
        "a diagram they can share it (we'll analyze it). Keep it brief."
        "and don't mention any thing like connectivity test. "
    )
    
    logger.info("Interview agent session started — waiting for participant.")


async def _run_graph_step(agent: InterviewAssistant, session: AgentSession):
    """Run one step of the LangGraph workflow."""
    if not agent._graph or not agent._graph_state:
        return
    
    try:
        # Check if we're waiting for user response (after interrupt)
        if (agent._graph_state.get("current_question") 
            and agent._graph_state.get("user_response") is None):
            # We're in the middle of a question - wait for user response
            # The response will come via on_transcript when user speaks
            return
        
        # Run graph until next interrupt or completion
        config = {"configurable": {"thread_id": "interview-session"}}
        
        async for chunk in agent._graph.astream(agent._graph_state, config=config):
            for node_name, node_state in chunk.items():
                agent._graph_state.update(node_state)
                
                # Check for interrupt (question to ask)
                if "__interrupt__" in chunk:
                    interrupt_data = chunk["__interrupt__"][0].value
                    logger.info(f"[Graph] Interrupt at {node_name}: {interrupt_data}")
                    # The publisher already sent to TTS in probe_ask_next_node
                    # Just wait for user response via on_transcript
                    return
                
                # Check for completion
                if node_state.get("is_complete") or node_name == "end":
                    logger.info("[Graph] Interview complete")
                    await session.generate_reply(
                        instructions="Thank the candidate for their time and end the interview politely."
                    )
                    return
                    
    except Exception as e:
        logger.error(f"[Graph] Error running workflow: {e}")
        agent._graph_state["error"] = str(e)


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    agents.cli.run_app(server)