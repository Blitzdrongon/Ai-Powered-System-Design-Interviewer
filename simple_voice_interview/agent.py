"""Simple Voice Interview Agent - one-shot pipeline.

Flow:
1. Candidate joins -> agent speaks fixed greeting
2. Opening: silent collection until grace period or finish phrase
3. Start interview -> run LangGraph once -> save 5 questions
4. Question loop: speak each question, collect answer on pause
5. Closing -> publish complete -> trigger evaluator
"""

import asyncio
import json
import inspect
import logging
import os
import sys
import time
import traceback
import uuid
from dataclasses import dataclass, field
from typing import Optional, Set

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from dotenv import load_dotenv
try:
    from livekit import agents, rtc
    from livekit.agents import (
        Agent,
        AgentServer,
        AgentSession,
        JobContext,
        StopResponse,
        TurnHandlingOptions,
        inference,
    )
except ModuleNotFoundError:  # unit tests exercise the pure pipeline without LiveKit
    agents = rtc = None
    class StopResponse(Exception):
        pass
    class Agent:
        def __init__(self, **kwargs):
            pass
    class AgentSession:  # type-only fallback
        pass
    class JobContext:  # type-only fallback
        pass
    class AgentServer:
        def rtc_session(self, **kwargs):
            return lambda fn: fn
    TurnHandlingOptions = inference = None

from .config import config
from .db import (
    init_dbs,
    close_dbs,
    create_session,
    update_session_status,
    save_transcript,
    get_question,
    request_evaluation,
)
from .graph import run_graph
from prob_agent.probe_agent.schemas import DiagramContext

load_dotenv(".env")

logger = logging.getLogger("simple-voice-agent")
logger.setLevel(logging.INFO)
logging.getLogger("aiosqlite").setLevel(logging.WARNING)
logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)


# ═════════════════════════════════════════════════════════════════════════════
# Config & Constants
# ════════════════════════════════════════════════════════════════════════════


def _get_config():
    """Get current config (allows test overrides)."""
    from .config import config as cfg
    return cfg


def get_finish_phrases() -> tuple:
    return _get_config().FINISH_PHRASES


def is_finish_phrase(text: str) -> bool:
    """Check if text matches a finish phrase (whole utterance, case-insensitive)."""
    if not text:
        return False
    normalized = text.lower().strip().rstrip(".,!?")
    return normalized in get_finish_phrases()


# ═════════════════════════════════════════════════════════════════════════════
# Agent State
# ════════════════════════════════════════════════════════════════════════════


@dataclass(slots=True)
class SimpleAgentState:
    session_id: str
    room_name: str
    candidate_identity: str
    phase: str = "idle"  # idle, opening, interviewing, closing, done
    opening_transcript: str = ""
    opening_words: int = 0
    grace_timer_task: Optional[asyncio.Task] = None
    question_index: int = 0
    total_questions: int = 0
    current_question_text: str = ""
    answer_buffer: str = ""
    answer_word_count: int = 0
    answer_pause_timer: Optional[asyncio.Task] = None
    no_answer_timer: Optional[asyncio.Task] = None
    is_speaking: bool = False
    candidate_speaking: bool = False
    last_candidate_stop_time: float = 0
    tasks: Set[asyncio.Task] = field(default_factory=set)
    _started: bool = False
    _ended: bool = False
    _graph_task: Optional[asyncio.Task] = None
    _watchdog_task: Optional[asyncio.Task] = None

    def __post_init__(self):
        self.total_questions = config.TOTAL_QUESTIONS


# ═════════════════════════════════════════════════════════════════════════════
# Speech Helper
# ═════════════════════════════════════════════════════════════════════════════


