"""
AI-Powered System Design Interviewer - Chainlit Interactive Web Interface.

Connects to the running FastAPI microservice backend at http://127.0.0.1:8000
and provides an interactive, real-time interview experience:
- Scenario selection (preset FAANG scenarios or custom)
- Diagram image upload & automated vision component detection
- Multi-turn Socratic questioning & architectural trade-off probing
- Automated 7-dimension engineering rubric evaluation & personalized study plan

Run with:
    uv run chainlit run app_chainlit.py --port 8001
"""

import base64
import os
import sys
import uuid
from typing import Any, Dict, List, Optional

import chainlit as cl
import httpx

# Ensure ai_service and root are on sys.path
_current_dir = os.path.dirname(os.path.abspath(__file__))
_ai_service_dir = os.path.join(_current_dir, "ai_service")
for p in (_current_dir, _ai_service_dir):
    if p not in sys.path:
        sys.path.insert(0, p)

try:
    from config import settings
except ImportError:
    from ai_service.config import settings

# ---------------------------------------------------------------------------
# Backend API Configuration
# ---------------------------------------------------------------------------
FASTAPI_BASE_URL = os.environ.get(
    "FASTAPI_BASE_URL", f"http://127.0.0.1:{settings.PORT}"
).rstrip("/")

GATEWAY_SECRET = (
    settings.GATEWAY_SECRET_TOKEN or os.environ.get("GATEWAY_SECRET_TOKEN", "")
)

PRESET_SCENARIOS = [
    {
        "id": "whatsapp",
        "title": "Design WhatsApp / Global Real-Time Messenger",
        "desc": "End-to-end encryption, presence status, group chats, message fan-out, and offline delivery queues.",
    },
    {
        "id": "netflix",
        "title": "Design Netflix / Distributed Video Streaming",
        "desc": "Transcoding pipelines, adaptive bitrate streaming (HLS/DASH), geo-distributed CDNs, and catalog search.",
    },
    {
        "id": "rate_limiter",
        "title": "Design Distributed Rate Limiter",
        "desc": "Token bucket, sliding window counter, Redis cluster coordination, and race condition handling.",
    },
    {
        "id": "tinyurl",
        "title": "Design TinyURL / Distributed URL Shortener",
        "desc": "Base62 encoding, distributed key generation service (KGS), cache invalidation, and custom aliases.",
    },
    {
        "id": "uber",
        "title": "Design Uber / Ride-Sharing Geohash Dispatch",
        "desc": "High-frequency location pings, QuadTree / S2 / Geohash spatial indexes, and trip state management.",
    },
]


def _get_api_headers() -> Dict[str, str]:
    headers = {"Content-Type": "application/json"}
    if GATEWAY_SECRET:
        headers[settings.GATEWAY_SECRET_HEADER] = GATEWAY_SECRET
    return headers


