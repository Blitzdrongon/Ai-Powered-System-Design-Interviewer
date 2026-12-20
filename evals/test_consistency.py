import json
import sys
from importlib import import_module
from unittest.mock import Mock

import pytest

from evals import consistency as bench


def test_demo_math():
    scores = [r["overall"] for r in bench.demo_scores()]
    assert scores == [6.7, 7, 7.3]
    assert bench.measure(scores) == dict(scored=3, nulls=0, changed_assessability=False,
                                         mean=7, sample_sd=0.3, range=0.6)


def test_null_is_not_zero_or_a_failure():
    assert bench.measure([None, None])["mean"] is None
    assert bench.measure([None, 0])["sample_sd"] is None
    assert bench.measure([None, 0])["changed_assessability"]
    assert bench.measure([None, 0, 2])["mean"] == 1


def test_aggregate_only_counts_fully_scored_cases():
    records = [{"case": case, "scores": {"overall": v}}
               for case, values in {"a": [6, 7], "b": [8, 9.1], "c": [None, 9], "d": [5]}.items()
               for v in values]
    records.append({"case": "d", "error": "TimeoutError"})
    _, total = bench.summarize(records, "abcd", 2, [])
    assert total == dict(planned=8, attempted=8, successful=7, cases=4,
                         complete_overall_cases=2, within_one_point=1)


def test_failures_stop_and_do_not_leak(tmp_path):
    evaluate = Mock(side_effect=[{"overall": 7}, TimeoutError("private"), RuntimeError("key")])
    records = bench.run({"a": {}}, 5, evaluate, tmp_path, 0)
    assert len(records) == evaluate.call_count == 3
    log = (tmp_path / "runs.jsonl").read_text()
    assert "private" not in log and "key" not in log
    assert [json.loads(line) for line in log.splitlines()] == records


@pytest.fixture
def fake_provider(monkeypatch, tmp_path):
    main = import_module("evaluator agent.main")
    model = Mock()
    monkeypatch.setattr(main, "ChatGoogleGenerativeAI", model)
    monkeypatch.setenv("GEMINI_API_KEYS", "dummy")
    monkeypatch.setenv("GEMINI_MODEL", "test-model")
    monkeypatch.setenv("EVAL_LOG_FILE", str(tmp_path / "test.log"))
    monkeypatch.setattr(bench, "HERE", tmp_path)
    return model.return_value.with_structured_output.return_value.invoke


def test_preview_never_calls_model(fake_provider, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["consistency"])
    assert bench.main() == 0
    fake_provider.assert_not_called()


def test_pipeline_reuses_input_and_calculates_scores(fake_provider, monkeypatch, tmp_path):
    report = bench.read_json(bench.AGENT / "evaluation_report_system_design.json")
    report["overall_score"] = None
    fake_provider.return_value = report
    monkeypatch.setattr(sys, "argv", ["consistency", "--live", "--delay", "0"])
    assert bench.main() == 0
    assert fake_provider.call_count == 3
    assert all(call == fake_provider.call_args for call in fake_provider.call_args_list)
    log = next(tmp_path.rglob("runs.jsonl"))
    assert [json.loads(line)["scores"]["overall"] for line in log.read_text().splitlines()] == [5.85]*3


def test_full_suite():
    assert len(bench.load_cases(True)) == 10