async def speak_with_timeout(
    session: AgentSession,
    text: str,
    kind: str,
    allow_interruptions: bool = False,
    timeout: Optional[float] = None,
) -> bool:
    """Speak text with timeout. Returns True if completed, False if timed out.
    
    kind: "greeting" | "question" | "closing" | "nudge"
    timeout: max(8, 0.6 s per word + 5) seconds if not specified
    """
    word_count = len(text.split())
    if timeout is None:
        timeout = max(8.0, 0.6 * word_count + 5.0)
    
    speak_start = time.time()
    logger.info(f"[Speak] start kind={kind} words={word_count} timeout={timeout:.1f}s")
    handle = session.say(text, allow_interruptions=allow_interruptions)
    
    try:
        if timeout:
            await asyncio.wait_for(handle, timeout=timeout)
        else:
            await handle
        elapsed = time.time() - speak_start
        logger.info(f"[Speak] done kind={kind} in {elapsed:.1f}s")
        return True
    except asyncio.TimeoutError:
        elapsed = time.time() - speak_start
        logger.error(f"[Speak] TIMEOUT kind={kind} words={word_count} elapsed={elapsed:.1f}s handle_state={getattr(handle, 'state', 'unknown')}")
        return False
    except TypeError:
        # If not directly awaitable, use .wait()
        try:
            if timeout:
                await asyncio.wait_for(handle.wait(), timeout=timeout)
            else:
                await handle.wait()
            elapsed = time.time() - speak_start
            logger.info(f"[Speak] done kind={kind} in {elapsed:.1f}s")
            return True
        except asyncio.TimeoutError:
            elapsed = time.time() - speak_start
            logger.error(f"[Speak] TIMEOUT kind={kind} words={word_count} elapsed={elapsed:.1f}s handle_state={getattr(handle, 'state', 'unknown')}")
            return False
        except Exception as e:
            elapsed = time.time() - speak_start
            logger.exception(f"[Speak] ERROR kind={kind} elapsed={elapsed:.1f}s: {e}")
            return False
    except Exception as e:
        elapsed = time.time() - speak_start
        logger.exception(f"[Speak] ERROR kind={kind} elapsed={elapsed:.1f}s: {e}")
        return False


# ═════════════════════════════════════════════════════════════════════════════
# Task Management
# ════════════════════════════════════════════════════════════════════════════


def schedule_task(state: SimpleAgentState, coro) -> asyncio.Task:
    """Schedule a coroutine and track it for exception logging."""
    task = asyncio.create_task(coro)
    state.tasks.add(task)

    def done_callback(t: asyncio.Task) -> None:
        state.tasks.discard(t)
        try:
            t.result()
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.exception(f"[Task] Unhandled exception: {e}")

    task.add_done_callback(done_callback)
    return task


def cancel_task(task: Optional[asyncio.Task]) -> None:
    """Cancel a task if it exists and isn't done."""
    if task and not task.done():
        task.cancel()


def _is_agent_participant(participant) -> bool:
    """Return whether a LiveKit participant is an agent, tolerating test fakes."""
    kind = getattr(participant, "kind", None)
    participant_kind = getattr(rtc, "ParticipantKind", None)
    agent_kind = getattr(participant_kind, "PARTICIPANT_KIND_AGENT", None)
    return kind == agent_kind or str(kind).lower().endswith("agent")


async def _wait_for_candidate(ctx: JobContext, timeout: float):
    """Wait for the first non-agent participant, including late joins."""
    async def wait_loop():
        while True:
            participant = await ctx.wait_for_participant()
            if not _is_agent_participant(participant):
                return participant
            logger.info("[Join] ignoring agent participant identity=%s", getattr(participant, "identity", "<unknown>"))

    return await asyncio.wait_for(wait_loop(), timeout=timeout)


async def _shutdown_context(ctx: JobContext, reason: str) -> None:
    """Call the documented synchronous shutdown API and support async fakes."""
    result = ctx.shutdown(reason=reason)
    if inspect.isawaitable(result):
        await result


# ═════════════════════════════════════════════════════════════════════════════
# Data Channel Publishing (Real Implementation)
# ══════════════════════════════════════════════════════════════════════════════


async def publish_question_event(state: SimpleAgentState, index: int, text: str, room_ctx: JobContext) -> None:
    """Publish question event to data channel."""
    try:
        payload = json.dumps({
            "type": "question",
            "index": index,
            "total": _get_config().TOTAL_QUESTIONS,
            "text": text,
        }).encode("utf-8")
        await room_ctx.room.local_participant.publish_data(payload, reliable=True, topic="interview.question")
        logger.debug(f"[DataChannel] Published question {index}: {text[:50]}")
    except Exception as e:
        logger.warning(f"[DataChannel] Failed to publish question: {e}")


async def publish_interview_status(state: SimpleAgentState, status: str, room_ctx: JobContext) -> None:
    """Publish interview status to data channel."""
    try:
        payload = json.dumps({
            "type": "interview_complete",
            "status": status,
            "room_name": state.room_name,
        }).encode("utf-8")
        await room_ctx.room.local_participant.publish_data(payload, reliable=True, topic="interview.status")
        logger.debug(f"[DataChannel] Published interview_complete: {status}")
    except Exception as e:
        logger.warning(f"[DataChannel] Failed to publish status: {e}")