# ---------------------------------------------------------------------------
# Backend Communication Client
# ---------------------------------------------------------------------------
class BackendClient:
    """HTTP client communicating with the FastAPI AI-service."""

    def __init__(self, base_url: str):
        self.base_url = base_url

    async def check_health(self) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{self.base_url}/health")
            resp.raise_for_status()
            return resp.json()

    async def start_interview(
        self, session_id: str, scenario_title: str
    ) -> Dict[str, Any]:
        payload = {
            "session_id": session_id,
            "scenario_title": scenario_title,
            "use_rag": True,
        }
        async with httpx.AsyncClient(timeout=35.0) as client:
            resp = await client.post(
                f"{self.base_url}/api/v1/interviews",
                headers=_get_api_headers(),
                json=payload,
            )
            resp.raise_for_status()
            return resp.json()

    async def submit_answer(self, session_id: str, answer: str) -> Dict[str, Any]:
        payload = {"answer": answer}
        async with httpx.AsyncClient(timeout=40.0) as client:
            resp = await client.post(
                f"{self.base_url}/api/v1/interviews/{session_id}/answer",
                headers=_get_api_headers(),
                json=payload,
            )
            resp.raise_for_status()
            return resp.json()

    async def analyze_diagram(
        self, image_bytes: bytes, mime_type: str = "image/png"
    ) -> Dict[str, Any]:
        files = {"file": ("diagram.png", image_bytes, mime_type)}
        headers = {}
        if GATEWAY_SECRET:
            headers[settings.GATEWAY_SECRET_HEADER] = GATEWAY_SECRET

        async with httpx.AsyncClient(timeout=35.0) as client:
            resp = await client.post(
                f"{self.base_url}/api/v1/analyze-diagram",
                headers=headers,
                files=files,
            )
            resp.raise_for_status()
            return resp.json()

    async def update_session_diagram(
        self, session_id: str, diagram_analysis: Dict[str, Any]
    ) -> Dict[str, Any]:
        payload = {"diagram_analysis": diagram_analysis}
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.put(
                f"{self.base_url}/api/v1/interviews/{session_id}/diagram",
                headers=_get_api_headers(),
                json=payload,
            )
            resp.raise_for_status()
            return resp.json()

    async def next_question(self, session_id: str) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                f"{self.base_url}/api/v1/interviews/{session_id}/next-question",
                headers=_get_api_headers(),
            )
            resp.raise_for_status()
            return resp.json()

    async def end_interview(self, session_id: str) -> Dict[str, Any]:
        async with httpx.AsyncClient(timeout=50.0) as client:
            resp = await client.post(
                f"{self.base_url}/api/v1/interviews/{session_id}/end",
                headers=_get_api_headers(),
            )
            resp.raise_for_status()
            return resp.json()


backend = BackendClient(FASTAPI_BASE_URL)


