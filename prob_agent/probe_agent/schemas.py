from __future__ import annotations

from typing import Any, Literal, Optional
from pydantic import BaseModel, Field


QuestionTarget = Literal["gap", "contradiction", "vague_claim", "tradeoff", "scale", "failure_mode"]


class ComponentMap(BaseModel):
    components: list[dict[str, Any]] = Field(default_factory=list)
    connections: list[dict[str, Any]] = Field(default_factory=list)


class DiagramContext(BaseModel):
    is_valid_diagram: bool = False
    invalid_reason: Optional[str] = None
    summary: str = ""
    detected_architecture_pattern: Optional[str] = None
    component_map: ComponentMap = Field(default_factory=ComponentMap)
    is_hand_drawn: bool = False
    unclear_elements: list[str] = Field(default_factory=list)


class ProbeQuestion(BaseModel):
    question: str
    target: QuestionTarget
    rationale: str
    evidence: str


class ProbeQuestions(BaseModel):
    questions: list[ProbeQuestion] = Field(min_length=5, max_length=5)