# ══════════════════════════════════════════════════════════════════════════════
# Database Helpers (wrappers for async DB calls)
# ═════════════════════════════════════════════════════════════════════════════


async def save_transcript_line(
    state: SimpleAgentState,
    speaker: str,
    kind: str,
    text: str,
    question_index: Optional[int] = None,
) -> None:
    """Save transcript line and publish to data channel."""
    seq = await save_transcript(
        session_id=state.session_id,
        speaker=speaker,
        kind=kind,
        text=text,
        question_index=question_index,
    )
    logger.info(f"[Transcript] seq={seq} {speaker}/{kind} qidx={question_index}: {text[:80]}")


# ═════════════════════════════════════════════════════════════════════════════
# Evaluator Integration
# ═════════════════════════════════════════════════════════════════════════════


async def end_session(state: SimpleAgentState, status: str, room_ctx: JobContext) -> None:
    """Common end-of-interview handler used by all three end paths."""
    if state._ended:
        return

    state._ended = True
    state.phase = "done"

    # Update session status in DB
    await update_session_status(state.session_id, status)

    # Request evaluation
    logger.info(f"[Evaluator] requested session={state.session_id}")
    try:
        await request_evaluation(state.session_id)
    except Exception as e:
        logger.exception(f"[Evaluator] request failed for session={state.session_id}: {e}")

    # Publish interview status
    await publish_interview_status(state, status, room_ctx)

    # Wait 1s for final data packet to flush
    await asyncio.sleep(1.0)

    logger.info(f"[Complete] Session {state.session_id} ended with status={status}")


# ═════════════════════════════════════════════════════════════════════════════
# Opening Phase Logic
# ════════════════════════════════════════════════════════════════════════════


async def handle_opening_transcript(
    state: SimpleAgentState,
    session: AgentSession,
    text: str,
    room_ctx: JobContext,
) -> bool:
    """Process candidate transcript during opening phase.

    Returns True if interview should start.
    """
    if not text:
        return False

    # Accumulate
    if state.opening_transcript:
        state.opening_transcript += " " + text
    else:
        state.opening_transcript = text

    state.opening_words = len(state.opening_transcript.split())
    logger.info(f"[Opening] words={state.opening_words}: {text[:80]}")

    # Save transcript
    await save_transcript_line(state, "candidate", "explanation", text)

    # Check finish phrase
    if is_finish_phrase(text) and state.opening_words >= _get_config().OPENING_MIN_WORDS:
        logger.info("[Opening] Finish phrase detected -> start interview trigger=finish_phrase")
        return True

    # Arm/reset grace timer if we have enough words
    if state.opening_words >= _get_config().OPENING_MIN_WORDS:
        cancel_task(state.grace_timer_task)

        async def grace_timeout():
            try:
                await asyncio.sleep(_get_config().OPENING_GRACE_S)
                # Small buffer to catch late finish phrases
                await asyncio.sleep(1.0)
                if state.phase == "opening" and not state._started:
                    # Check if a finish phrase was received during buffer
                    recent_text = state.opening_transcript.strip().lower().rstrip(".,!?")
                    if recent_text in get_finish_phrases():
                        logger.info("[Opening] Late finish phrase detected during buffer -> start interview trigger=finish_phrase")
                    else:
                        logger.info(f"[Opening] Grace timeout ({_get_config().OPENING_GRACE_S}s) -> start interview trigger=grace")
                    await start_interview(state, session, room_ctx)
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.exception(f"[Opening] Grace timeout error: {e}")

        state.grace_timer_task = schedule_task(state, grace_timeout())
        logger.info(f"[Opening] Grace timer armed ({_get_config().OPENING_GRACE_S}s + 1s buffer)")
    else:
        logger.info(f"[Opening] Need {_get_config().OPENING_MIN_WORDS} words (have {state.opening_words})")

    return False