# ---------------------------------------------------------------------------
# Formatting Helpers
# ---------------------------------------------------------------------------
def _format_probe_card(
    probe_text: str, current_turn: int, min_turns: int = 5
) -> str:
    """Formats a Socratic interviewer question card."""
    progress_pct = min(100, int((current_turn / min_turns) * 100))
    bar_filled = "█" * (progress_pct // 10)
    bar_empty = "░" * (10 - (progress_pct // 10))

    return f"""### 🎯 Question {current_turn} of {min_turns}+
**Progress:** `[{bar_filled}{bar_empty}]` {current_turn}/{min_turns} questions

---

> 💡 **Interviewer Question:**
> 
> {probe_text}

---
*Tip: You can attach architecture diagrams, whiteboard sketches, or system screenshots using the 📎 button.*
"""


def _format_diagram_card(analysis: Dict[str, Any]) -> str:
    """Formats the diagram analysis result card."""
    summary = analysis.get("raw_summary", "Architecture diagram processed.")
    component_map = analysis.get("component_map", {})
    components = component_map.get("components", [])

    comp_lines = []
    for c in components[:8]:
        name = c.get("name", "Unknown")
        c_type = c.get("type", "component").replace("_", " ").title()
        comp_lines.append(f"- **{name}** (`{c_type}`)")

    components_str = "\n".join(comp_lines) if comp_lines else "- Architecture components mapped."

    return f"""### 🖼️ Architecture Diagram Detected & Analyzed!

**Identified Components:**
{components_str}

**Vision Summary:**
_{summary}_
"""


def _format_evaluation_report(eval_data: Dict[str, Any]) -> str:
    """Formats the 7-dimension evaluation report in rich GitHub-flavored Markdown."""
    candidate_level = eval_data.get("candidate_level", "L4").upper()
    overall_score = float(eval_data.get("overall_score", 0.0))
    dimension_scores = eval_data.get("dimension_scores", [])
    strengths = eval_data.get("key_strengths", [])
    vulnerabilities = eval_data.get("critical_vulnerabilities", [])
    study_plan = eval_data.get("study_plan", [])

    # Level badges
    level_descriptions = {
        "L3": "Junior Engineer (Solid fundamentals, needs guidance on distributed trade-offs)",
        "L4": "Mid-Level Engineer (Independent design, solid API & database choices)",
        "L5": "Senior Engineer (Proactive failure mode handling, sharding & scalability)",
        "L6": "Staff / Principal Engineer (Exemplary trade-off articulation, global scale resilience)",
    }
    level_desc = level_descriptions.get(candidate_level, "Engineering Candidate")

    score_bar = "🟢" if overall_score >= 7.5 else ("🟡" if overall_score >= 5.5 else "🔴")

    # Table of 7 dimensions
    table_rows = []
    for ds in dimension_scores:
        dim_name = ds.get("dimension", "").replace("_", " ").title()
        score = float(ds.get("score", 0.0))
        reasoning = ds.get("reasoning", "")
        # Short visual indicator
        stars = "⭐" * int(round(score / 2))
        table_rows.append(
            f"| **{dim_name}** | `{score:.1f} / 10` {stars} | {reasoning} |"
        )

    table_md = "\n".join(table_rows)

    # Strengths
    strengths_md = "\n".join(f"+ ✅ {s}" for s in strengths) if strengths else "+ Demonstrated good conceptual design."

    # Vulnerabilities
    vuln_md = "\n".join(f"- ⚠️ {v}" for v in vulnerabilities) if vulnerabilities else "- Consider diving deeper into multi-region disaster recovery."

    # Study plan
    plan_rows = []
    for item in study_plan:
        priority = item.get("priority", "medium").upper()
        topic = item.get("topic", "")
        reading = item.get("recommended_reading", "")
        exercise = item.get("suggested_exercise", "")
        p_badge = "🔴 High" if priority == "HIGH" else ("🟡 Medium" if priority == "MEDIUM" else "🟢 Low")
        plan_rows.append(
            f"| **{p_badge}** | **{topic}** | {reading} | _{exercise}_ |"
        )

    plan_table_md = "\n".join(plan_rows) if plan_rows else "| 🟡 Medium | Scalability & Caching | Designing Data-Intensive Applications | Benchmark Redis cache hit rates |"

    return f"""# 🏆 Official System Design Evaluation Report

### Engineering Level Benchmark: **{candidate_level}**
> **Assessment:** {level_desc}
> 
> **Overall Architecture Score:** {score_bar} **`{overall_score:.1f} / 10.0`**

---

## 📊 7-Dimension Rubric Scorecard

| Evaluation Dimension | Score | Assessment & Reasoning |
| :--- | :---: | :--- |
{table_md}

---

## 🌟 Key Engineering Strengths
{strengths_md}

---

## ⚠️ Critical Vulnerabilities & Architectural Gaps
{vuln_md}

---

## 📚 Tailored Engineering Study Plan

| Priority | Focus Topic | Recommended Technical Reading | Hands-on Exercise |
| :---: | :--- | :--- | :--- |
{plan_table_md}

---
*Interview session completed. Click below to start a new interview anytime!*
"""


# ---------------------------------------------------------------------------
# Chainlit Lifecycle Events
# ---------------------------------------------------------------------------
@cl.on_chat_start
async def on_chat_start():
    """Initializes the chat session, checks backend health, and displays scenario picker."""
    # 1. Health check FastAPI backend
    try:
        health = await backend.check_health()
        backend_status = f"✅ Connected to FastAPI Backend (`{FASTAPI_BASE_URL}`)"
    except Exception as e:
        await cl.Message(
            content=f"""⚠️ **Warning: Backend Offline**
Could not reach the FastAPI service at `{FASTAPI_BASE_URL}` ({str(e)}).

Please make sure the backend is running in another terminal:
```powershell
uv run uvicorn main:app --reload
```
Refresh this page once the backend is online.
"""
        ).send()
        return

    # 2. Present scenario selector
    elements = []
    actions = [
        cl.Action(
            name="select_scenario",
            value=s["title"],
            label=f"👉 {s['title'].split('/')[0].strip()}",
            description=s["desc"],
        )
        for s in PRESET_SCENARIOS
    ]

    welcome_content = f"""{backend_status}

## Welcome to your System Design Mock Interview! 🚀

Select a scenario below to start your interview, or type any custom system design scenario directly in the chat:
"""
    for s in PRESET_SCENARIOS:
        welcome_content += f"\n* **{s['title']}**: _{s['desc']}_"

    await cl.Message(content=welcome_content, actions=actions).send()


@cl.action_callback("select_scenario")
async def on_select_scenario(action: cl.Action):
    """Handles scenario selection button click."""
    scenario_title = action.value
    await start_new_interview(scenario_title)


async def start_new_interview(scenario_title: str):
    """Initializes interview session with FastAPI backend and displays the opening probe."""
    session_id = f"sess_{uuid.uuid4().hex[:10]}"

    loading_msg = cl.Message(
        content=f"⏳ *Initializing interview session for **{scenario_title}**...*"
    )
    await loading_msg.send()

    try:
        progress = await backend.start_interview(session_id, scenario_title)
    except Exception as e:
        await loading_msg.update(
            content=f"❌ Failed to start interview: {str(e)}\n\nMake sure the backend is running and `GATEWAY_SECRET_TOKEN` matches."
        )
        return

    # Store state in Chainlit user session
    cl.user_session.set("session_id", session_id)
    cl.user_session.set("scenario_title", scenario_title)
    cl.user_session.set("questions_answered", 0)
    cl.user_session.set("status", progress.get("status", "in_progress"))
    cl.user_session.set("can_end", False)

    probe_text = progress.get(
        "current_probe",
        "Please outline your functional and non-functional requirements and high-level architecture.",
    )

    content = f"""# 🎬 Interview Started: {scenario_title}
**Session ID:** `{session_id}`

{_format_probe_card(probe_text, current_turn=1, min_turns=5)}
"""
    await loading_msg.update(content=content)


# ---------------------------------------------------------------------------
# Message Handler (Candidate Turn)
# ---------------------------------------------------------------------------
@cl.on_message
async def on_message(message: cl.Message):
    """Handles candidate answers, diagram attachments, and advances the interview."""
    session_id = cl.user_session.get("session_id")

    # If no active session, treat input as a custom scenario title
    if not session_id:
        custom_title = message.content.strip()
        if not custom_title:
            await cl.Message(content="Please enter a scenario title to begin.").send()
            return
        await start_new_interview(custom_title)
        return

    # Handle special commands
    user_input = message.content.strip()
    if user_input.lower() in ("/end", "end interview", "finish interview"):
        await handle_end_interview(session_id)
        return

    loading_msg = cl.Message(content="🤔 *The interviewer is evaluating your response...*")
    await loading_msg.send()

    # 1. Process attached image diagrams if any
    diagram_analysis = None
    if message.elements:
        for element in message.elements:
            mime = getattr(element, "mime", "") or ""
            if mime.startswith("image/"):
                try:
                    # Read file bytes
                    image_bytes = None
                    if hasattr(element, "content") and element.content:
                        image_bytes = element.content
                    elif hasattr(element, "path") and element.path:
                        with open(element.path, "rb") as f:
                            image_bytes = f.read()

                    if image_bytes:
                        # Analyze diagram via Vision Agent
                        diagram_analysis = await backend.analyze_diagram(
                            image_bytes, mime_type=mime
                        )
                        # Bind diagram analysis to session
                        await backend.update_session_diagram(
                            session_id, diagram_analysis
                        )
                        # Display diagram summary to candidate
                        await cl.Message(
                            content=_format_diagram_card(diagram_analysis)
                        ).send()
                        break
                except Exception as exc:
                    await cl.Message(
                        content=f"⚠️ *Note: Could not analyze diagram image: {exc}*"
                    ).send()

    # 2. Submit candidate answer text
    answer_text = message.content.strip()
    if not answer_text and diagram_analysis:
        answer_text = "Here is my architecture diagram outlining the system components and connections."

    try:
        progress = await backend.submit_answer(session_id, answer_text)
    except Exception as e:
        await loading_msg.update(
            content=f"❌ Error submitting response to backend: {str(e)}"
        )
        return

    # Update session progress
    q_answered = progress.get("questions_answered", 0)
    status = progress.get("status", "in_progress")
    can_end = progress.get("can_end", False) or q_answered >= 5

    cl.user_session.set("questions_answered", q_answered)
    cl.user_session.set("status", status)
    cl.user_session.set("can_end", can_end)

    next_probe = progress.get("current_probe")

    if next_probe:
        current_turn = q_answered + 1
        card = _format_probe_card(next_probe, current_turn=current_turn, min_turns=5)

        actions = []
        if can_end:
            actions = [
                cl.Action(
                    name="end_interview",
                    value=session_id,
                    label="🏁 End Interview & Generate Evaluation",
                    description="Conclude your interview and generate your 7-dimension evaluation report.",
                ),
                cl.Action(
                    name="next_question",
                    value=session_id,
                    label="➕ Practice Next Question",
                    description="Continue answering more Socratic questions.",
                ),
            ]

        await loading_msg.update(content=card, actions=actions)
    else:
        # No more probes or ready to end
        actions = [
            cl.Action(
                name="end_interview",
                value=session_id,
                label="🏁 Generate Evaluation Report",
                description="View your final candidate benchmark and study plan.",
            )
        ]
        await loading_msg.update(
            content=f"""### 🎉 Great job! You have answered {q_answered} questions.
You have completed the required minimum questions for an official evaluation!

Click the button below to generate your comprehensive 7-dimension score report and personalized study curriculum:
""",
            actions=actions,
        )


# ---------------------------------------------------------------------------
# Action Callbacks
# ---------------------------------------------------------------------------
@cl.action_callback("end_interview")
async def on_end_interview(action: cl.Action):
    """Callback triggered when the candidate concludes the interview."""
    session_id = action.value
    await handle_end_interview(session_id)


async def handle_end_interview(session_id: str):
    """Calls the backend to generate the final 7-dimension evaluation report."""
    loading_msg = cl.Message(
        content="""📊 *Synthesizing complete interview transcript and diagrams...*
*Benchmarking against FAANG L3-L6 engineering standards...*
*Generating 7-dimension rubric scores and tailored study plan...*"""
    )
    await loading_msg.send()

    try:
        progress = await backend.end_interview(session_id)
        eval_report = progress.get("evaluation")
        if not eval_report:
            await loading_msg.update(
                content="⚠️ Evaluation data was not returned by the backend."
            )
            return

        report_md = _format_evaluation_report(eval_report)

        restart_actions = [
            cl.Action(
                name="restart_interview",
                value="new",
                label="🔄 Start Another Interview",
                description="Choose another scenario to practice.",
            )
        ]

        await loading_msg.update(content=report_md, actions=restart_actions)
        # Clear session to allow new interview
        cl.user_session.set("session_id", None)

    except httpx.HTTPStatusError as e:
        if e.response.status_code == 409:
            q_count = cl.user_session.get("questions_answered", 0)
            await loading_msg.update(
                content=f"""⚠️ **Minimum Questions Not Yet Met**
You have answered {q_count} / 5 required questions.
Please answer at least 5 questions before ending the interview so the Evaluator Agent has sufficient technical signals to benchmark your performance.
"""
            )
        else:
            await loading_msg.update(
                content=f"❌ Error generating evaluation report: {e.response.text}"
            )
    except Exception as e:
        await loading_msg.update(
            content=f"❌ Error during evaluation: {str(e)}"
        )


@cl.action_callback("next_question")
async def on_next_question(action: cl.Action):
    """Fetches the next Socratic probe question beyond the 5-question minimum."""
    session_id = action.value
    loading_msg = cl.Message(content="🔍 *Generating next Socratic question...*")
    await loading_msg.send()

    try:
        progress = await backend.next_question(session_id)
        next_probe = progress.get("current_probe", "How would you handle disaster recovery?")
        q_answered = progress.get("questions_answered", 5)
        current_turn = q_answered + 1

        actions = [
            cl.Action(
                name="end_interview",
                value=session_id,
                label="🏁 End Interview & Generate Evaluation",
            )
        ]

        card = _format_probe_card(next_probe, current_turn=current_turn, min_turns=5)
        await loading_msg.update(content=card, actions=actions)

    except Exception as e:
        await loading_msg.update(content=f"❌ Error fetching next question: {str(e)}")


@cl.action_callback("restart_interview")
async def on_restart_interview(action: cl.Action):
    """Resets the chat to scenario selection."""
    cl.user_session.clear()
    await on_chat_start()


if __name__ == "__main__":
    import subprocess
    # Convenience execution if run via 'python app_chainlit.py'
    subprocess.run(["chainlit", "run", "app_chainlit.py", "--port", "8001"])
