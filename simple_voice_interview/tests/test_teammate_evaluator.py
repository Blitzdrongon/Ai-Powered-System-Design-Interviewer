import asyncio
import importlib
from types import SimpleNamespace
from unittest.mock import AsyncMock

from simple_voice_interview import evaluation_api


def test_api_uses_teammate_pipeline_and_weights(monkeypatch):
    main = importlib.import_module("evaluator agent.main")
    schema = importlib.import_module("evaluator agent.report_schema")
    monkeypatch.setenv("GOOGLE_API_KEY", "fake-test-key")
    monkeypatch.setenv("GEMINI_MODEL", "fake-test-model")
    seen = []
    report = schema.EvaluationReport(
        category_scores=[dict(category=c, score=8, evidence=["I use cache."], explanation="Supported.") for c in schema.CATEGORY_NAMES],
        strengths=[], weaknesses=[], improvement_recommendations=[], study_plan=[], limitations=[])
    def invoke(payload, **kwargs):
        assert kwargs["automatic_function_calling"]["disable"] is True
        seen.append(payload)
        return report
    def model(**kwargs):
        assert kwargs["timeout"] <= 120
        assert kwargs["max_retries"] == 1
        def structured(schema_type, method):
            assert schema_type is schema.EvaluationReport
            assert method == "json_schema"
            return SimpleNamespace(invoke=invoke)
        return SimpleNamespace(with_structured_output=structured)
    monkeypatch.setattr(main, "ChatGoogleGenerativeAI", model)
    monkeypatch.setattr(evaluation_api, "build_evaluator_input", AsyncMock(return_value={
        "transcript": [{"speaker": "Candidate", "text": "I use cache."}],
        "vision_analysis": {"summary": "A Redis cache"},
        "question_and_context": {"question": "Design a system"},
    }))
    result = asyncio.run(evaluation_api._generate("session"))
    assert result.overall_score == 8
    assert result.categories_meta["technical_accuracy"]["weight"] == 30
    assert result.unsupported_evidence == []
    assert len(seen) == 1
    assert "A Redis cache" in seen[0][1]["content"]
    assert "Candidate: I use cache." in seen[0][1]["content"]