async def start_interview(state: SimpleAgentState, session: AgentSession, room_ctx: JobContext) -> None:
    """Transition from opening to interviewing: run graph immediately."""
    if state._started or state.phase != "opening":
        return

    state._started = True
    state.phase = "interviewing"
    
    # Only cancel grace_timer_task if it's NOT the current task (avoid self-cancellation)
    current_task = asyncio.current_task()
    if state.grace_timer_task and state.grace_timer_task is not current_task:
        cancel_task(state.grace_timer_task)

    logger.info("[Phase] interviewing - preparing questions")
    await save_transcript_line(state, "interviewer", "system", _get_config().FILLER)
    state.is_speaking = True
    try:
        await speak_with_timeout(session, _get_config().FILLER, kind="filler", allow_interruptions=False)
    finally:
        state.is_speaking = False
    if state._ended:
        return
    logger.info("[Graph] start")
    logger.info("[Graph] initializing (nodes: build_context -> generate_questions -> save_questions)")

    from .probe_context import load_probe_diagram
    diagram_context = await load_probe_diagram(state.room_name)
    if state._ended:
        return

    graph_start = time.time()
    
    # Total timeout for entire graph run (default 25s)
    graph_total_timeout = _get_config().GRAPH_TOTAL_TIMEOUT_S if hasattr(_get_config(), 'GRAPH_TOTAL_TIMEOUT_S') else 25.0
    # Short timeout for individual graph operations
    graph_step_timeout = 8.0

    # Import GraphState and _make_fallback_questions here to avoid UnboundLocalError in nested function
    from .graph import GraphState as _GraphState, _make_fallback_questions as _make_fallback

    async def run_graph_with_timeout() -> _GraphState:
        """Run graph with step timeout and total timeout."""
        # Schedule the graph run
        logger.info("[Graph] start_interview: calling run_graph()")
        graph_task = schedule_task(state, run_graph(
            session_id=state.session_id,
            transcript=state.opening_transcript,
            diagram_context=diagram_context,
        ))
        logger.info(f"[Graph] start_interview: run_graph() task scheduled, waiting for result...")
        
        # Watchdog to log if graph is taking too long
        async def graph_watchdog():
            await asyncio.sleep(4.0)
            if not graph_task.done():
                logger.warning("[Graph] Watchdog: generation taking >4s, candidate waiting...")
        
        watchdog_task = schedule_task(state, graph_watchdog())
        
        try:
            # Total timeout for entire graph run
            logger.info(f"[Graph] start_interview: awaiting graph_task with timeout={graph_total_timeout}s")
            result = await asyncio.wait_for(graph_task, timeout=graph_total_timeout)
            logger.info(f"[Graph] start_interview: graph_task completed successfully")
            return result
        except asyncio.TimeoutError:
            logger.error(f"[Graph] STALLED after {graph_total_timeout}s total - dumping task stack")
            # Dump all task stacks for debugging
            for task in asyncio.all_tasks():
                try:
                    if not task.done():
                        logger.error(f"[TaskDump] {task.get_name() if hasattr(task, 'get_name') else 'unknown'}:")
                        task.print_stack()
                except Exception:
                    pass
            # Cancel the graph task
            graph_task.cancel()
            # Return fallback state
            return _GraphState(
                session_id=state.session_id,
                transcript=state.opening_transcript,
                source="fallback",
                questions=_make_fallback(),
                latency_ms=int((time.time() - graph_start) * 1000),
            )
        except Exception as e:
            logger.exception(f"[Graph] Exception: {e}")
            return _GraphState(
                session_id=state.session_id,
                transcript=state.opening_transcript,
                source="fallback",
                questions=_make_fallback(),
                latency_ms=int((time.time() - graph_start) * 1000),
            )
        finally:
            # Cancel watchdog
            if watchdog_task and not watchdog_task.done():
                cancel_task(watchdog_task)

    # Run graph with total timeout
    logger.info("[Graph] start_interview: calling run_graph_with_timeout()")
    graph_state = await run_graph_with_timeout()
    logger.info(f"[Graph] start_interview: run_graph_with_timeout() returned")

    # If graph_state is None or has no questions, use fallback
    if not graph_state or not graph_state.questions:
        logger.warning("[Graph] No questions generated, using fallback")
        graph_state = _GraphState(
            session_id=state.session_id,
            transcript=state.opening_transcript,
            source="fallback",
            questions=_make_fallback(),
            latency_ms=int((time.time() - graph_start) * 1000),
        )

    # Log questions generated
    if graph_state and graph_state.questions:
        logger.info(
            f"[Questions] source={graph_state.source} latency={graph_state.latency_ms}ms saved={len(graph_state.questions.questions)}"
        )
        for i, q in enumerate(graph_state.questions.questions, 1):
            target = getattr(q, 'target', 'unknown')
            logger.info(f"  Q{i} [{target}] {q.question}")
            logger.debug(f"      rationale={getattr(q, 'rationale', '')} evidence={getattr(q, 'evidence', '')}")

    logger.info(f"[Graph] finished in {time.time() - graph_start:.1f}s")

    # Start question loop
    await run_question_loop(state, session, room_ctx)


