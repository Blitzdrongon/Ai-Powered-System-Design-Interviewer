# Voice Agent POC — LiveKit + Gemini STT + Groq LLM + Gemini TTS

A **standalone** voice agent that validates the real-time voice pipeline in
isolation, before wiring it into the larger LangGraph-based interview system.

| Component | Provider | Model |
|-----------|----------|-------|
| **STT** | Gemini (via LiveKit Inference) | `google/gemini-3.5-transcribe-live` |
| **LLM** | Groq | `llama-3.3-70b-versatile` |
| **TTS** | Gemini (beta) | `gemini-3.1-flash-tts-preview` / voice: Zephyr |
| **Turn Detection** | LiveKit Inference | `inference.TurnDetector()` |

## Prerequisites

- **Python 3.11+**
- **[uv](https://docs.astral.sh/uv/)** — Python package manager
- **[LiveKit CLI](https://docs.livekit.io/reference/developer-tools/livekit-cli/)** — install with:
  ```bash
  # Windows
  winget install LiveKit.LiveKitCLI

  # macOS
  brew install livekit-cli

  # Linux
  curl -sSL https://get.livekit.io/cli | bash
  ```
- **LiveKit Cloud account** — [sign up free](https://cloud.livekit.io)

## Setup

### 1. Clone & enter the directory

```bash
cd voice_agent_livekit
```

### 2. Configure environment variables

```bash
cp .env.example .env.local
```

Open `.env.local` and fill in:

| Variable | Where to get it |
|----------|----------------|
| `LIVEKIT_URL` | [LiveKit Cloud dashboard](https://cloud.livekit.io) → your project → Settings |
| `LIVEKIT_API_KEY` | Same page → Keys |
| `LIVEKIT_API_SECRET` | Same page → Keys |
| `GOOGLE_API_KEY` | [Google AI Studio](https://aistudio.google.com/apikey) |
| `GROQ_API_KEY` | [Groq Console](https://console.groq.com/keys) |

### 3. Authenticate LiveKit CLI

```bash
lk cloud auth
```

This opens a browser window to link your LiveKit Cloud project.

### 4. Install dependencies

```bash
uv sync
```

## Running

### Start the voice agent

**Option A** — via LiveKit CLI (recommended):
```bash
lk agent dev
```

**Option B** — direct invocation:
```bash
python agent.py dev
```

The agent will register with LiveKit Cloud and wait for participants.

### Start the token server (optional)

Only needed if you're using the Agents Playground and need to manually provide
a token. The Agent Console on LiveKit Cloud handles tokens automatically.

```bash
uv run token_server.py
```

This starts a FastAPI server on `http://localhost:8081` with:
- `GET /token?room=test-room&identity=test-user` — returns a LiveKit JWT
- `GET /health` — health check

### Connect and talk

1. **Agent Console** (easiest): Go to your [LiveKit Cloud dashboard](https://cloud.livekit.io) → Agents → select `voice-agent-poc` → click "Start a session"
2. **Agents Playground**: Visit [agents-playground.livekit.io](https://agents-playground.livekit.io), point it at your LiveKit Cloud URL, and paste a token from the token server

## What to expect

When connected, you should see in the agent console:

```
INFO  [STT FINAL] How would you design a URL shortener?
INFO  [AGENT] That's a great question! Let me share some thoughts...
```

- **STT transcripts** appear as `[STT INTERIM]` and `[STT FINAL]` in the logs
- **Agent responses** appear as `[AGENT]` in the logs
- **Audio playback** — you'll hear the agent speak back via Gemini TTS

## Project structure

```
voice_agent_livekit/
├── agent.py           # Main entrypoint: AgentSession with STT/LLM/TTS
├── prompts.py         # System instructions for the agent persona
├── token_server.py    # FastAPI server to mint LiveKit access tokens
├── .env.example       # Environment variable template
├── pyproject.toml     # uv project configuration
└── README.md          # This file
```

## Troubleshooting

| Issue | Fix |
|-------|-----|
| `GROQ_API_KEY not set` | Make sure `.env.local` exists and has the key |
| `GOOGLE_API_KEY not set` | Needed for Gemini TTS — get one from [AI Studio](https://aistudio.google.com/apikey) |
| Agent doesn't connect | Run `lk cloud auth` first, check `LIVEKIT_URL` is correct |
| No audio from agent | Check browser microphone permissions, ensure TTS voice name is valid |
| High latency | STT uses LiveKit Inference (streaming) for lowest latency. If you switched to the plugin STT, it's non-streaming and will be slower |

## ⚠️ Notes

- **Gemini TTS is beta** — `google.beta.GeminiTTS` is explicitly marked as beta by LiveKit. The API may change in future releases.
- This is a **throwaway/standalone POC** — it is not connected to the main `ai_service/` FastAPI project, LangGraph, MongoDB, or the multi-agent architecture.
