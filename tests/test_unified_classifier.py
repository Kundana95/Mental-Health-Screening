"""Tests for the separate all-in-one experimental text classifier adapter."""

import unittest
from unittest.mock import Mock, patch

from modules.unified import classifier


def fake_prediction(**overrides):
    result = {
        "label": "anxiety",
        "title": "Anxiety-related community",
        "scores": {label: 0.2 for label in classifier.LABELS},
        "unclear": False,
        "short_text_warning": False,
        "decided_by": "MentalBERT",
        "crisis_flag": False,
    }
    result.update(overrides)
    return result


class TestUnifiedTextClassifier(unittest.TestCase):
    def test_accepts_valid_text_and_rejects_empty_or_oversized_text(self):
        classifier.validate_text("A synthetic sentence for the test.")
        for invalid in (None, 42, "", " \n ", "x" * 4001):
            with self.subTest(value_type=type(invalid).__name__), self.assertRaises(classifier.InvalidUnifiedTextError):
                classifier.validate_text(invalid)

    def test_preserves_five_scores_and_classifier_indicators_without_echoing_text(self):
        predictor = Mock()
        predictor.predict.return_value = fake_prediction(
            crisis_flag=True,
            short_text_warning=True,
            decided_by="rule: fixed synthetic rule",
        )
        result = classifier.UnifiedTextClassifier(predictor).analyze("Synthetic input only.")

        self.assertEqual(result["label"], "anxiety")
        self.assertEqual(set(result["scores"]), set(classifier.LABELS))
        self.assertTrue(result["crisis_flag"])
        self.assertTrue(result["short_text_warning"])
        self.assertTrue(result["decided_by"].startswith("rule:"))
        self.assertNotIn("text", result)
        self.assertNotIn("Synthetic input only.", repr(result))

    def test_rejects_unknown_labels_or_malformed_scores(self):
        for prediction in (
            fake_prediction(label="unknown"),
            fake_prediction(scores={"anxiety": 1.2}),
            fake_prediction(scores={label: True for label in classifier.LABELS}),
        ):
            with self.subTest(prediction=prediction["label"]), self.assertRaises(RuntimeError):
                classifier.UnifiedTextClassifier(Mock(predict=Mock(return_value=prediction))).analyze("Synthetic input.")

    def test_predictor_exceptions_are_sanitized(self):
        predictor = Mock()
        predictor.predict.side_effect = RuntimeError("private synthetic detail")
        with self.assertRaisesRegex(RuntimeError, "The text could not be classified") as raised:
            classifier.UnifiedTextClassifier(predictor).analyze("Synthetic input.")
        self.assertNotIn("private synthetic detail", str(raised.exception))

    def test_loader_uses_local_safe_transformers_and_caches_no_remote_code(self):
        from types import SimpleNamespace

        model = Mock()
        model.config.num_labels = 5
        tokenizer = Mock()
        predictor = SimpleNamespace(Classifier=Mock(return_value=Mock(predict=Mock(return_value=fake_prediction()))))
        paths = {"mh_predict.py": Mock()}
        metadata_versions = {"torch": "2.15.0+cpu", "transformers": "5.27.1", "safetensors": "0.8.0"}
        with patch.object(classifier.sys, "version_info", (3, 13, 17)), \
                patch.object(classifier.metadata, "version", side_effect=metadata_versions.__getitem__), \
                patch.object(classifier, "_verify_bundle", return_value=(paths, {"labels": list(classifier.LABELS), "max_len": 256, "temperature": 0.9}, {})), \
                patch.object(classifier, "_load_predictor_source", return_value=predictor), \
                patch("transformers.AutoTokenizer.from_pretrained", return_value=tokenizer) as load_tokenizer, \
                patch("transformers.AutoModelForSequenceClassification.from_pretrained", return_value=model) as load_model:
            loaded = classifier.load_classifier()

        self.assertIsInstance(loaded, classifier.UnifiedTextClassifier)
        load_tokenizer.assert_called_once_with(
            str(classifier.MODEL_DIRECTORY / "mentalbert"), local_files_only=True, trust_remote_code=False
        )
        load_model.assert_called_once_with(
            str(classifier.MODEL_DIRECTORY / "mentalbert"), local_files_only=True,
            trust_remote_code=False, use_safetensors=True,
        )
        model.to.assert_called_once_with("cpu")
        model.eval.assert_called_once()

    def test_loading_failure_does_not_expose_paths_or_details(self):
        with patch.object(classifier.sys, "version_info", (3, 13, 17)), \
                patch.object(classifier.metadata, "version", side_effect=RuntimeError("private path")):
            with self.assertRaises(classifier.UnifiedModelUnavailableError) as raised:
                classifier.load_classifier()
        self.assertEqual(str(raised.exception), "Unified text classification is temporarily unavailable.")
        self.assertNotIn("private path", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