# ══════════════════════════════════════════════════════════════════════════════
# Question Loop
# ═════════════════════════════════════════════════════════════════════════════


async def run_question_loop(state: SimpleAgentState, session: AgentSession, room_ctx: JobContext) -> None:
    """Main question loop: ask 5 questions, collect answers on pause."""
    for i in range(1, _get_config().TOTAL_QUESTIONS + 1):
        if state._ended:
            break

        state.question_index = i

        # Read question from DB
        qrow = await get_question(state.session_id, i)
        if not qrow:
            logger.error(f"[Question {i}] Not found in DB!")
            break

        state.current_question_text = qrow.text

        # Speak the exact stored question first; candidate audio during TTS is ignored.
        speak_start = time.time()
        logger.info(f"[Question {i}/{_get_config().TOTAL_QUESTIONS}] speaking: {qrow.text}")
        state.is_speaking = True
        try:
            await speak_with_timeout(session, qrow.text, kind="question", allow_interruptions=False)
        finally:
            state.is_speaking = False

        await save_transcript_line(state, "interviewer", "question", qrow.text, question_index=i)
        await publish_question_event(state, i, qrow.text, room_ctx)

        logger.info(f"[Question {i}/{_get_config().TOTAL_QUESTIONS}] spoken in {time.time() - speak_start:.1f}s")

        # Start answer collection
        await collect_answer(state, session, i, room_ctx)

    # All questions done
    await finish_interview(state, session, room_ctx)


async def collect_answer(state: SimpleAgentState, session: AgentSession, question_index: int, room_ctx: JobContext) -> None:
    """Collect answer for current question.

    Moves to next question when:
    - ANSWER_PAUSE_S seconds of silence after candidate stops speaking, AND
    - answer has at least ANSWER_MIN_WORDS words
    - Timer resets if candidate starts speaking again
    - If no speech at all for NO_ANSWER_TIMEOUT_S -> save "(no answer)"
    """
    state.answer_buffer = ""
    state.answer_word_count = 0
    state.last_candidate_stop_time = 0
    answer_received = False

    # No-answer timeout
    async def no_answer_timeout():
        nonlocal answer_received
        try:
            await asyncio.sleep(_get_config().NO_ANSWER_TIMEOUT_S)
            if state.phase == "interviewing" and state.question_index == question_index and not answer_received:
                logger.info(f"[Answer {question_index}] No answer timeout -> saving '(no answer)'")
                await save_transcript_line(state, "candidate", "answer", "(no answer)", question_index=question_index)
                answer_received = True
                cancel_task(state.answer_pause_timer)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.exception(f"[Answer {question_index}] No-answer timeout error: {e}")

    state.no_answer_timer = schedule_task(state, no_answer_timeout())

    # Pause timer logic
    async def check_pause():
        nonlocal answer_received
        try:
            while state.phase == "interviewing" and state.question_index == question_index and not answer_received:
                await asyncio.sleep(0.2)  # Check every 200ms

                # Only check pause if candidate was speaking and now stopped
                if state.last_candidate_stop_time > 0:
                    elapsed = time.time() - state.last_candidate_stop_time
                    if elapsed >= _get_config().ANSWER_PAUSE_S:
                        # Wait up to ANSWER_FINAL_WAIT_S for a pending final transcript
                        await asyncio.sleep(_get_config().ANSWER_FINAL_WAIT_S)
                        if state.answer_word_count >= _get_config().ANSWER_MIN_WORDS:
                            logger.info(f"[Answer {question_index}] saved words={state.answer_word_count} moved_on=pause")
                            await save_transcript_line(state, "candidate", "answer", state.answer_buffer.strip(), question_index=question_index)
                            answer_received = True
                            cancel_task(state.no_answer_timer)
                            break
                        else:
                            logger.info(f"[Answer {question_index}] Pause but only {state.answer_word_count} words (< {_get_config().ANSWER_MIN_WORDS}), waiting for more speech")
                            # Reset stop time to wait for more
                            state.last_candidate_stop_time = time.time()
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.exception(f"[Answer {question_index}] Pause check error: {e}")

    state.answer_pause_timer = schedule_task(state, check_pause())

    # Wait for answer collection to complete
    while state.phase == "interviewing" and state.question_index == question_index and not answer_received:
        await asyncio.sleep(0.1)

    cancel_task(state.answer_pause_timer)
    cancel_task(state.no_answer_timer)


