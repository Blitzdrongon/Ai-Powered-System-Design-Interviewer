import unittest

from pydantic import ValidationError

from evidence_check import find_unsupported_evidence
from report_schema import CATEGORY_NAMES, EvaluationReport
from scoring import calculate_overall_score, load_config


def make_category(name, score=7, evidence=None, limitations=None):
    """Build one category result as a dictionary."""
    if evidence is None:
        evidence = ["some quote"]
    return {
        "category": name,
        "score": score,
        "evidence": evidence,
        "explanation": "Because of the evidence.",
        "limitations": limitations,
    }


def make_report(categories=None):
    """Build a complete valid report as a dictionary."""
    if categories is None:
        categories = [make_category(name) for name in CATEGORY_NAMES]
    return {
        "category_scores": categories,
        "strengths": ["A strength"],
        "weaknesses": ["A weakness"],
        "improvement_recommendations": ["A recommendation"],
        "study_plan": [
            {"topic": "A topic", "why_it_matters": "A reason", "actions": ["An action"]}
        ],
        "limitations": [],
    }


class TestScoring(unittest.TestCase):
    def setUp(self):
        self.config = load_config()

    def test_all_categories_scored(self):
        scores = {
            "technical_accuracy": 8,
            "problem_solving": 6,
            "communication": 7,
            "diagram_reasoning": 7,
            "question_relevance": 9,
        }
        self.assertEqual(calculate_overall_score(scores, self.config), 7.25)

    def test_null_category_is_renormalized(self):
        scores = {
            "technical_accuracy": 8,
            "problem_solving": 6,
            "communication": None,
            "diagram_reasoning": 7,
            "question_relevance": 9,
        }
        self.assertEqual(calculate_overall_score(scores, self.config), 7.29)

    def test_all_null_returns_none(self):
        scores = {name: None for name in CATEGORY_NAMES}
        self.assertIsNone(calculate_overall_score(scores, self.config))

    def test_unknown_category_is_rejected(self):
        with self.assertRaises(ValueError):
            calculate_overall_score({"made_up_category": 5}, self.config)


class TestReportSchema(unittest.TestCase):
    def test_valid_report_is_accepted(self):
        report = EvaluationReport.model_validate(make_report())
        self.assertEqual(len(report.category_scores), 5)

    def test_score_without_evidence_is_rejected(self):
        categories = [make_category(name) for name in CATEGORY_NAMES]
        categories[0] = make_category("technical_accuracy", score=8, evidence=[])
        with self.assertRaises(ValidationError):
            EvaluationReport.model_validate(make_report(categories))

    def test_null_score_without_limitations_is_rejected(self):
        categories = [make_category(name) for name in CATEGORY_NAMES]
        categories[1] = make_category("problem_solving", score=None, evidence=[])
        with self.assertRaises(ValidationError):
            EvaluationReport.model_validate(make_report(categories))

    def test_null_score_with_limitations_is_accepted(self):
        categories = [make_category(name) for name in CATEGORY_NAMES]
        categories[1] = make_category(
            "problem_solving",
            score=None,
            evidence=[],
            limitations="The question did not test problem solving.",
        )
        report = EvaluationReport.model_validate(make_report(categories))
        self.assertIsNone(report.category_scores[1].score)

    def test_score_above_10_is_rejected(self):
        categories = [make_category(name) for name in CATEGORY_NAMES]
        categories[0] = make_category("technical_accuracy", score=11)
        with self.assertRaises(ValidationError):
            EvaluationReport.model_validate(make_report(categories))

    def test_missing_category_is_rejected(self):
        categories = [make_category(name) for name in CATEGORY_NAMES[:4]]
        with self.assertRaises(ValidationError):
            EvaluationReport.model_validate(make_report(categories))

    def test_duplicate_category_is_rejected(self):
        names = CATEGORY_NAMES[:4] + [CATEGORY_NAMES[0]]
        categories = [make_category(name) for name in names]
        with self.assertRaises(ValidationError):
            EvaluationReport.model_validate(make_report(categories))


class TestEvidenceCheck(unittest.TestCase):
    def setUp(self):
        self.interview = {
            "interview_transcript": "Candidate: A hash table stores key-value pairs."
        }

    def _report_with_quote(self, quote):
        return {
            "category_scores": [
                {"category": "technical_accuracy", "evidence": [quote]}
            ]
        }

    def test_real_quote_passes(self):
        report = self._report_with_quote("A hash table stores key-value pairs.")
        self.assertEqual(find_unsupported_evidence(report, self.interview), [])

    def test_invented_quote_is_flagged(self):
        report = self._report_with_quote("Hash tables use magic.")
        self.assertEqual(
            find_unsupported_evidence(report, self.interview),
            [("technical_accuracy", "Hash tables use magic.")],
        )

    def test_formatting_differences_are_ignored(self):
        report = self._report_with_quote("a HASH   table stores key-value pairs")
        self.assertEqual(find_unsupported_evidence(report, self.interview), [])


if __name__ == "__main__":
    unittest.main()