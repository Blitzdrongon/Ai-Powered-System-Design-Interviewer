# AI-Powered System Design Interviewer

Upload an architecture diagram, explain your design in a live voice interview, and review a score breakdown with feedback on your answers.

## Demo

[![Demo preview showing diagram analysis, live transcription, and an interview report. Open the full video.](docs/demo-preview.gif)](https://media.githubusercontent.com/media/Blitzdrongon/Ai-Powered-System-Design-Interviewer/main/Demo_video.mp4)

**[Open the full demo (2 min 19 sec, MP4, 153 MB)](https://media.githubusercontent.com/media/Blitzdrongon/Ai-Powered-System-Design-Interviewer/main/Demo_video.mp4)** · [View the video file on GitHub](Demo_video.mp4)

---

## Standalone Multimodal Vision Agent (LangChain + Gemini API)

A production-grade, isolated Vision Agent designed to ingest uploaded system design diagrams (whiteboards, digital architecture charts, or hand-drawn sketches) and produce a rigorous, structured architectural graph (`DiagramAnalysis`).

This agent is built to operate in isolation first and easily plug into downstream LangGraph workflows (e.g., Fusion, Probing, and Evaluation agents).

---

## Features

- **Current LangChain v1 & Google GenAI API**: Uses `langchain_google_genai.ChatGoogleGenerativeAI` with `with_structured_output(..., method="json_schema")` and multimodal message blocks.
- **Strict Pydantic v2 Schema & Referential Integrity**: Automatically verifies that every connection's `source_id` and `target_id` resolve to a declared component, component IDs are unique, and bounding boxes satisfy `x_min < x_max` and `y_min < y_max`.
- **Self-Healing Correction Loop**: If output fails validation or referential integrity, the agent feeds the exact validation error back to Gemini in a corrective prompt for up to 2 retries with exponential backoff.
- **Non-Diagram Rejection**: Gracefully classifies non-diagram images (e.g. photos, landscapes) with `is_valid_diagram=False` and empty component maps without hallucinating components.
- **Robust Pillow Preprocessing**: Automatically validates MIME types (PNG, JPG, WEBP), caps maximum dimensions at 2048px preserving aspect ratio, and enforces strict file size thresholds.
- **Debug Visualizer**: Overlays predicted normalized bounding boxes, component names, and types directly onto diagrams in `debug/`.
- **Zero Global Side Effects**: Pure, stateless class with both synchronous (`analyze`) and asynchronous (`aanalyze`) entrypoints.
- **FastAPI Endpoint (Optional)**: Includes a standalone `/analyze` multipart endpoint in `api.py`.

---

## Directory Structure

```text
vision_agent/
  __init__.py          # Public exports (VisionAgent, schemas, errors, utils)
  config.py            # Pydantic BaseSettings configuration
  schemas.py           # DiagramAnalysis, ComponentMap, BoundingBox, validators
  prompts.py           # VISION_SYSTEM_PROMPT and corrective prompts
  image_utils.py       # Pillow preprocessing, downscaling, bbox rendering
  agent.py             # VisionAgent class (synchronous & asynchronous)
  errors.py            # Custom typed exception hierarchy
cli.py                 # CLI interface (--out, --debug-boxes)
api.py                 # FastAPI service with /analyze and /health endpoints
samples/               # 4 test sample diagrams (simple, microservices, messy, non-diagram)
debug/                 # Output JSONs and annotated bounding box images
tests/
  test_schemas.py      # Schema and referential integrity tests
  test_image_utils.py  # Image validation, resizing, and bounding box tests
  test_agent_mock.py   # Mocked model tests (retries, validation corrections)
  test_agent_live.py   # Live Gemini API integration tests
.env.example           # Environment template
README.md              # Documentation
```

---

## Setup & Installation

### Requirements
- Python 3.11+ (tested on Python 3.13)
- Google Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey)

### 1. Install Dependencies
Using `uv` (recommended):
```bash
uv pip install -r requirements.txt
```
Or with standard `pip`:
```bash
pip install -r requirements.txt
```

### 2. Configure Environment Variables
Copy `.env.example` to `.env` and set your key:
```env
GOOGLE_API_KEY=your-gemini-api-key-here
# GEMINI_API_KEY is also accepted as fallback
VISION_MODEL=gemini-2.5-flash
VISION_TEMPERATURE=0.1
```

---

## CLI Usage

Analyze any architecture diagram image directly from the command line:

```bash
# Basic stdout JSON output
python cli.py samples/sample1_simple_web.png

# Save JSON result to file
python cli.py samples/sample2_microservices_rich.png --out debug/sample2_result.json

# Save JSON result and generate annotated bounding box visualization in debug/
python cli.py samples/sample3_messy_handdrawn.png --out debug/sample3_result.json --debug-boxes

# Test non-diagram detection
python cli.py samples/sample4_non_diagram.png --out debug/sample4_result.json
```

---

## Python API Usage

### Synchronous Entrypoint
```python
from pathlib import Path
from vision_agent import VisionAgent

agent = VisionAgent()

# Accepts raw bytes, file path string, or Path object
analysis = agent.analyze(Path("samples/sample1_simple_web.png"))

print(f"Valid Diagram: {analysis.is_valid_diagram}")
print(f"Summary: {analysis.raw_summary}")
print(f"Identified {len(analysis.component_map.components)} components.")

# Serialize to standard Python dictionary / JSON
result_dict = analysis.model_dump()
```

### Asynchronous Entrypoint
```python
import asyncio
from vision_agent import VisionAgent

async def run():
    agent = VisionAgent()
    analysis = await agent.aanalyze("samples/sample2_microservices_rich.png")
    print("Detected pattern:", analysis.detected_architecture_pattern)

asyncio.run(run())
```

---

## Integration with LangGraph (Future State)

The `VisionAgent` is completely decoupled and stateless. When integrating as a LangGraph node:

```python
from vision_agent import VisionAgent

# Initialize once (stateless & thread-safe)
vision_agent = VisionAgent()

def vision_node(state: dict) -> dict:
    """LangGraph node consuming diagram bytes from state."""
    diagram_bytes = state["diagram_bytes"]
    analysis = vision_agent.analyze(diagram_bytes)
    return {"diagram_analysis": analysis.model_dump()}

async def async_vision_node(state: dict) -> dict:
    """Async LangGraph node."""
    diagram_bytes = state["diagram_bytes"]
    analysis = await vision_agent.aanalyze(diagram_bytes)
    return {"diagram_analysis": analysis.model_dump()}
```

---

## Testing

Run the full automated test suite:

```bash
# Run all unit and mock tests (no network calls, fast)
pytest -m "not live"

# Run all tests including live Gemini API integration tests
pytest
```

**Test Coverage Summary:**
- `tests/test_schemas.py`: Referential integrity violations (dangling source/target IDs), duplicate IDs, bounding box coordinate order (`x_min < x_max`), out-of-bounds coords, serialization.
- `tests/test_image_utils.py`: Format validation (PNG, JPEG, WEBP), rejection of invalid formats (GIF/corrupted), downscaling >2048px preserving aspect ratio, file size limit enforcement, bounding box drawing.
- `tests/test_agent_mock.py`: Successful parsing, self-healing correction loop upon validation error, exponential backoff on API errors, exhaustion of retries raising `MaxRetriesExceededError`, async execution.
- `tests/test_agent_live.py`: Real Gemini API verification on diagram structure and non-diagram rejection.

---

## Empirical Findings: Bounding Box Accuracy & Known Limitations

### 1. Bounding Box Accuracy
- **Findings from Samples**:
  - When tested on `sample1_simple_web.png`, `sample2_microservices_rich.png`, and `sample3_messy_handdrawn.png`, Gemini successfully predicts bounding boxes with `x_min < x_max` and `y_min < y_max` within `[0.0, 1.0]`.
  - **Spatial Precision**: The predicted bounding boxes accurately capture the **relative horizontal and vertical order** of components (e.g. Client on left, Load Balancer in middle, Database on right).
  - **Box Coverage**: Boxes frequently tighten around the **text labels and header sections** of components rather than enclosing the full outer boundary box. In complex multi-service layouts, vertical box heights may exhibit slight offsets relative to large enclosing background containers.
- **Recommendation**:
  - For semantic understanding, graph building, and architectural probing, Gemini's bounding boxes provide adequate regional locality (identifying roughly where in the diagram a component is located).
  - If pixel-perfect box cropping or tight element segmentation is required by downstream UI tools, consider combining Gemini's semantic extraction with a local vision model (e.g., an OCR contour/box detector or layout parser) to snap Gemini's approximate boxes to exact contour edges.

### 2. Hand-Drawn & Messy Whiteboards
- The agent accurately classified the messy whiteboard sample (`sample3_messy_handdrawn.png`) with `quality.is_hand_drawn = True`.
- Illegible and ambiguous boxes were reliably extracted into `unclear_elements` and tagged as `type: "unknown"`.

### 3. Non-Diagram Rejection
- When presented with a landscape image (`sample4_non_diagram.png`), the agent reliably set `is_valid_diagram = False`, populated `invalid_reason`, and returned empty component/connection lists.

---

## Optional FastAPI Endpoint

Launch the standalone API server:
```bash
uvicorn api:app --host 0.0.0.0 --port 8000 --reload
```

Interactive OpenAPI docs: `http://localhost:8000/docs`
- `GET /health`: Health and model status.
- `POST /analyze`: Multipart form upload accepting `file`.