async def handle_answer_transcript(state: SimpleAgentState, text: str, is_final: bool) -> None:
    """Process candidate transcript during answer collection."""
    if not text or not is_final:
        return

    # Ignore speech before first question is asked (during filler/graph)
    if state.question_index == 0:
        logger.debug(f"[Answer] Ignoring transcript before Q1: {text[:50]}")
        return

    # Ignore speech while agent is speaking
    if state.is_speaking:
        logger.debug(f"[Answer] Ignoring transcript during TTS: {text[:50]}")
        return

    # Handle candidate speaking state based on candidate_speaking flag:
    # - If candidate_speaking is True, they are currently speaking
    # - If candidate_speaking is False and last_candidate_stop_time > 0, they had stopped
    if state.candidate_speaking:
        # Candidate is currently speaking
        state.last_candidate_stop_time = 0
    else:
        # Candidate had stopped speaking, this is a late final transcript
        # Don't reset the stop time - pause timer should continue
        logger.info(f"[Answer {state.question_index}] Final transcript arrived after speech ended, pause timer continues")

    # Accumulate answer
    if state.answer_buffer:
        state.answer_buffer += " " + text
    else:
        state.answer_buffer = text

    state.answer_word_count = len(state.answer_buffer.split())
    logger.info(f"[Answer {state.question_index}] words={state.answer_word_count}: {text[:80]}")


async def handle_candidate_stopped_speaking(state: SimpleAgentState) -> None:
    """Called when candidate stops speaking (user state change)."""
    if state.phase == "interviewing" and state.question_index > 0:
        state.candidate_speaking = False
        state.last_candidate_stop_time = time.time()
        logger.info(f"[Answer {state.question_index}] Candidate stopped speaking, pause timer started")


async def finish_interview(state: SimpleAgentState, session: AgentSession, room_ctx: JobContext) -> None:
    """Speak closing line, update status, publish complete, request evaluation."""
    if state._ended:
        return

    state.phase = "closing"

    # Speak closing
    logger.info("[Complete] Speaking closing line")
    await save_transcript_line(state, "interviewer", "closing", _get_config().CLOSING)
    await speak_with_timeout(session, _get_config().CLOSING, kind="closing", allow_interruptions=False)

    # End session with evaluation
    await end_session(state, "completed", room_ctx)


# ══════════════════════════════════════════════════════════════════════════════
# LiveKit Agent
# ════════════════════════════════════════════════════════════════════════════


async def monitor_audio_input(audio, session_id):
    """Observe transport without consuming, changing, or recording audio frames."""
    frames = 0
    peak = 0
    last_log = 0.0
    async for frame in audio:
        frames += 1
        peak = max(peak, max((abs(sample) for sample in frame.data), default=0))
        now = time.monotonic()
        if frames == 1 or now - last_log >= 5:
            logger.info("[Audio] input_frames=%d peak=%d session=%s", frames, peak, session_id)
            last_log = now
            peak = 0
        yield frame


class SimpleInterviewAgent(Agent):
    """Simple interview agent - no LLM tools, fixed flow."""

    def __init__(self, state: SimpleAgentState):
        self.state = state
        super().__init__(instructions="")  # No LLM instructions needed

    async def on_user_turn_completed(self, turn_ctx, new_message) -> None:
        """Override to prevent LLM from ever speaking."""
        raise StopResponse()

    def stt_node(self, audio, model_settings):
        return Agent.default.stt_node(self, monitor_audio_input(audio, self.state.session_id), model_settings)


# ═════════════════════════════════════════════════════════════════════════════
# Main Session Handler
# ════════════════════════════════════════════════════════════════════════════


server = AgentServer()


