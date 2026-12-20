import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from main import (
    EvaluatorError,
    check_environment,
    hide_secrets,
    load_json_file,
    validate_interview_input,
)


class TestInputValidation(unittest.TestCase):
    def test_valid_input_passes(self):
        data = {
            "interview_transcript": "Candidate: hello",
            "vision_agent_analysis": "A diagram",
            "question_and_context": {},
        }
        validate_interview_input(data)  # should not raise

    def test_missing_keys_are_reported(self):
        with self.assertRaises(EvaluatorError) as context:
            validate_interview_input({"interview_transcript": "Candidate: hello"})
        self.assertIn("vision_agent_analysis", str(context.exception))

    def test_empty_transcript_is_rejected(self):
        data = {
            "interview_transcript": "   ",
            "vision_agent_analysis": "A diagram",
            "question_and_context": {},
        }
        with self.assertRaises(EvaluatorError):
            validate_interview_input(data)

    def test_input_that_is_not_an_object_is_rejected(self):
        with self.assertRaises(EvaluatorError):
            validate_interview_input(["not", "an", "object"])


class TestLoadJsonFile(unittest.TestCase):
    def test_missing_file_gives_clear_error(self):
        with self.assertRaises(EvaluatorError) as context:
            load_json_file(Path("this_file_does_not_exist.json"))
        self.assertIn("Could not find", str(context.exception))

    def test_broken_json_gives_clear_error(self):
        with tempfile.TemporaryDirectory() as folder:
            bad_file = Path(folder) / "broken.json"
            bad_file.write_text("{ this is not json", encoding="utf-8")
            with self.assertRaises(EvaluatorError) as context:
                load_json_file(bad_file)
        self.assertIn("not valid JSON", str(context.exception))


class TestEnvironmentAndSecrets(unittest.TestCase):
    def test_missing_api_key_is_reported(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(EvaluatorError) as context:
                check_environment()
        self.assertIn("GOOGLE_API_KEY", str(context.exception))

    def test_missing_model_is_reported(self):
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "fake-key"}, clear=True):
            with self.assertRaises(EvaluatorError) as context:
                check_environment()
        self.assertIn("GEMINI_MODEL", str(context.exception))

    def test_api_key_is_hidden_in_text(self):
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "fake-secret-123"}):
            cleaned = hide_secrets("Request failed for key fake-secret-123 today")
        self.assertNotIn("fake-secret-123", cleaned)
        self.assertIn("[HIDDEN]", cleaned)


if __name__ == "__main__":
    unittest.main()