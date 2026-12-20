# Probe Agent

A standalone adversarial follow-up question generator for system-design interviews. Built with LangChain's Deep Agents framework and Groq (Llama 3.3 70B).

## Overview

The Probe Agent takes:
1. A candidate's transcript (plain text)
2. Optional diagram analysis (structured JSON)

And produces exactly 5 adversarial follow-up questions, delivered one at a time. Questions target gaps, contradictions, vague claims, unjustified trade-offs, scale bottlenecks, and failure modes.

## Architecture

```
probe_agent/
├── schemas.py       # Pydantic models (DiagramContext, ProbeQuestion, etc.)
├── prompts.py       # System prompt, user template, diagram formatter
├── agent.py         # ProbeGenerator using deepagents + ChatGroq
├── session.py       # ProbeSession (queue + one-at-a-time delivery)
├── publisher.py     # QuestionPublisher protocol + ConsoleQuestionPublisher
├── main.py          # CLI entry point
├── samples/         # Test fixtures
└── tests/           # Offline unit tests
```

## Installation

```bash
cd probe_agent
python -m venv .venv
.venv\Scripts\activate  # Windows
# source .venv/bin/activate  # Linux/macOS
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your GROQ_API_KEY
```

## Running Tests (offline, no API key needed)

```bash
pytest -v
```

All tests pass without network access or API keys.

## Running the CLI (requires GROQ_API_KEY)

```bash
# Valid diagram
python main.py samples/transcript.txt samples/diagram_valid.json --debug

# Invalid diagram (workflow, not architecture)
python main.py samples/transcript.txt samples/diagram_invalid.json --debug

# No diagram
python main.py samples/transcript.txt --debug
```

The `--debug` flag prints `target`, `rationale`, and `evidence` under each question.

## Output Format

Each question is published as JSON over a data channel (simulated via stdout):

```json
{
  "type": "question",
  "index": 1,
  "total": 5,
  "text": "How do you handle hash collisions with MD5?"
}
```

Topic constant: `interview.question`

## Integration Points

### LiveKit Publisher (future)
Implement `QuestionPublisher` protocol in `publisher.py`:
```python
class LiveKitQuestionPublisher:
    def __init__(self, room: Room, topic: str = QUESTION_TOPIC):
        self.room = room
        self.topic = topic

    async def publish(self, text: str, index: int, total: int) -> None:
        payload = build_payload(text, index, total)
        await self.room.local_participant.publish_data(payload, topic=self.topic)
```

### LangGraph Node (future)
Wrap `ProbeSession` in a LangGraph node:
```python
async def probe_node(state: InterviewState) -> InterviewState:
    session = ProbeSession(ProbeGenerator(), LiveKitQuestionPublisher(room))
    await session.start(state.transcript, state.diagram)
    state.probe_session = session
    return state

async def ask_next_question_node(state: InterviewState) -> InterviewState:
    question = await state.probe_session.ask_next()
    state.current_question = question
    return state
```

## Question Rules (enforced in system prompt)

- 1 sentence (2 max), plain language, ~35 words max
- No markdown, no lists, no preamble
- Exactly one ask per question
- Grounded in candidate's actual transcript/diagram
- No hints at answers
- No questions about well-explained areas
- Tone: adversarial but fair senior interviewer

## Target Types

Each question has a `target` (internal, never spoken):
- `gap`: Something never mentioned
- `contradiction`: Transcript vs diagram or self-contradiction
- `vague_claim`: "It scales", "we use a cache" without detail
- `tradeoff`: Unjustified design choice
- `scale`: Bottleneck at stated scale
- `failure_mode`: What happens when X fails

## Requirements

- Python 3.11+
- Pydantic v2
- Groq API key (for CLI)
- No LangGraph, FastAPI, or LiveKit dependencies in core module