@server.rtc_session(agent_name="interview-agent")
async def simple_voice_agent_session(ctx: JobContext):
    """Main agent session handler for the simple pipeline."""
    session_id = f"{ctx.room.name}-{uuid.uuid4().hex[:8]}"
    logger.info(f"Session starting: {session_id}")

    # Initialize databases
    await init_dbs()

    # Startup logging
    config.log_startup()
    try:
        from langgraph.graph import StateGraph
        logger.info("[Startup] LangGraph import OK")
    except Exception as e:
        logger.error(f"[Startup] LangGraph import FAILED: {e}")
        traceback.print_exc()
    try:
        from prob_agent.probe_agent.agent import ProbeGenerator
        import os
        groq_keys = os.getenv("GROQ_API_KEYS", "").split(",")
        groq_keys = [k.strip() for k in groq_keys if k.strip()]
        logger.info(f"[Startup] ProbeGenerator import OK model={os.getenv('GROQ_MODEL', 'qwen/qwen3.8-27b')} keys={len(groq_keys)} gen_timeout={_get_config().GEN_TIMEOUT_S}s")
    except Exception as e:
        logger.error(f"[Startup] ProbeGenerator import FAILED: {e}")
        traceback.print_exc()

    # Connect to the room first (LiveKit 1.8.x requirement)
    await ctx.connect()
    logger.info(f"[Join] Connected to room {ctx.room.name}")

    # Wait for a candidate participant to join (non-agent)
    candidate_identity = None
    try:
        logger.info(f"[Join] waiting for candidate (timeout={_get_config().CANDIDATE_WAIT_S}s)")
        participant = await _wait_for_candidate(ctx, _get_config().CANDIDATE_WAIT_S)
        candidate_identity = participant.identity
        logger.info(f"[Join] Candidate joined identity={candidate_identity}")
    except asyncio.TimeoutError:
        logger.error("[Join] no candidate joined within %ss session=%s; shutting down", _get_config().CANDIDATE_WAIT_S, session_id)
        await _shutdown_context(ctx, "candidate_timeout")
        await close_dbs()
        return
    except RuntimeError as exc:
        # LiveKit's participant helper raises these when the room closes during
        # the wait (for example a cancelled join or worker shutdown).
        if str(exc) not in {"room disconnected while waiting for participant", "room is not connected"}:
            raise
        logger.info("[Join] room disconnected before candidate joined session=%s; shutting down", session_id)
        await _shutdown_context(ctx, "room_disconnected_before_candidate")
        await close_dbs()
        return

    # Create session in transcription DB
    await create_session(session_id, ctx.room.name)

    # Voice pipeline - NO LLM (we override on_user_turn_completed)
    # Use inference.TurnDetector() instead of deprecated MultilingualModel
    session = AgentSession(
        stt=inference.STT(model="assemblyai/universal-3-5-pro", language="en"),
        llm=inference.LLM(model="google/gemma-4-31b-it", extra_kwargs={"max_completion_tokens": 1}),
        tts=inference.TTS(model="fishaudio/s2.1-pro", voice="fa4c9eb3dccc4806b382b40d61c6b10a"),
        turn_handling=TurnHandlingOptions(turn_detection=inference.TurnDetector()),
    )

    # Agent state
    state = SimpleAgentState(
        session_id=session_id,
        room_name=ctx.room.name,
        candidate_identity=candidate_identity,
    )

    agent = SimpleInterviewAgent(state)
    agent._session = session  # For access in handlers

    # ── Setup event handlers ──

    # Transcript handler (final transcripts only)
    @session.on("error")
    def on_voice_error(event):
        error = getattr(event, "error", None)
        logger.error("[Audio] pipeline_error source=%s type=%s recoverable=%s",
                     type(getattr(event, "source", None)).__name__,
                     getattr(error, "type", type(error).__name__), getattr(error, "recoverable", None))

    @ctx.room.on("track_subscribed")
    def on_audio_subscribed(track, publication, participant):
        if participant.identity == candidate_identity:
            logger.info("[Audio] candidate track subscribed kind=%s source=%s muted=%s",
                        getattr(track, "kind", None), getattr(publication, "source", None),
                        getattr(publication, "muted", None))

    @ctx.room.on("track_subscription_failed")
    def on_audio_subscription_failed(participant, track_sid, error):
        logger.error("[Audio] subscription_failed participant=%s track=%s error=%s",
                     participant.identity, track_sid, error)

    @session.on("user_input_transcribed")
    def on_user_transcript(event):
        logger.info("[Audio] STT received final=%s chars=%d phase=%s session=%s",
                    getattr(event, "is_final", False), len(getattr(event, "transcript", "")), state.phase, session_id)
        if not getattr(event, "is_final", False):
            return
        text = getattr(event, "transcript", "").strip()
        if not text:
            return

        if state.phase == "opening":
            result = schedule_task(state, handle_opening_transcript(state, session, text, ctx))
            # Check if interview should start immediately
            def check_start(t):
                try:
                    should_start = t.result()
                    if should_start and not state._started:
                        logger.info("[Opening] starting interview trigger=finish_phrase")
                        # Use schedule_task instead of create_task for proper exception logging
                        schedule_task(state, start_interview(state, session, ctx))
                except Exception as e:
                    logger.exception("[Opening] check_start error: %s", e)
            result.add_done_callback(check_start)
        elif state.phase == "interviewing":
            schedule_task(state, handle_answer_transcript(state, text, True))

    # User state change (speaking/listening)
    @session.on("user_state_changed")
    def on_user_state(event):
        # event has: old_state, new_state
        # We care about transition TO speaking and FROM speaking
        new_state = getattr(event, "new_state", None)
        logger.info("[Audio] user_state=%s phase=%s session=%s", new_state, state.phase, session_id)
        if new_state == "speaking":
            state.candidate_speaking = True
            state.last_candidate_stop_time = 0
        elif new_state in ("listening", "idle") and state.candidate_speaking:
            schedule_task(state, handle_candidate_stopped_speaking(state))

    # Data channel handler
    @ctx.room.on("data_received")
    def on_data(packet):
        try:
            msg = json.loads(packet.data.decode())
            # Accept EITHER packet.topic == "interview.control" OR JSON topic field
            json_topic = msg.get("topic")
            packet_topic = getattr(packet, "topic", None)
            topic_match = packet_topic == "interview.control" or json_topic == "interview.control"
            
            sender_identity = getattr(packet.participant, "identity", None)
            logger.debug(f"[Control] data packet topic={packet_topic} json_topic={json_topic} type={msg.get('type')} sender={sender_identity}")
            
            if (topic_match
                and msg.get("type") == "quit"
                and sender_identity == candidate_identity):
                logger.info("[Control] Quit received")
                schedule_task(state, handle_quit(state, session, ctx))
        except Exception as e:
            logger.warning(f"Data channel error: {e}")

    # Participant disconnect
    @ctx.room.on("participant_disconnected")
    def on_disconnect(p):
        logger.info(f"[LiveKit] Disconnected: {p.identity}")
        if p.identity == candidate_identity:
            schedule_task(state, handle_disconnect(state, session, ctx))

    # Start session
    try:
        await session.start(room=ctx.room, agent=agent)
        publications = getattr(participant, "track_publications", {})
        for publication in publications.values():
            logger.info("[Audio] candidate published source=%s muted=%s subscribed=%s",
                        getattr(publication, "source", None), getattr(publication, "muted", None),
                        getattr(publication, "subscribed", None))
    except Exception as e:
        logger.exception(f"Failed to start session {session_id}: {e}")
        return

    # ─── PHASE 1: GREETING ───
    state.phase = "opening"
    logger.info("[Greeting] Speaking...")
    await save_transcript_line(state, "interviewer", "greeting", _get_config().GREETING)
    await speak_with_timeout(session, _get_config().GREETING, kind="greeting", allow_interruptions=False)
    logger.info("[Opening] Waiting for explanation...")

    # Wait for interview to complete or disconnect
    try:
        while state.phase != "done":
            await asyncio.sleep(1)
    except asyncio.CancelledError:
        logger.info(f"Session {session_id} cancelled")
    except Exception as e:
        logger.exception(f"Session {session_id} error: {e}")
    finally:
        # Cleanup
        for task in list(state.tasks):
            cancel_task(task)
        await close_dbs()
        logger.info(f"Session {session_id} ended")


async def handle_quit(state: SimpleAgentState, session: AgentSession, ctx: JobContext) -> None:
    """Handle quit button from candidate."""
    logger.info("[Control] Quit received")
    status = "abandoned" if state.question_index == 0 else "completed"
    await end_session(state, status, ctx)


async def handle_disconnect(state: SimpleAgentState, session: AgentSession, ctx: JobContext) -> None:
    """Handle candidate disconnect."""
    logger.info("[Control] Candidate disconnected")
    status = "abandoned" if state.question_index == 0 else "completed"
    await end_session(state, status, ctx)


# ══════════════════════════════════════════════════════════════════════════════
# Entry Point
# ════════════════════════════════════════════════════════════════════════════


if __name__ == "__main__":
    import os
    livekit_url = os.getenv("LIVEKIT_URL", "Not configured")
    print("\n" + "="*60)
    print("Simple Voice Interview Agent Starting...")
    print("="*60)
    print(f"LiveKit URL: {livekit_url}")
    print("Token Server: http://localhost:8081/token?room=<room>&username=<user>")
    print("Connect at: https://meet.livekit.io")
    print("="*60 + "\n")
    agents.cli.run_app(server)
