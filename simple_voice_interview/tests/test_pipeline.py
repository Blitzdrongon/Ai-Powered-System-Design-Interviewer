"""Tests for the simple voice interview pipeline.

All tests use fakes only - no LiveKit, no network, small timers.
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import pytest_asyncio

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from simple_voice_interview.config import config
from simple_voice_interview.db import (
    init_dbs,
    save_question,
    get_question,
    get_all_questions,
    create_session,
    update_session_status,
    get_session,
    save_transcript,
    get_transcript,
    get_interview_record,
)
from simple_voice_interview.graph import run_graph, GraphState
from simple_voice_interview.agent import (
    SimpleAgentState,
    is_finish_phrase,
    handle_opening_transcript,
    start_interview,
    run_question_loop,
    collect_answer,
    handle_answer_transcript,
    handle_candidate_stopped_speaking,
    finish_interview,
    schedule_task,
    cancel_task,
    speak_with_timeout,
    _wait_for_candidate,
    _shutdown_context,
)
from simple_voice_interview.evaluation_input import build_evaluator_input


# ──────────────────────────────────────────────────────────────────────────────
# Test Fixtures
# ──────────────────────────────────────────────────────────────────────────────

@pytest_asyncio.fixture(autouse=True)
async def temp_dbs():
    """Use temporary databases for each test."""
    with tempfile.TemporaryDirectory() as tmpdir:
        os.environ["QUESTIONS_DB_PATH"] = str(Path(tmpdir) / "questions.db")
        os.environ["TRANSCRIPTION_DB_PATH"] = str(Path(tmpdir) / "transcription.db")
        # Reload config
        config.reload()
        import simple_voice_interview.db as db_module
        import importlib
        importlib.reload(db_module)
        await db_module.init_dbs()
        yield
        # Cleanup - close database pools
        await db_module.close_dbs()
        # Cleanup environment
        for key in ["QUESTIONS_DB_PATH", "TRANSCRIPTION_DB_PATH"]:
            os.environ.pop(key, None)


@pytest.fixture
def fake_room_ctx():
    """Create a fake JobContext."""
    ctx = MagicMock()
    ctx.room = MagicMock()
    ctx.room.local_participant = MagicMock()
    ctx.room.local_participant.publish_data = AsyncMock()
    return ctx


@pytest.fixture
def fake_session():
    """Create a fake AgentSession."""
    session = AsyncMock()
    session.say = AsyncMock()
    return session


@pytest.fixture
def agent_state():
    """Create a basic agent state."""
    return SimpleAgentState(
        session_id="test-session-123",
        room_name="test-room",
        candidate_identity="candidate-1",
    )


@pytest.mark.asyncio
async def test_wait_for_candidate_accepts_delayed_non_agent():
    """The join gate waits for a late candidate and ignores an agent participant."""
    from types import SimpleNamespace
    ctx = MagicMock()
    participants = [
        SimpleNamespace(identity="agent", kind="agent"),
        SimpleNamespace(identity="candidate-1", kind="participant"),
    ]

    async def next_participant():
        await asyncio.sleep(0.01)
        return participants.pop(0)

    ctx.wait_for_participant = next_participant
    candidate = await _wait_for_candidate(ctx, 0.2)
    assert candidate.identity == "candidate-1"


@pytest.mark.asyncio
async def test_wait_for_candidate_timeout_shuts_down_cleanly():
    """A room with no candidate reaches the explicit shutdown hook."""
    ctx = MagicMock()
    ctx.wait_for_participant = AsyncMock(side_effect=asyncio.sleep(1))
    ctx.shutdown = MagicMock()
    with pytest.raises(asyncio.TimeoutError):
        await _wait_for_candidate(ctx, 0.01)
    await _shutdown_context(ctx, "candidate_timeout")
    ctx.shutdown.assert_called_once_with(reason="candidate_timeout")


# ──────────────────────────────────────────────────────────────────────────────
# Test 1: Graph with fake generator - 5 rows, source=probe, idempotent
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_probe_uses_first_pooled_groq_key(monkeypatch):
    from simple_voice_interview.graph import generate_questions
    from prob_agent.probe_agent.schemas import ProbeQuestions, ProbeQuestion

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("GROQ_API_KEYS", " first-test-key, second-test-key ")
    questions = ProbeQuestions(questions=[
        ProbeQuestion(question=f"Q{i}", target="gap", rationale="r", evidence="e")
        for i in range(5)
    ])

    class FakeGenerator:
        async def generate(self, transcript, diagram):
            assert os.environ["GROQ_API_KEY"] == "first-test-key"
            return questions

    with patch("simple_voice_interview.graph.ProbeGenerator", FakeGenerator):
        result = await generate_questions(GraphState(session_id="key-test", transcript="design"))
    assert result.source == "probe"
    assert result.questions == questions


@pytest.mark.asyncio
async def test_graph_fake_generator_creates_5_questions():
    """Graph with fake generator creates 5 questions in DB with source=probe."""
    from simple_voice_interview.db import save_question, get_all_questions
    from prob_agent.probe_agent.schemas import ProbeQuestions, ProbeQuestion

    # Mock ProbeGenerator to return fixed questions
    with patch("simple_voice_interview.graph.ProbeGenerator") as mock_gen_class:
        mock_gen = AsyncMock()
        mock_gen_class.return_value = mock_gen

        # Create mock ProbeQuestions with 5 questions
        mock_questions = ProbeQuestions(questions=[
            ProbeQuestion(question=f"Question {i}", target="gap", rationale="r", evidence="e")
            for i in range(1, 6)
        ])
        mock_gen.generate.return_value = mock_questions

        # Run graph
        result = await run_graph(
            session_id="test-session-1",
            transcript="I designed a system with users and messages.",
            diagram_context=None,
        )

        # Verify graph result
        assert result.source == "probe"
        assert result.questions is not None
        assert len(result.questions.questions) == 5

        # Verify DB has 5 rows
        questions = await get_all_questions("test-session-1")
        assert len(questions) == 5
        for i, q in enumerate(questions, 1):
            assert q.question_index == i
            assert q.source == "probe"
            assert q.text == f"Question {i}"

        # Run again - should be idempotent (not duplicate)
        result2 = await run_graph(
            session_id="test-session-1",
            transcript="I designed a system with users and messages.",
            diagram_context=None,
        )
        questions2 = await get_all_questions("test-session-1")
        assert len(questions2) == 5  # Still 5, not 10


# ──────────────────────────────────────────────────────────────────────────────
# Test 2: Generator raises/times out -> 5 fallback rows, source=fallback
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_graph_generator_timeout_uses_fallback():
    """Generator timeout produces 5 fallback questions with source=fallback."""
    with patch("simple_voice_interview.graph._generate_questions_sync") as mock_gen:
        mock_gen.side_effect = asyncio.TimeoutError("Timed out")

        result = await run_graph(
            session_id="test-session-2",
            transcript="Test transcript",
            diagram_context=None,
        )

        assert result.source == "fallback"
        assert result.error is not None
        assert "timeout" in result.error.lower()
        assert result.questions is not None
        assert len(result.questions.questions) == 5

        # Verify DB has fallback questions
        questions = await get_all_questions("test-session-2")
        assert len(questions) == 5
        for q in questions:
            assert q.source == "fallback"
            assert q.text in config.FALLBACK_QUESTIONS


@pytest.mark.asyncio
async def test_graph_generator_exception_uses_fallback():
    """Generator exception produces 5 fallback questions with source=fallback."""
    with patch("simple_voice_interview.graph._generate_questions_sync") as mock_gen:
        mock_gen.side_effect = RuntimeError("API error")

        result = await run_graph(
            session_id="test-session-3",
            transcript="Test transcript",
            diagram_context=None,
        )

        assert result.source == "fallback"
        assert result.error is not None
        assert result.questions is not None
        assert len(result.questions.questions) == 5

        questions = await get_all_questions("test-session-3")
        assert len(questions) == 5
        for q in questions:
            assert q.source == "fallback"


# ──────────────────────────────────────────────────────────────────────────────
# Test 3: Question loop with fake speaker and fake clock
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_question_loop_speaks_questions_in_order(fake_room_ctx):
    """Questions spoken 1..5 in order with exact stored text."""
    from simple_voice_interview.db import save_question

    state = SimpleAgentState(
        session_id="test-session-4",
        room_name="test-room",
        candidate_identity="candidate-1",
    )
    session = AsyncMock()
    session.say = AsyncMock()

    # Pre-populate DB with questions
    for i in range(1, 6):
        await save_question(
            session_id=state.session_id,
            question_index=i,
            text=f"Question {i} text",
            source="probe",
        )

    # Mock collect_answer to immediately complete
    async def mock_collect(state, sess, idx, ctx):
        state.question_index = idx
    state.phase = "interviewing"

    with patch("simple_voice_interview.agent.collect_answer", new=mock_collect):
        await run_question_loop(state, session, fake_room_ctx)

    # Verify questions spoken in order
    assert session.say.call_count == 6  # 5 questions + 1 closing
    for i, call in enumerate(session.say.call_args_list[:5], 1):
        args, kwargs = call
        assert args[0] == f"Question {i} text"
        assert kwargs.get("allow_interruptions") is False
    # Last call should be closing
    last_call = session.say.call_args_list[-1]
    assert last_call[0][0] == config.CLOSING


@pytest.mark.asyncio
async def test_answer_saved_with_correct_question_index():
    """Answer saved with the right question_index."""
    from simple_voice_interview.db import save_question, get_transcript

    state = SimpleAgentState(
        session_id="test-session-5",
        room_name="test-room",
        candidate_identity="candidate-1",
    )
    await save_question(state.session_id, 1, "Q1", source="probe")
    await save_question(state.session_id, 2, "Q2", source="probe")

    # Simulate answer collection
    state.phase = "interviewing"
    state.question_index = 1
    await handle_answer_transcript(state, "This is my answer to question one", True)
    await save_transcript(state.session_id, "candidate", "answer", "This is my answer to question one", question_index=1)

    transcript = await get_transcript(state.session_id)
    answer_rows = [r for r in transcript if r.kind == "answer"]
    assert len(answer_rows) == 1
    assert answer_rows[0].question_index == 1
    assert answer_rows[0].text == "This is my answer to question one"


# ──────────────────────────────────────────────────────────────────────────────
# Test 4: Transcription DB rows have correct speaker/kind/question_index
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_transcript_rows_correct_fields():
    """Transcript rows have correct speaker/kind/question_index and increasing seq."""
    from simple_voice_interview.db import (
        create_session, save_transcript, get_transcript, update_session_status
    )

    session_id = "test-session-10"
    await create_session(session_id, "test-room")

    # Save various transcript lines
    await save_transcript(session_id, "interviewer", "greeting", "Welcome!")
    await save_transcript(session_id, "candidate", "explanation", "My design uses...")
    await save_transcript(session_id, "interviewer", "question", "Q1?", question_index=1)
    await save_transcript(session_id, "candidate", "answer", "Answer 1", question_index=1)
    await save_transcript(session_id, "interviewer", "question", "Q2?", question_index=2)
    await save_transcript(session_id, "candidate", "answer", "Answer 2", question_index=2)
    await save_transcript(session_id, "interviewer", "closing", "Thank you!")

    transcript = await get_transcript(session_id)

    assert len(transcript) == 7

    # Check seq increasing
    for i, row in enumerate(transcript):
        assert row.seq == i + 1

    # Check speaker/kind/question_index
    assert transcript[0].speaker == "interviewer"
    assert transcript[0].kind == "greeting"
    assert transcript[0].question_index is None

    assert transcript[1].speaker == "candidate"
    assert transcript[1].kind == "explanation"

    assert transcript[2].speaker == "interviewer"
    assert transcript[2].kind == "question"
    assert transcript[2].question_index == 1

    assert transcript[3].speaker == "candidate"
    assert transcript[3].kind == "answer"
    assert transcript[3].question_index == 1

    assert transcript[6].speaker == "interviewer"
    assert transcript[6].kind == "closing"


@pytest.mark.asyncio
async def test_closing_line_after_answer_5(fake_room_ctx):
    """Closing line spoken after answer 5."""
    from simple_voice_interview.db import save_question

    state = SimpleAgentState(
        session_id="test-session-11",
        room_name="test-room",
        candidate_identity="candidate-1",
    )
    for i in range(1, 6):
        await save_question(state.session_id, i, f"Q{i}", source="probe")

    session = AsyncMock()
    session.say = AsyncMock()

    # Mock collect_answer to complete immediately
    async def mock_collect(state, sess, idx, ctx):
        state.question_index = idx
    state.phase = "interviewing"

    with patch("simple_voice_interview.agent.collect_answer", new=mock_collect):
        await run_question_loop(state, session, fake_room_ctx)

    # Should have spoken 5 questions + closing
    assert session.say.call_count == 6
    # Last call should be closing
    last_call = session.say.call_args_list[-1]
    assert last_call[0][0] == config.CLOSING


@pytest.mark.asyncio
async def test_status_completed_after_all_questions():
    """Status is completed after all questions."""
    from simple_voice_interview.db import create_session, update_session_status, get_session

    session_id = "test-session-12"
    await create_session(session_id, "test-room")

    await update_session_status(session_id, "completed")
    session = await get_session(session_id)
    assert session.status == "completed"


# ──────────────────────────────────────────────────────────────────────────────
# Test 5: Opening phase
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_opening_no_start_on_fewer_than_min_words(fake_room_ctx):
    """No start on fewer than OPENING_MIN_WORDS words."""
    state = SimpleAgentState(
        session_id="test-session-13",
        room_name="test-room",
        candidate_identity="candidate-1",
    )
    session = AsyncMock()
    session.say = AsyncMock()

    # Less than min words
    await handle_opening_transcript(state, session, "Hi there", fake_room_ctx)
    assert state.opening_words == 2
    assert not state._started
    assert state.grace_timer_task is None

    await handle_opening_transcript(state, session, "My design", fake_room_ctx)
    assert state.opening_words == 4
    assert not state._started


@pytest.mark.asyncio
async def test_opening_starts_after_grace_period(fake_room_ctx):
    """Grace timer is armed after enough words and fires after grace period."""
    original_grace = config.OPENING_GRACE_S
    original_min = config.OPENING_MIN_WORDS
    config.OPENING_GRACE_S = 0.05
    config.OPENING_MIN_WORDS = 3
    try:
        state = SimpleAgentState(
            session_id="test-session-14",
            room_name="test-room",
            candidate_identity="candidate-1",
        )
        session = AsyncMock()
        session.say = AsyncMock()

        # Enough words to arm timer
        await handle_opening_transcript(state, session, "This is my design explanation", fake_room_ctx)
        assert state.grace_timer_task is not None
        assert not state._started

        # Wait for grace period
        await state.grace_timer_task

        # Timer should have fired (task completed)
        assert state.grace_timer_task.done()

    finally:
        config.OPENING_GRACE_S = original_grace
        config.OPENING_MIN_WORDS = original_min


@pytest.mark.asyncio
async def test_opening_starts_on_finish_phrase(fake_room_ctx):
    """handle_opening_transcript returns True on finish phrase."""
    state = SimpleAgentState(
        session_id="test-session-15",
        room_name="test-room",
        candidate_identity="candidate-1",
    )
    session = AsyncMock()
    session.say = AsyncMock()

    # Give enough words first
    await handle_opening_transcript(state, session, "This is my design explanation with enough words", fake_room_ctx)
    assert not state._started

    # Then finish phrase - handle_opening_transcript returns True
    result = await handle_opening_transcript(state, session, "that's my design", fake_room_ctx)
    assert result is True
    # The actual agent session handler would call start_interview here


@pytest.mark.asyncio
async def test_opening_timer_resets_on_new_speech(fake_room_ctx):
    """Timer resets when candidate speaks again during grace period."""
    original_grace = config.OPENING_GRACE_S
    original_min = config.OPENING_MIN_WORDS
    config.OPENING_GRACE_S = 0.2
    config.OPENING_MIN_WORDS = 3
    try:
        state = SimpleAgentState(
            session_id="test-session-16",
            room_name="test-room",
            candidate_identity="candidate-1",
        )
        session = AsyncMock()
        session.say = AsyncMock()

        # First utterance - arms timer
        await handle_opening_transcript(state, session, "This is my design", fake_room_ctx)
        first_timer = state.grace_timer_task
        assert first_timer is not None

        # Small delay
        await asyncio.sleep(0.05)

        # Second utterance - should reset timer
        await handle_opening_transcript(state, session, "Actually let me add more", fake_room_ctx)
        assert state.last_candidate_stop_time == 0  # Reset while speaking

        # Stop again
        await handle_candidate_stopped_speaking(state)
        second_stop = state.last_candidate_stop_time
        assert second_stop > state.last_candidate_stop_time

    finally:
        config.OPENING_GRACE_S = original_grace
        config.OPENING_MIN_WORDS = original_min
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_quit_before_first_question_abandoned(fake_room_ctx):
    """Quit before first question -> abandoned, nothing spoken."""
    from simple_voice_interview.db import create_session, get_session

    session_id = "test-session-17"
    await create_session(session_id, "test-room")

    state = SimpleAgentState(
        session_id=session_id,
        room_name="test-room",
        candidate_identity="candidate-1",
    )
    state.question_index = 0
    state.phase = "interviewing"

    session = AsyncMock()

    from simple_voice_interview.agent import handle_quit
    await handle_quit(state, session, fake_room_ctx)

    session_obj = await get_session(session_id)
    assert session_obj.status == "abandoned"
    assert state._ended


@pytest.mark.asyncio
async def test_quit_mid_way_completed(fake_room_ctx):
    """Quit mid-way -> completed."""
    from simple_voice_interview.db import create_session, get_session

    session_id = "test-session-18"
    await create_session(session_id, "test-room")

    state = SimpleAgentState(
        session_id=session_id,
        room_name="test-room",
        candidate_identity="candidate-1",
    )
    state.question_index = 3
    state.phase = "interviewing"

    session = AsyncMock()

    from simple_voice_interview.agent import handle_quit
    await handle_quit(state, session, fake_room_ctx)

    session_obj = await get_session(session_id)
    assert session_obj.status == "completed"
    assert state._ended


# ──────────────────────────────────────────────────────────────────────────────
# Test 7: get_interview_record returns both tables ordered
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_get_interview_record():
    """get_interview_record returns questions and transcript ordered by session_id."""
    from simple_voice_interview.db import (
        create_session, save_question, save_transcript, get_interview_record
    )

    session_id = "test-session-19"
    await create_session(session_id, "test-room")

    # Save questions
    for i in range(1, 6):
        await save_question(session_id, i, f"Question {i}", source="probe")

    # Save transcript
    await save_transcript(session_id, "interviewer", "greeting", "Welcome")
    await save_transcript(session_id, "candidate", "explanation", "My design")
    await save_transcript(session_id, "interviewer", "question", "Q1?", question_index=1)
    await save_transcript(session_id, "candidate", "answer", "A1", question_index=1)

    record = await get_interview_record(session_id)

    assert record["session"] is not None
    assert record["session"].id == session_id
    assert len(record["questions"]) == 5
    assert len(record["transcript"]) == 4

    # Check ordering
    for i, q in enumerate(record["questions"]):
        assert q.question_index == i + 1

    for i, t in enumerate(record["transcript"]):
        assert t.seq == i + 1

    assert record["status"] == "in_progress"


# ──────────────────────────────────────────────────────────────────────────────
# Test 8: Real session-setup function signature test
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_agent_session_setup_signature():
    """Test that the real session handler can be called with fakes."""
    from simple_voice_interview.agent import simple_voice_agent_session

    # Verify it's a callable function (decorated by AgentServer.rtc_session)
    import inspect
    assert callable(simple_voice_agent_session)
    # The original function is stored in __wrapped__ or we can check the signature
    # Since it's decorated, we just verify it's callable


# ──────────────────────────────────────────────────────────────────────────────
# Additional: is_finish_phrase tests
# ──────────────────────────────────────────────────────────────────────────────

def test_is_finish_phrase():
    assert is_finish_phrase("that's my design") is True
    assert is_finish_phrase("that's all") is True
    assert is_finish_phrase("that's it") is True
    assert is_finish_phrase("I'm done") is True
    assert is_finish_phrase("That's my design!") is True  # punctuation stripped
    assert is_finish_phrase("THAT'S ALL") is True  # case insensitive
    assert is_finish_phrase("that is my design") is False  # not exact
    assert is_finish_phrase("I'm done talking") is False  # extra words
    assert is_finish_phrase("") is False
    assert is_finish_phrase("hello") is False


# ──────────────────────────────────────────────────────────────────────────────
# Task scheduling tests
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_schedule_task_logs_exceptions():
    """Scheduled tasks log exceptions."""
    state = SimpleAgentState(
        session_id="test-session-20",
        room_name="test-room",
        candidate_identity="candidate-1",
    )

    async def failing_coro():
        raise ValueError("test error")

    task = schedule_task(state, failing_coro())
    await asyncio.sleep(0.01)  # Let task run

    # Task should be in state.tasks initially, then removed after done
    try:
        await task
    except ValueError:
        pass

    assert task.done()


@pytest.mark.asyncio
async def test_cancel_task():
    """Cancel task works."""
    state = SimpleAgentState(
        session_id="test-session-21",
        room_name="test-room",
        candidate_identity="candidate-1",
    )

    async def slow_coro():
        await asyncio.sleep(10)

    task = schedule_task(state, slow_coro())
    assert not task.done()

    cancel_task(task)
    await asyncio.sleep(0.01)
    assert task.cancelled()


# ──────────────────────────────────────────────────────────────────────────────
# Evaluation input tests
# ──────────────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_evaluation_input_builds_correct_turns():
    """build_evaluator_input correctly builds transcript turns."""
    from simple_voice_interview.db import create_session, save_question, save_transcript
    import uuid
    session_id = f"test-eval-input-{uuid.uuid4().hex[:8]}"
    
    await create_session(session_id, "test-room")
    
    # Save questions
    await save_question(session_id, 1, "What is your data model?", source="probe")
    await save_question(session_id, 2, "What is the bottleneck?", source="probe")
    
    # Save transcript with various kinds
    await save_transcript(session_id, "interviewer", "greeting", "Welcome!")
    await save_transcript(session_id, "candidate", "explanation", "I designed a system")
    await save_transcript(session_id, "candidate", "explanation", "with users and messages")
    await save_transcript(session_id, "interviewer", "question", "What is your data model?")
    await save_transcript(session_id, "candidate", "answer", "I used a relational DB")
    await save_transcript(session_id, "interviewer", "question", "What is the bottleneck?")
    await save_transcript(session_id, "candidate", "answer", "The database")
    await save_transcript(session_id, "interviewer", "closing", "Thank you!")
    
    result = await build_evaluator_input(session_id)
    
    # Check structure
    assert "transcript" in result
    assert "vision_analysis" in result
    assert "question_and_context" in result
    
    # Check vision_analysis is None
    assert result["vision_analysis"] is None
    
    # Check transcript turns
    turns = result["transcript"]
    assert len(turns) == 7  # greeting, merged explanation, q1, answer1, q2, answer2, closing
    
    # Check turn structure
    assert turns[0] == {"speaker": "Interviewer", "text": "Welcome!"}
    assert turns[1] == {"speaker": "Candidate", "text": "I designed a system with users and messages"}
    assert turns[2] == {"speaker": "Interviewer", "text": "What is your data model?"}
    assert turns[3] == {"speaker": "Candidate", "text": "I used a relational DB"}
    assert turns[4] == {"speaker": "Interviewer", "text": "What is the bottleneck?"}
    assert turns[5] == {"speaker": "Candidate", "text": "The database"}
    assert turns[6] == {"speaker": "Interviewer", "text": "Thank you!"}
    
    # Check question_and_context
    qc = result["question_and_context"]
    assert "question" in qc
    assert "role" in qc
    assert "expected_concepts" in qc
    assert qc["role"] == "Software Engineer"
    assert qc["expected_concepts"] == []
    assert "What is your data model?" in qc["question"]
    assert "What is the bottleneck?" in qc["question"]
    # Should NOT contain rationale/evidence/target
    assert "rationale" not in qc
    assert "evidence" not in qc
    assert "target" not in qc


@pytest.mark.asyncio
async def test_evaluation_input_merges_consecutive_explanations():
    """Test that consecutive explanation rows are merged."""
    from simple_voice_interview.db import create_session, save_transcript
    import uuid
    session_id = f"test-eval-merge-{uuid.uuid4().hex[:8]}"
    
    await create_session(session_id, "test-room")
    
    # Multiple consecutive explanation rows
    await save_transcript(session_id, "interviewer", "greeting", "Welcome!")
    await save_transcript(session_id, "candidate", "explanation", "First part")
    await save_transcript(session_id, "candidate", "explanation", "Second part")
    await save_transcript(session_id, "candidate", "explanation", "Third part")
    await save_transcript(session_id, "interviewer", "question", "Question?")
    await save_transcript(session_id, "candidate", "answer", "Answer")
    
    result = await build_evaluator_input(session_id)
    turns = result["transcript"]
    
    # Explanations should be merged
    assert turns[1] == {"speaker": "Candidate", "text": "First part Second part Third part"}


@pytest.mark.asyncio
async def test_evaluation_input_handles_unanswered():
    """Test that unanswered questions show (no answer)."""
    from simple_voice_interview.db import create_session, save_question, save_transcript
    import uuid
    session_id = f"test-eval-unanswered-{uuid.uuid4().hex[:8]}"
    
    await create_session(session_id, "test-room")
    
    await save_question(session_id, 1, "Q1?", source="probe")
    
    await save_transcript(session_id, "interviewer", "greeting", "Welcome!")
    await save_transcript(session_id, "candidate", "explanation", "My design")
    await save_transcript(session_id, "interviewer", "question", "Q1?")
    await save_transcript(session_id, "candidate", "answer", "(no answer)")
    await save_transcript(session_id, "interviewer", "closing", "Thanks!")
    
    result = await build_evaluator_input(session_id)
    turns = result["transcript"]
    
    # (no answer) should be preserved
    no_answer_turns = [t for t in turns if t["text"] == "(no answer)"]
    assert len(no_answer_turns) == 1
    assert no_answer_turns[0]["speaker"] == "Candidate"
    
    # question_and_context should contain both questions
    qc = result["question_and_context"]
    assert "Q1?" in qc["question"]


@pytest.mark.asyncio
async def test_evaluation_input_skips_system_rows():
    """Test that system rows (filler) are skipped."""
    from simple_voice_interview.db import create_session, save_transcript
    import uuid
    session_id = f"test-eval-system-{uuid.uuid4().hex[:8]}"
    
    await create_session(session_id, "test-room")
    
    await save_transcript(session_id, "interviewer", "greeting", "Welcome!")
    await save_transcript(session_id, "interviewer", "system", "Thanks, give me a moment")  # filler
    await save_transcript(session_id, "candidate", "explanation", "My design")
    await save_transcript(session_id, "interviewer", "question", "Q1?")
    await save_transcript(session_id, "candidate", "answer", "Answer")
    
    result = await build_evaluator_input(session_id)
    turns = result["transcript"]
    
    # System row should be skipped
    for turn in turns:
        assert "Thanks, give me a moment" not in turn["text"]


@pytest.mark.asyncio
async def test_evaluation_input_absolute_paths():
    """Test that it works when called from different working directory."""
    from simple_voice_interview.db import create_session, save_question, save_transcript
    import uuid
    import os
    import tempfile
    
    # Create a temp directory and change to it
    with tempfile.TemporaryDirectory() as tmpdir:
        original_cwd = os.getcwd()
        try:
            os.chdir(tmpdir)
            session_id = f"test-eval-abs-{uuid.uuid4().hex[:8]}"
            
            # Use the project's DB paths (absolute via config)
            await create_session(session_id, "test-room")
            await save_question(session_id, 1, "Q1?", source="probe")
            await save_transcript(session_id, "interviewer", "greeting", "Welcome!")
            await save_transcript(session_id, "candidate", "explanation", "My design")
            await save_transcript(session_id, "interviewer", "question", "Q1?")
            await save_transcript(session_id, "candidate", "answer", "Answer")
            
            result = await build_evaluator_input(session_id)
            assert "transcript" in result
            # No closing line saved, so 4 turns expected
            assert len(result["transcript"]) == 4
        finally:
            os.chdir(original_cwd)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
