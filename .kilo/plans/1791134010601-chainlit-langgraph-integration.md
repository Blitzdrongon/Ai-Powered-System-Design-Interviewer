# Chainlit + LangGraph Integration Plan

## Goal
Create a Chainlit UI that directly connects to the existing LangGraph interview workflow for text-to-text testing, without modifying existing files.

---

## Architecture Overview

```
Chainlit UI (text input + file upload)
    ↓
Chainlit App (chainlit_langgraph.py)
    ↓
LangGraph Workflow (existing langgraph_interview package)
    ↓
ChainlitQuestionPublisher (new - displays questions in UI)
```

---

## Key Design Decisions

### 1. State Management
- **Per-user session**: Each Chainlit user gets their own LangGraph thread via `config={"configurable": {"thread_id": cl.user_session.id}}`
- **State stored in Chainlit user_session**: `cl.user_session.set("graph_state", state)` and `cl.user_session.get("graph_state")`
- **Graph instance**: Created once per session, reused across messages

### 2. Publisher for Chainlit
Create `ChainlitQuestionPublisher` that implements `QuestionPublisher` protocol:
- `publish(text, index, total)` → sends question to Chainlit UI via `cl.Message(content=text).send()`
- Also stores current question in user_session for UI display

### 3. Flow Handling
- **Initial message**: User describes system (text) + optional diagram upload
- **Graph runs**: voice_input → vision_analysis (if image) → probe_start → probe_ask_next (INTERRUPT)
- **At interrupt**: Publisher sends question to UI, graph pauses
- **User responds**: Chainlit `on_message` resumes graph with `user_response` in state
- **Loop**: Continues until 5 questions or quit

### 4. Diagram Upload
- Chainlit supports file attachments via `cl.Message(elements=[cl.Image(...)])`
- Convert uploaded image to bytes → pass to `state["image"]`

### 5. Quit Detection
- Check user message for quit keywords ("quit", "exit", "stop", "bye", "end", "finish")
- If detected → set `quit_requested=True` in state → graph ends

---

## Files to Create

### `chainlit_langgraph.py` (new)
Main Chainlit app with:
- `on_chat_start`: Initialize graph, generator, publisher
- `on_message`: Handle user input, resume graph
- `on_stop`: Cleanup
- Helper functions for state management

### `langgraph_interview/chainlit_publisher.py` (new)
Chainlit publisher implementation:
```python
class ChainlitQuestionPublisher:
    async def publish(self, text: str, index: int, total: int) -> None:
        # Send to Chainlit UI
        await cl.Message(content=f"**Question {index}/{total}:** {text}").send()
```

---

## Implementation Steps

### Step 1: Create Chainlit Publisher
- Location: `langgraph_interview/chainlit_publisher.py`
- Implements `QuestionPublisher` protocol
- Uses `chainlit` module to send messages

### Step 2: Create Chainlit App
- Location: `chainlit_langgraph.py` (project root)
- Imports: `chainlit`, `langgraph_interview` components
- Handles: chat start, message, stop events

### Step 3: Test Integration
- Run: `chainlit run chainlit_langgraph.py`
- Verify: Questions appear, responses work, diagram upload works

---

## Configuration

### Dependencies (already in root .venv)
- `chainlit` - need to install
- All LangGraph dependencies already installed

### Environment Variables
- `GROQ_API_KEY` - for probe agent
- `GOOGLE_API_KEY` or `GEMINI_API_KEY` - for vision agent

---

## Validation Checklist

- [ ] Chainlit starts without errors
- [ ] User can type system description
- [ ] User can upload diagram image
- [ ] Vision agent analyzes diagram (if uploaded)
- [ ] 5 questions generated and displayed one at a time
- [ ] User responses accepted and graph continues
- [ ] Quit keywords work ("quit", "exit", etc.)
- [ ] All 5 questions complete → interview ends
- [ ] Error handling works (API failures, etc.)
- [ ] No modifications to existing `langgraph_interview/*` files

---

## Risk Mitigation

| Risk | Mitigation |
|------|------------|
| Graph interrupt not working in Chainlit | Use `graph.astream()` with config, handle `__interrupt__` chunks |
| State persistence across messages | Store full state in `cl.user_session` |
| Diagram upload handling | Convert Chainlit file to bytes before passing to graph |
| Publisher not async-compatible | Make `publish()` async, use `await cl.Message().send()` |

---

## Out of Scope

- Voice agent integration (LiveKit)
- Evaluation/report generation
- Multi-user concurrent sessions (Chainlit handles this)
- Persistent storage across restarts
- Authentication/authorization

---

## Plan File Location
`.kilo/plans/1791134010601-chainlit-langgraph-integration.md`