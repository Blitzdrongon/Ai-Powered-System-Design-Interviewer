"""Adapt saved Vision output to the Probe Agent without another model call."""
import asyncio
import logging

from prob_agent.probe_agent.schemas import DiagramContext
from vision_agent.schemas import DiagramAnalysis
from .diagrams import get_diagram

logger = logging.getLogger("simple-voice-agent")


async def load_probe_diagram(room_name: str) -> DiagramContext | None:
    try:
        saved = await asyncio.wait_for(get_diagram(room_name), timeout=3.0)
        if saved is None:
            logger.info("[ProbeContext] room=%s diagram=missing mode=transcript_only", room_name)
            return None
        analysis = DiagramAnalysis.model_validate(saved)
        if not analysis.is_valid_diagram:
            logger.info("[ProbeContext] room=%s diagram=invalid mode=transcript_only", room_name)
            return None
        context = DiagramContext.model_validate(analysis.model_dump(mode="json"))
        logger.info("[ProbeContext] room=%s diagram=loaded components=%d connections=%d",
                    room_name, len(context.component_map.components), len(context.component_map.connections))
        return context
    except Exception as exc:
        # A locked/unavailable SQLite database must not block the voice interview.
        logger.warning("[ProbeContext] room=%s diagram=unavailable reason=%s mode=transcript_only",
                       room_name, type(exc).__name__)
        return None
