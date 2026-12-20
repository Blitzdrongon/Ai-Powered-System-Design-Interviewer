import unicodedata
from typing import Literal

from pydantic import BaseModel, Field, model_validator

# The five rubric categories (same names as in evaluator_config.json)
CATEGORY_NAMES = [
    "technical_accuracy",
    "problem_solving",
    "communication",
    "diagram_reasoning",
    "question_relevance",
]

CategoryName = Literal[
    "technical_accuracy",
    "problem_solving",
    "communication",
    "diagram_reasoning",
    "question_relevance",
]


def iter_strings(value):
    """Walk through nested data and yield every piece of text in it."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from iter_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from iter_strings(item)


def has_stray_characters(text):
    """True if the text contains Chinese, Japanese or Korean characters."""
    for char in text:
        name = unicodedata.name(char, "")
        if name.startswith(("CJK", "HIRAGANA", "KATAKANA", "HANGUL")):
            return True
    return False


class CategoryScore(BaseModel):
    """The result for ONE rubric category."""

    category: CategoryName
    # 0 to 10, or None (null in JSON) when the category cannot be assessed
    score: float | None = Field(default=None, ge=0, le=10)
    # Short pieces of proof taken from the transcript or diagram analysis
    evidence: list[str]
    explanation: str
    # Why the score is missing or uncertain (required when score is null)
    limitations: str | None = None

    @model_validator(mode="after")
    def check_evidence_rules(self):
        if self.score is not None and len(self.evidence) == 0:
            raise ValueError(
                f"{self.category}: a score needs at least one piece of evidence."
            )
        if self.score is None and not self.limitations:
            raise ValueError(
                f"{self.category}: a null score needs a limitations explanation."
            )
        return self


class StudyPlanItem(BaseModel):
    """One topic in the personalized study plan."""

    topic: str
    why_it_matters: str
    actions: list[str]


class EvaluationReport(BaseModel):
    """The full evaluation report."""

    category_scores: list[CategoryScore]
    strengths: list[str]
    weaknesses: list[str]
    improvement_recommendations: list[str]
    study_plan: list[StudyPlanItem]
    # Calculated by our own code later, not by the AI
    overall_score: float | None = Field(default=None, ge=0, le=10)
    limitations: list[str]

    @model_validator(mode="after")
    def check_all_categories_present(self):
        found = sorted(item.category for item in self.category_scores)
        if found != sorted(CATEGORY_NAMES):
            raise ValueError(
                "category_scores must contain each of the 5 categories exactly once."
            )
        return self

    @model_validator(mode="after")
    def check_no_stray_characters(self):
        for text in iter_strings(self.model_dump()):
            if has_stray_characters(text):
                raise ValueError(
                    "The report contains unexpected Chinese, Japanese or Korean "
                    "characters. This is usually a model glitch. Please run again."
                )
        return self