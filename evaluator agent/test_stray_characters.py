import unittest

from pydantic import ValidationError

from report_schema import EvaluationReport, has_stray_characters
from test_evaluator import make_report


class TestStrayCharacters(unittest.TestCase):
    def test_normal_english_text_passes(self):
        self.assertFalse(has_stray_characters("Study replication (e.g., Kafka) - it's key."))

    def test_chinese_character_is_detected(self):
        self.assertTrue(has_stray_characters("single points of failure.\u7dcfLearn how"))

    def test_report_with_stray_character_is_rejected(self):
        report = make_report()
        report["improvement_recommendations"] = ["Fix this.\u7dcfLearn that."]
        with self.assertRaises(ValidationError):
            EvaluationReport.model_validate(report)

    def test_clean_report_is_accepted(self):
        EvaluationReport.model_validate(make_report())


if __name__ == "__main__":
    unittest.main()