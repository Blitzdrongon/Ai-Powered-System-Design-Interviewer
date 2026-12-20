# Simple voice interview pipeline

## Teammate evaluator integration

The port-8082 API now calls `evaluator agent/pipeline.py` using the stored transcript,
vision analysis and question context. It uses the teammate's Gemini Deep Agent,
report validators, evidence checker and deterministic weighted scoring. The report
includes `categories_meta` so the frontend displays the configured weights
(30/25/15/20/10) rather than its default percentages.

Set `GOOGLE_API_KEY` and `GEMINI_MODEL` in the environment or project-root `.env`.
Missing values fall back to `evaluator agent/.env`; existing environment values
are not overwritten. `EVAL_TIMEOUT_S` defaults to 180 seconds. Because the imported
evaluator is synchronous, timing out the API wait does not terminate an in-flight
Gemini call in the worker thread.

Restart `uv run python -m uvicorn simple_voice_interview.evaluation_api:app --host 127.0.0.1 --port 8082`.
Existing saved reports remain available; use the retry API to regenerate them with
the teammate evaluator. No new live Gemini run is performed by the integration tests.

## Optional design image

Choose an image on the Start Interview page. On Start, the frontend uploads it to
`POST /diagrams/{room_name}` on the evaluator service (port 8082) before joining LiveKit.
The existing `vision_agent.agent.analyze_async` validates and analyzes it. The full
schema JSON is persisted in the `diagram_analysis` table in `data/vision_analysis.db`,
keyed by room name. The evaluator resolves the interview session's room and loads
this JSON into `vision_analysis`. The original image is not retained. Uploads are
optional, capped at 15 MB, and failed analysis can be retried or the image removed.
Restart the evaluator service after updating. Vision uses its existing Gemini
configuration (`GOOGLE_API_KEY` or `GEMINI_API_KEY` in the project environment).

Set `VISION_DB_PATH` to override the vision database location (relative paths resolve
from the repository root). Rows contain `room_name`, `analysis_json`, and `created_at`.
Saving another analysis for the same room updates its row. Older analyses in
`transcription.db` remain readable as a fallback. `get_diagram(room_name)` returns
the schema dictionary for the evaluator.

The standalone test now saves results too:
`uv run python -m vision_agent.test_agent --room-name YOUR_INTERVIEW_ROOM`.
Omitting the room name creates a unique standalone test record; it is not linked to
an interview automatically. Previously generated evaluation reports must be retried
to incorporate a newly saved diagram.

## What changed

- Vision uploads use native async Gemini requests with cancellable retries. `VISION_REQUEST_TIMEOUT_S` defaults to 35 seconds per attempt and `VISION_TIMEOUT_S` to 120 seconds overall. SDK retries are disabled so only the Vision retry loop runs. AFC and custom sampling are disabled for analysis. Total timeouts return HTTP 504 with retry guidance; attempt, duration, and save/error logs include room context in `data/evaluation.log`. Provider overload can still fail an upload; no live Gemini call was used to validate this change.

- Added the one-shot flow in `simple_voice_interview`: fixed greeting, silent opening collection, one compiled LangGraph run, exact stored questions, pause-based answer collection, fixed closing, status/data-channel events, and candidate quit/disconnect handling.
- The graph has only `build_context -> generate_questions -> save_questions -> END`, is compiled without a checkpointer, and always persists five questions. Probe generation is bounded by `GEN_TIMEOUT_S`; errors and timeouts use the five generic fallback questions.
- `questions.db` and `transcription.db` are separate WAL SQLite files. `get_interview_record(session_id)` returns ordered `questions`, ordered `transcript`, and `status`; evaluator code should pass that record (or `simple_voice_interview.evaluation_input.build_evaluator_input(session_id)`) to the existing evaluator service.
- The LiveKit LLM is prevented from speaking by `SimpleInterviewAgent.on_user_turn_completed`, which raises `StopResponse` for every turn.

## Environment

Vision and evaluation share a thread-safe, in-process Gemini key rotation pool.
Set `GEMINI_API_KEYS=key1,key2,key3` in the root `.env` and restart the evaluation
API. `GOOGLE_API_KEYS` is an alternative; when neither list is set, the pool uses
`GOOGLE_API_KEY` or `GEMINI_API_KEY`. Blank entries and duplicates are removed.
An explicit list takes precedence over single-key variables. Logs show slot
numbers only. HTTP 429 puts the selected key on a 60-second cooldown; evaluation
tries another available key within its original request budget, and Vision rotates
on each bounded retry. If no keys are available, the call fails without waiting
indefinitely. Separate server processes have separate counters; the default single
evaluation API process shares its counter between both agents. Rotation does not
add credits or increase the quota shared by keys belonging to the same project.

`OPENING_GRACE_S=10`, `OPENING_MIN_WORDS=8`, `GEN_TIMEOUT_S=20`, `ANSWER_PAUSE_S=5`, `ANSWER_MIN_WORDS=3`, `NO_ANSWER_TIMEOUT_S=20`, `TOTAL_QUESTIONS=5`, `QUESTIONS_DB_PATH=./data/questions.db`, and `TRANSCRIPTION_DB_PATH=./data/transcription.db` are the defaults. `GROQ_API_KEYS`/`GROQ_API_KEY` and `GROQ_MODEL` remain owned by `ProbeGenerator`; the configured model default is `qwen/qwen3.8-27b`.

If only `GROQ_API_KEYS` is set, the graph selects its first nonempty comma-separated entry as `GROQ_API_KEY` before invoking `ProbeGenerator`. An explicit `GROQ_API_KEY` takes precedence. Key values are never logged.

## Unverified assumptions

- The installed project dependency pins still say `livekit-agents~=1.5`, while the requested verification target is 1.8.x. The API usage was checked against LiveKit's current Python reference/docs, but a live 1.8.x session was not run in this environment.
- Run the evaluator from the repository root with `python -m uvicorn simple_voice_interview.evaluation_api:app --host 127.0.0.1 --port 8082`. The voice agent posts `session_id` to `/evaluate`; the report page polls `/evaluation/{room_name}`. The evaluator reads the two interview databases, generates a Groq report, and persists status/report JSON in `EVALUATIONS_DB_PATH` (default `./data/evaluations.db`). `POST /retry/{room_name}` starts a new attempt.
- If the evaluator was started after an interview ended, `GET /evaluation/{room_name}` finds the completed session in `transcription.db` and starts the missing evaluation once. Interviews still in progress return `interview_in_progress`.
- The evaluator service was not exercised against live Groq in this environment.
- Question generation loads saved Vision analysis by room name, validates it, and passes it to the Probe Agent alongside the opening transcript. Connection formatting preserves component names, protocols, and direction. Missing, invalid, or unavailable analysis falls back to transcript-only generation; reads have a three-second timeout. No additional Vision model call is made.
- Diagram-to-Probe integration, fallback, upload, and evaluator compatibility checks: 12 tests passed using mocked model responses. Live question quality still requires an interview with an uploaded diagram. RAG remains a planned feature.
- The managed runner hangs on SQLite calls made inside its asyncio test loop, so the full pytest/live acceptance run could not be completed here; no network or LiveKit credentials were used.
