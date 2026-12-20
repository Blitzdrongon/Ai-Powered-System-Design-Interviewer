"""Exercise the installed LangChain/Google adapter with no network requests."""
import importlib
import logging

from google.genai import models, types


def test_structured_report_disables_sdk_afc(monkeypatch, caplog):
    main = importlib.import_module("evaluator agent.main")
    schema = importlib.import_module("evaluator agent.report_schema")
    monkeypatch.setenv("GOOGLE_API_KEY", "fake-key")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")
    monkeypatch.setattr(models.Models, "_logged_afc_warning", False)
    report = schema.EvaluationReport(
        category_scores=[dict(category=c, score=8, evidence=["I use cache."], explanation="Supported.")
                         for c in schema.CATEGORY_NAMES],
        strengths=[], weaknesses=[], improvement_recommendations=[], study_plan=[], limitations=[])
    calls = []
    def fake_generate(self, *, model, contents, config):
        assert config.automatic_function_calling.disable is True
        assert config.response_mime_type == "application/json"
        calls.append(model)
        return types.GenerateContentResponse(candidates=[types.Candidate(
            content=types.Content(role="model", parts=[types.Part(text=report.model_dump_json())]),
            finish_reason="STOP")])
    monkeypatch.setattr(models.Models, "_generate_content", fake_generate)
    with caplog.at_level(logging.WARNING, logger="google_genai.models"):
        result = main.evaluate({"interview_transcript": "I use cache."}, main.load_json_file(main.CONFIG_PATH))
    assert result.overall_score == 8
    assert len(calls) == 1
    assert "Direct use of automatic function calling" not in caplog.text
