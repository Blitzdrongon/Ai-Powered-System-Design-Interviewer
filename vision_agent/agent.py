"""Vision Agent — Google Gemini + LangChain, structured output via Pydantic."""

import asyncio
import json
import logging
import time
from pathlib import Path

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import ValidationError

from gemini_keys import next_key, is_quota_error, mark_quota_exhausted
from .config import settings
from .errors import (
    MaxRetriesExceededError,
    VisionAgentAPIError,
)
from .image_utils import load_and_validate_image, to_base64
from .prompts import (
    CORRECTION_PROMPT_TEMPLATE,
    VISION_SYSTEM_PROMPT,
)
from .schemas import DiagramAnalysis


logger = logging.getLogger("evaluation-api.vision")


# ──────────────────────────────────────────────────────────────────────────────
# Google Gemini / LangChain
# ──────────────────────────────────────────────────────────────────────────────


def _build_llm(api_key=None) -> ChatGoogleGenerativeAI:
    """
    Build the Google Gemini vision model.

    The model is configured through .env.

    Example:
        VISION_MODEL=gemini-2.5-pro
        GOOGLE_API_KEY=your_api_key
    """

    return ChatGoogleGenerativeAI(
        model=settings.get_vision_model(),
        google_api_key=api_key or next_key(),
        temperature=None,
        top_p=None,
        timeout=settings.request_timeout_s,
        max_retries=1,  # SDK counts total attempts; our loop owns retries.
        max_output_tokens=settings.max_completion_tokens,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Image handling
# ──────────────────────────────────────────────────────────────────────────────


def _image_content_block(
    raw_bytes: bytes,
    mime_type: str,
) -> dict:
    """
    Build a LangChain multimodal image content block for Google Gemini.

    Gemini accepts images as inline_data with mime_type and base64 data.
    """

    return {
        "type": "media",
        "mime_type": mime_type,
        "data": to_base64(raw_bytes),
    }


# ──────────────────────────────────────────────────────────────────────────────
# Messages
# ──────────────────────────────────────────────────────────────────────────────


def _build_initial_messages(
    raw_bytes: bytes,
    mime_type: str,
) -> list:
    """Build the initial multimodal LangChain conversation for Gemini."""

    return [
        SystemMessage(
            content=VISION_SYSTEM_PROMPT,
        ),
        HumanMessage(
            content=[
                {
                    "type": "text",
                    "text": (
                        "Analyze this system design diagram "
                        "and return the structured JSON."
                    ),
                },
                _image_content_block(
                    raw_bytes,
                    mime_type,
                ),
            ],
        ),
    ]


def _build_correction_messages(
    original_messages: list,
    correction: str,
) -> list:
    """
    Append correction instruction to the conversation.

    The original image remains in the conversation history.
    """

    return original_messages + [
        HumanMessage(
            content=correction,
        ),
    ]


# ──────────────────────────────────────────────────────────────────────────────
# JSON extraction
# ──────────────────────────────────────────────────────────────────────────────


def _parse_response(
    response,
) -> DiagramAnalysis:
    """
    Convert the Gemini/LangChain response into DiagramAnalysis.

    The model is instructed to return JSON, but we still validate
    everything through Pydantic.
    """

    content = response.content

    if not content:
        raise ValueError(
            "Vision model returned an empty response."
        )

    # LangChain normally returns a string here.
    # Keep this defensive in case a provider returns structured content.
    if not isinstance(content, str):
        if isinstance(content, list):
            text_parts = []

            for item in content:
                if isinstance(item, str):
                    text_parts.append(item)
                elif isinstance(item, dict):
                    text = item.get("text")
                    if text:
                        text_parts.append(str(text))

            content = "".join(text_parts)

        else:
            content = str(content)

    content = content.strip()

    if not content:
        raise ValueError(
            "Vision model returned an empty response."
        )

    # Some models may wrap JSON in ```json ... ```
    if content.startswith("```"):
        lines = content.splitlines()

        # Remove opening ```json / ```
        lines = lines[1:]

        # Remove closing ```
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]

        content = "\n".join(lines).strip()

    try:
        data = json.loads(content)

    except json.JSONDecodeError as exc:
        raise ValueError(
            "Vision model did not return valid JSON."
        ) from exc

    try:
        return DiagramAnalysis.model_validate(data)

    except ValidationError:
        raise


# ──────────────────────────────────────────────────────────────────────────────
# Error handling
# ──────────────────────────────────────────────────────────────────────────────


def _is_transient(exc: Exception) -> bool:
    """Return True for errors that are reasonable to retry."""

    if isinstance(exc, TimeoutError):
        return True
    msg = str(exc).lower()

    return (
        "429" in msg
        or "rate limit" in msg
        or "500" in msg
        or "502" in msg
        or "503" in msg
        or "service unavailable" in msg
        or "temporarily unavailable" in msg
        or "timeout" in msg
        or "connection" in msg
        or "connection refused" in msg
    )


