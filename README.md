# AI-Powered System Design Interviewer

Practice a system design interview by voice. Explain your architecture, answer five questions about your choices, and get a scored report with evidence and a practice plan.

## Demo

[![Demo preview showing diagram analysis, live transcription, and an interview report. Open the full video.](docs/demo-preview.gif)](https://media.githubusercontent.com/media/Blitzdrongon/Ai-Powered-System-Design-Interviewer/main/Demo_video.mp4)

**[Open the full demo (2 min 19 sec, MP4, 153 MB)](https://media.githubusercontent.com/media/Blitzdrongon/Ai-Powered-System-Design-Interviewer/main/Demo_video.mp4)** · [View the video file on GitHub](Demo_video.mp4)

[Features](#features) · [Architecture](#architecture) · [Tech stack](#tech-stack) · [Local setup](#local-setup) · [Scoring](#scoring) · [Tests](#tests) · [Troubleshooting](#troubleshooting)

## Features

- **Practice a design you choose.** Explain your system aloud, with or without a diagram. The vision agent extracts components, connections, and ambiguities from the image.
- **Answer five follow-up questions.** The interviewer uses your opening explanation and any saved diagram analysis to prepare the questions. It reads them aloud in order and listens for pauses between answers.
- **Follow the conversation.** See the live transcript, check microphone status, and end the interview from the call screen.
- **Review the evidence.** The report pairs scores with explanations and quotes, flags unsupported quotes, and suggests what to practice next.
- **Revisit previous sessions.** Search history by room, filter by status, retry a failed evaluation, and export a report as JSON or print it to PDF. The practice checklist saves progress in your browser.

## Architecture

The interview and report dashboard are separate web apps. Both use the evaluation API. The API and the voice worker share four SQLite databases.

```mermaid
flowchart TD
    UI["Interview UI · 5173"] -->|Request room token| Token["Token API · 8081"]
    UI <-->|Audio and session events| LK["LiveKit room"]
    LK <--> Worker["Interview worker"]
    UI -->|Optional image| API["Evaluation API · 8082"]
    API --> Vision["Vision agent · Gemini"]
    Vision -->|Diagram analysis| DB[("SQLite files")]
    DB -->|Saved diagram| Worker
    Worker -->|Opening transcript and diagram| Graph["LangGraph · Groq probe agent"]
    Graph -->|Five questions| DB
    Worker -->|Session and transcript| DB
    Worker -->|Request evaluation| API
    API <--> DB
    API <-->|Interview evidence and report| Eval["Gemini evaluator and Python scoring"]
    Dashboard["Report dashboard · 5174"] -->|History and report requests| API
```

1. **Join a room.** The interview UI creates a room name. If you choose a diagram, the API analyzes it before the call and saves the structured result under that name. The token API issues a LiveKit token that dispatches the worker named `interview-agent`.
2. **Prepare the interview.** After the greeting, the worker collects the opening explanation. [The question graph](simple_voice_interview/graph.py) runs once per interview, building context, generating questions, and saving them. If generation fails or exceeds the default 20-second limit, the worker uses five built-in questions.
3. **Collect answers.** The worker reads each saved question, records final transcript segments against the question index, and requests an evaluation by session ID when the interview ends.
4. **Build the report.** The API loads the saved transcript, questions, and diagram analysis. [The evaluator](evaluator%20agent/pipeline.py) validates the structured response and checks the quoted evidence. The dashboard polls by room name until the report is ready.

### Where the data goes

The Python processes create the following files under `data/` as needed. Run them from the same repository root so they share the same files.

| File | Contents |
| --- | --- |
| `transcription.db` | Sessions, room names, statuses, and ordered speaker turns |
| `questions.db` | Questions, generation source, and question context |
| `vision_analysis.db` | Structured diagram analysis by room. The upload handler discards the original image. |
| `evaluations.db` | Evaluation status, report JSON, and errors |
| `evaluation.log` | Diagnostic events and timings |

**Local development only.** The token service has no sign-in and the dashboard shows all interviews in the configured databases. Keep the services on loopback. Live sessions send media and interview content to the configured providers. Use sample designs and keep credentials, logs, and interview records out of Git.

## Tech stack

| Layer | Technologies and responsibilities |
| --- | --- |
| Browser apps | React 19, TypeScript, Vite, React Router, and the LiveKit client |
| Voice | LiveKit Agents and WebRTC, with AssemblyAI transcription, Fish Audio speech synthesis, and turn detection through LiveKit Inference |
| Diagram analysis | Pillow for image validation, Gemini through LangChain for extraction, and Pydantic for schema checks |
| Questions | LangGraph for orchestration and Groq through LangChain for structured question generation |
| Evaluation | Gemini, Pydantic, evidence checks, and weighted scoring in Python |
| Services and storage | Python 3.13, FastAPI, Uvicorn, and SQLite |
| Development | uv, npm, pytest, Playwright, and Git LFS for the full demo |

## Local setup

### 1. Install dependencies

Use Git with Git LFS, Python 3.13, uv, and Node.js 22.12 or newer with npm. The commands below work from PowerShell or a POSIX shell. Git LFS retrieves the demo video. The app can run without the video.

```sh
git lfs install
git clone https://github.com/Blitzdrongon/Ai-Powered-System-Design-Interviewer.git
cd Ai-Powered-System-Design-Interviewer
uv sync --locked
npm --prefix simple_voice_interview/frontend ci
npm --prefix "evaluator agent/frontend" ci
```

### 2. Configure the providers

Create a file named `.env` in the repository root. If you already have one, merge in the missing settings. Replace the placeholders with credentials and model IDs available to your accounts.

```dotenv
LIVEKIT_URL=wss://your-project.livekit.cloud
LIVEKIT_API_KEY=your-livekit-api-key
LIVEKIT_API_SECRET=your-livekit-api-secret

GOOGLE_API_KEY=your-google-api-key
GEMINI_MODEL=your-gemini-report-model
VISION_MODEL=your-image-capable-gemini-model

GROQ_API_KEY=your-groq-api-key
GROQ_MODEL=your-groq-json-model
```

- Use one LiveKit Cloud project with Inference access for both the token API and the voice worker.
- Choose a Gemini model that supports structured output for reports. The vision model must also accept images. **Add `GEMINI_MODEL` explicitly** if you start from [`.env.example`](.env.example). The evaluator requires it.
- Choose a Groq model with JSON object support for the five questions. The fallback questions also work when Groq is unavailable.
- Keep secrets in the root `.env`. Both frontends use public URLs only. Restart the Python processes after changing provider settings. Live calls can consume provider credits.

### 3. Start the five processes

Open five terminals at the repository root. Run one command per terminal and leave each process running.

| Terminal | Process | Command |
| --- | --- | --- |
| 1 | Token API | `uv run --locked python -m uvicorn voice_agent_livekit.token_server:app --host 127.0.0.1 --port 8081` |
| 2 | Evaluation API | `uv run --locked --env-file .env python -m uvicorn simple_voice_interview.evaluation_api:app --host 127.0.0.1 --port 8082` |
| 3 | LiveKit worker | `uv run --locked --env-file .env python -m simple_voice_interview.agent dev` |
| 4 | Report dashboard | `npm --prefix "evaluator agent/frontend" run dev` |
| 5 | Interview UI | `npm --prefix simple_voice_interview/frontend run dev -- --port 5173 --strictPort` |

Open [token health](http://localhost:8081/health) and [evaluation health](http://localhost:8082/health). Both should return `{"status":"ok"}`. These checks confirm the APIs are running. Check the worker terminal separately for LiveKit registration.

### 4. Try an interview

1. Open [the interview UI](http://localhost:5173). Try [the sample web architecture](samples/sample1_simple_web.png) or skip the upload. Supported formats are PNG, JPEG, WebP, GIF, TIFF, and BMP up to 15 MB.
2. Select **Start Interview** and allow microphone access. The browser may also request camera access.
3. Describe your design in at least eight words. For example, “My URL shortener stores links in a database and caches popular redirects.” Pause after the explanation or say “That's my design” as a separate utterance.
4. Answer each question and pause for about five seconds to finish your answer. Select **End Interview** to open the report. After the final question, the button may read **End interview & get report**.
5. Open [interview history](http://localhost:5174) to revisit the session. If you left before recording an answer, the report will show insufficient data.

## Scoring

The evaluator returns a score from 0 to 10 for each dimension it can assess. The [rubric](evaluator%20agent/evaluator_config.json) defines the weights, and [Python code](evaluator%20agent/scoring.py) calculates the overall score.

| Dimension | Weight | What the evaluator looks for |
| --- | ---: | --- |
| Technical accuracy | 30% | Correctness and depth of technical claims |
| Problem solving | 25% | Reasoning behind design choices and trade-offs |
| Communication | 15% | Clarity and structure |
| Diagram reasoning | 20% | How well the explanation accounts for the diagram |
| Question relevance | 10% | How directly each answer addresses its question |

An unassessed dimension is excluded from the weighted average. If diagram reasoning is the only missing score, the remaining weights total 80. Technical accuracy then contributes 30/80, or 37.5%, of the overall score. If all dimensions are unassessed, the overall score stays empty.

## Project guide

| Path | Role |
| --- | --- |
| [simple_voice_interview/](simple_voice_interview/) | Main worker, interview state, question graph, storage, and evaluation API |
| [simple_voice_interview/frontend/](simple_voice_interview/frontend/) | Interview start screen, call controls, and live transcript |
| [voice_agent_livekit/](voice_agent_livekit/) | Token server used by the main app and a separate voice prototype |
| [vision_agent/](vision_agent/) and [samples/](samples/) | Image preprocessing, schema validation, and sample diagrams |
| [prob_agent/probe_agent/](prob_agent/probe_agent/) | Follow-up question prompts, generator, and response schemas |
| [evaluator agent/](evaluator%20agent/) | Report generation, validation, evidence checking, scoring, and sample interviews |
| [evaluator agent/frontend/](evaluator%20agent/frontend/) | Interview history and report dashboard |
| [evals/](evals/) | Repeatability experiments for the scoring pipeline |
| [langgraph_interview/](langgraph_interview/) and [chainlit_langgraph.py](chainlit_langgraph.py) | Separate chat-based interview prototype |

To analyze a diagram on its own, run `uv run --locked python cli.py samples/sample1_simple_web.png --pretty`. This calls Gemini and prints the structured result.

### API reference

Both FastAPI services provide interactive docs at [port 8081](http://localhost:8081/docs) and [port 8082](http://localhost:8082/docs). The token API provides `/capacity-check`, `/livekit-url`, and `/token`. The evaluation API serves the following routes.

| Route | Purpose |
| --- | --- |
| `POST /diagrams/{room_name}` | Analyze a multipart upload in the `file` field |
| `POST /evaluate` | Request evaluation with `{"session_id":"..."}` |
| `GET /interviews` | Search and paginate saved sessions with `q`, `status`, `offset`, and `limit` |
| `GET /evaluation/{room_name}` | Read status and report. Opening a finished session can start a missing evaluation. |
| `POST /retry/{room_name}` | Request another evaluation of a saved session |

## Tests

For a quick check without credentials or running services, simulate three scores for the same interview. The command writes results to `evals/results/`.

```sh
uv run --locked python -m evals.consistency --demo
```

Run the Python tests, interview UI checks, and frontend builds from the repository root.

```sh
uv run --locked python -m pytest -q simple_voice_interview/tests evals/test_consistency.py
npm --prefix simple_voice_interview/frontend test
npm --prefix simple_voice_interview/frontend run build
npm --prefix "evaluator agent/frontend" run build
```

The [dashboard guide](evaluator%20agent/frontend/README.md#validate) covers Playwright browser tests. The [repeatability guide](evals/README.md) explains how to compare scores with a fixed transcript and how to run a live evaluation using provider quota.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| The interview cannot connect | Check the token API on port 8081, then confirm the worker registered as `interview-agent` in the same LiveKit project. |
| The interviewer keeps waiting | Check microphone permissions and the live transcript. The default opening requires eight words, followed by a pause of about 11 seconds or a finish phrase. |
| Every interview uses the same questions | Check `GROQ_API_KEY`, `GROQ_MODEL`, and the worker logs for fallback generation. |
| Diagram analysis times out | Retry the upload or remove the image and continue by voice. Check `VISION_MODEL` and `data/evaluation.log`. |
| A report fails or stays pending | Check port 8082, `GOOGLE_API_KEY`, and `GEMINI_MODEL`. Reopen the room from history after restarting the API. Select **Retry evaluation** for a failed report. |
| The report page does not open | Start the separate dashboard on port 5174. The interview UI expects that address unless you set `VITE_REPORT_DASHBOARD_URL`. |
