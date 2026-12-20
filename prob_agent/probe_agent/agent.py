from __future__ import annotations

import hashlib
import os
from typing import Optional

from dotenv import load_dotenv
import json
from langchain_core.runnables import RunnableLambda
from langchain_groq import ChatGroq

from .schemas import DiagramContext, ProbeQuestions
from .prompts import SYSTEM_PROMPT, USER_TEMPLATE, format_diagram


load_dotenv()


def _cache_key(transcript: str, diagram: Optional[DiagramContext]) -> str:
    """Generate a stable cache key from transcript and diagram."""
    diagram_text = format_diagram(diagram) if diagram else "no_diagram"
    content = f"{transcript}|{diagram_text}"
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


class ProbeGenerator:
    """Generate five validated follow-up questions using Groq JSON mode."""

    def __init__(
        self,
        model_name: Optional[str] = None,
        cache_dir: Optional[str] = None,
    ) -> None:
        self.model_name = model_name or os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")
        self._agent = None
        self._cache = None
        self._cache_dir = cache_dir

        if cache_dir:
            try:
                import diskcache
                self._cache = diskcache.Cache(cache_dir)
            except ImportError:
                pass  # diskcache not available, use memory cache only

        # In-memory fallback cache
        self._memory_cache: dict[str, ProbeQuestions] = {}

    def _build_agent(self):
        if self._agent is not None:
            return self._agent

        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise RuntimeError("GROQ_API_KEY not set in environment")

        model = ChatGroq(
            model=self.model_name,
            api_key=api_key,
            temperature=0.3,
            max_retries=0,
            timeout=20,
        )

        # Use langchain.agents.create_agent directly for minimal middleware stack
        # This avoids the heavy deepagents default middleware (filesystem, subagents, summarization)
        # No synthetic tool call: some models invent a function name and Groq
        # rejects the response before LangChain can validate its arguments.
        instructions = (
            SYSTEM_PROMPT
            + "\nReturn only a JSON object matching this schema. Do not call tools "
              "or wrap the JSON in markdown.\n"
            + json.dumps(ProbeQuestions.model_json_schema())
        )
        self._agent = (
            RunnableLambda(lambda value: [
                {"role": "system", "content": instructions}, *value["messages"]
            ])
            | model.bind(response_format={"type": "json_object"})
            | RunnableLambda(lambda response: {
                "structured_response": ProbeQuestions.model_validate_json(response.content)
            })
        )
        return self._agent

    def _get_cached(self, key: str) -> Optional[ProbeQuestions]:
        """Check cache (disk first, then memory)."""
        if self._cache is not None:
            try:
                cached = self._cache.get(key)
                if cached is not None:
                    return ProbeQuestions.model_validate(cached)
            except Exception:
                pass
        return self._memory_cache.get(key)

    def _set_cached(self, key: str, value: ProbeQuestions) -> None:
        """Store in cache (disk and memory)."""
        if self._cache is not None:
            try:
                self._cache.set(key, value.model_dump())
            except Exception:
                pass
        self._memory_cache[key] = value

    async def generate(
        self, transcript: str, diagram: Optional[DiagramContext] = None
    ) -> ProbeQuestions:
        """Run the agent and return validated ProbeQuestions, with caching."""
        key = _cache_key(transcript, diagram)
        cached = self._get_cached(key)
        if cached is not None:
            return cached

        agent = self._build_agent()
        diagram_text = format_diagram(diagram)
        user_content = USER_TEMPLATE.format(transcript=transcript, diagram_text=diagram_text)

        result = await agent.ainvoke({"messages": [{"role": "user", "content": user_content}]})

        structured = result.get("structured_response")
        if structured is None:
            raise RuntimeError("Agent did not return structured_response")

        if isinstance(structured, dict):
            questions = ProbeQuestions.model_validate(structured)
        elif isinstance(structured, ProbeQuestions):
            questions = structured
        else:
            raise RuntimeError(f"Unexpected structured_response type: {type(structured)}")

        self._set_cached(key, questions)
        return questions
