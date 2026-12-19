"""HTTP tests for the unified text analysis endpoint."""

import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from api import app
from modules.unified.classifier import LABELS, LIMITATIONS

VALID_TEXT = "This synthetic neutral passage contains enough words to exercise the experimental text classification endpoint in testing."


def fake_result():
    return {
        "model_id": "mh-classifier-final-v1",
        "label": "ordinary",
        "title": "Ordinary text",
        "scores": {label: 0.2 for label in LABELS},
        "unclear": False,
        "short_text_warning": False,
        "decided_by": "MentalBERT",
        "crisis_flag": False,
        "limitations": list(LIMITATIONS),
    }


class TestUnifiedApi(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_valid_synthetic_submission_returns_all_category_scores_without_echoing_text(self):
        classifier = Mock()
        classifier.analyze.return_value = fake_result()
        text = VALID_TEXT
        with patch("modules.unified.api.get_classifier", return_value=classifier):
            response = self.client.post("/api/unified/analyze", json={"text": text})

        self.assertEqual(response.status_code, 200)
        result = response.json()
        classifier.analyze.assert_called_once_with(text)
        self.assertEqual(result["label"], "ordinary")
        self.assertEqual(set(result["scores"]), set(LABELS))
        self.assertEqual(result["limitations"], list(LIMITATIONS))
        self.assertNotIn(text, response.text)

    def test_full_unicode_character_limit_is_accepted_without_truncation(self):
        classifier = Mock()
        classifier.analyze.return_value = fake_result()
        text = VALID_TEXT + "🌿" * (4000 - len(VALID_TEXT))
        with patch("modules.unified.api.get_classifier", return_value=classifier):
            response = self.client.post("/api/unified/analyze", json={"text": text})
        self.assertEqual(response.status_code, 200)
        classifier.analyze.assert_called_once_with(text)

    def test_empty_wrong_type_extra_or_oversized_submission_is_rejected_safely(self):
        for payload in ({"text": " "}, {"text": 7}, {"text": "valid text", "extra": "private"}, {"text": "x" * 4001}):
            with self.subTest(keys=list(payload)):
                response = self.client.post("/api/unified/analyze", json=payload)
                self.assertEqual(response.status_code, 422)
                self.assertNotIn("private", response.text)

    def test_missing_model_returns_generic_unavailable_error(self):
        with patch("modules.unified.api.get_classifier", side_effect=RuntimeError("local path secret")):
            response = self.client.post("/api/unified/analyze", json={"text": VALID_TEXT})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("local path secret", response.text)

    def test_bad_prediction_is_sanitized(self):
        classifier = Mock()
        classifier.analyze.side_effect = RuntimeError("private model error")
        with patch("modules.unified.api.get_classifier", return_value=classifier):
            response = self.client.post("/api/unified/analyze", json={"text": VALID_TEXT})
        self.assertEqual(response.status_code, 500)
        self.assertNotIn("private model error", response.text)


if __name__ == "__main__":
    unittest.main()
