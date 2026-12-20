"""
FastAPI micro-service for the Vision Agent.

Endpoints:
    POST /analyze          multipart/form-data, field: file (image)
    GET  /health           liveness probe
"""

import logging
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from vision_agent.agent import aanalyze
from vision_agent.errors import InvalidImageError, MaxRetriesExceededError, VisionAgentAPIError
from vision_agent.schemas import DiagramAnalysis

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Vision Agent",
    description="System design diagram analyzer powered by Gemini",
    version="2.0.0",
)


@app.get("/health", tags=["meta"])
async def health() -> dict:
    return {"status": "ok", "service": "vision_agent"}


@app.post("/analyze", response_model=DiagramAnalysis, tags=["analysis"])
async def analyze_diagram(file: UploadFile = File(...)) -> JSONResponse:
    """
    Upload a system design diagram image and receive a structured JSON analysis.

    - **file**: Image file (JPEG, PNG, WEBP, GIF, BMP, TIFF), max 15 MB.
    """
    content_type = file.content_type or ""
    if not content_type.startswith("image/"):
        raise HTTPException(
            status_code=415,
            detail=f"Unsupported media type: '{content_type}'. Please upload an image file.",
        )

    raw_bytes = await file.read()
    logger.info("Received file '%s' (%d bytes)", file.filename, len(raw_bytes))

    try:
        result = await aanalyze(raw_bytes)
        return JSONResponse(content=result.model_dump())

    except InvalidImageError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    except VisionAgentAPIError as exc:
        logger.error("API error: %s", exc)
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    except MaxRetriesExceededError as exc:
        logger.error("Max retries exceeded: %s | last: %s", exc, exc.last_error)
        raise HTTPException(
            status_code=503,
            detail=f"Vision Agent failed after {exc.attempts} attempt(s). Try again shortly.",
        ) from exc