# ──────────────────────────────────────────────────────────────────────────────
# Synchronous entrypoint
# ──────────────────────────────────────────────────────────────────────────────


async def _analyze(
    image: str | bytes | Path,
) -> DiagramAnalysis:
    """
    Analyze a system design diagram using Google Gemini.

    Args:
        image:
            File path, Path object, or raw image bytes.

    Returns:
        DiagramAnalysis
    """

    # ── 1. Load + validate image ─────────────────────────────────────────────

    raw_bytes, mime_type = load_and_validate_image(image)

    # ── 2. Build Gemini model ────────────────────────────────────────────────


    # ── 3. Build initial messages ────────────────────────────────────────────

    messages = _build_initial_messages(
        raw_bytes,
        mime_type,
    )

    # ── 4. Retry loop ────────────────────────────────────────────────────────

    last_error: Exception | None = None
    delay = settings.retry_initial_delay

    for attempt in range(
        1,
        settings.max_retries + 2,
    ):

        key = next_key()
        try:
            llm = _build_llm(key)
            logger.info(
                "VisionAgent attempt %d/%d | provider=gemini | model=%s",
                attempt,
                settings.max_retries + 1,
                settings.get_vision_model(),
            )

            response = await asyncio.wait_for(
                llm.ainvoke(messages, automatic_function_calling={"disable": True}),
                timeout=settings.request_timeout_s,
            )

            result = _parse_response(response)

            logger.info(
                "VisionAgent succeeded on attempt %d",
                attempt,
            )

            return result

        # ──────────────────────────────────────────────────────────────────────
        # JSON / Pydantic validation failure
        # ──────────────────────────────────────────────────────────────────────

        except (
            json.JSONDecodeError,
            ValidationError,
            ValueError,
        ) as exc:

            last_error = exc

            logger.warning(
                "stage=vision_validation attempt=%d error=%s",
                attempt,
                type(exc).__name__,
            )

            if attempt <= settings.max_retries:
                correction = (
                    CORRECTION_PROMPT_TEMPLATE.format(
                        error=str(exc),
                    )
                )

                messages = _build_correction_messages(
                    messages,
                    correction,
                )

                await asyncio.sleep(delay)
                delay *= 2

        # ──────────────────────────────────────────────────────────────────────
        # Gemini / transient errors
        # ──────────────────────────────────────────────────────────────────────

        except Exception as exc:

            if is_quota_error(exc):
                mark_quota_exhausted(key)
            if _is_transient(exc) or is_quota_error(exc):
                last_error = exc

                logger.warning(
                    "stage=vision_request attempt=%d error=%s status=%s retry=%s",
                    attempt,
                    type(exc).__name__,
                    getattr(exc, "code", None),
                    attempt <= settings.max_retries,
                )

                if attempt <= settings.max_retries:
                    await asyncio.sleep(delay)
                    delay *= 2
                else:
                    raise VisionAgentAPIError(
                        str(exc)
                    ) from exc

            else:
                raise VisionAgentAPIError(
                    str(exc)
                ) from exc

    # ──────────────────────────────────────────────────────────────────────────
    # All retries failed
    # ──────────────────────────────────────────────────────────────────────────

    raise MaxRetriesExceededError(
        (
            f"VisionAgent failed after "
            f"{settings.max_retries + 1} attempt(s)."
        ),
        last_error=last_error,
        attempts=settings.max_retries + 1,
    )


# ──────────────────────────────────────────────────────────────────────────────
# Async entrypoint
# ──────────────────────────────────────────────────────────────────────────────


async def analyze_async(
    image: str | bytes | Path,
) -> DiagramAnalysis:
    """Cancel requests and retry sleeps when the total analysis budget expires."""
    started = time.monotonic()
    logger.info("stage=vision_analysis status=start model=%s timeout_s=%s",
                settings.get_vision_model(), settings.total_timeout_s)
    try:
        return await asyncio.wait_for(_analyze(image), timeout=settings.total_timeout_s)
    finally:
        logger.info("stage=vision_analysis status=end elapsed_s=%.3f", time.monotonic() - started)


def analyze(image: str | bytes | Path) -> DiagramAnalysis:
    """Synchronous entrypoint for scripts; async callers should use analyze_async."""
    return asyncio.run(analyze_async(image))


# ──────────────────────────────────────────────────────────────────────────────
# LangGraph node
# ──────────────────────────────────────────────────────────────────────────────


def as_langgraph_node(state: dict) -> dict:
    """
    LangGraph adapter.

    Reads:
        state["image"]

    Writes:
        state["diagram_analysis"]
    """

    image = state.get("image")

    if image is None:
        raise ValueError(
            "State must contain an 'image' key"
        )

    result = analyze(image)

    return {
        **state,
        "diagram_analysis": result,
    }