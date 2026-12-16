"""Unit tests for the current local MentalBERT classifier wrapper."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import torch

from modules.schizophrenia import classifier as module


class TestTextClassifier(unittest.TestCase):
    def setUp(self):
        self.tokenizer = Mock(return_value={"input_ids": torch.tensor([[101, 42, 102]])})
        self.model = Mock()
        self.model.config = SimpleNamespace(max_position_embeddings=512)

    def classifier_for(self, logits):
        self.model.return_value = SimpleNamespace(logits=torch.tensor([logits]))
        return module.MentalBERTClassifier(self.tokenizer, self.model)

    def test_valid_text_and_character_limit(self):
        for text in (None, 1, True, [], "", " \n\t", "a" * 4001):
            with self.subTest(text_type=type(text).__name__), self.assertRaises(module.InvalidTextError):
                module.validate_text(text)
        module.validate_text("a" * 4000)

    def test_predictions_map_only_to_existing_nonclinical_categories(self):
        for label, category in module.CATEGORIES.items():
            with self.subTest(label=label):
                classifier = self.classifier_for([1.0, 0.0] if label == 0 else [0.0, 1.0])
                result = classifier.analyze("A synthetic sentence for testing.")
                self.assertEqual(result["category"], category)
                self.assertEqual(result["model_id"], module.MODEL_ID)
                self.assertEqual(result["limitations"], list(module.LIMITATIONS))
                self.assertEqual(set(result), {"category", "model_id", "limitations"})
                self.tokenizer.assert_called_with(
                    "A synthetic sentence for testing.",
                    return_tensors="pt",
                    truncation=False,
                    verbose=False,
                )

    def test_invalid_text_does_not_reach_tokenizer_or_model(self):
        classifier = self.classifier_for([1.0, 0.0])
        with self.assertRaises(module.InvalidTextError):
            classifier.analyze("   ")
        self.tokenizer.assert_not_called()
        self.model.assert_not_called()

    def test_model_token_limit_is_enforced(self):
        self.model.config.max_position_embeddings = 2
        classifier = self.classifier_for([1.0, 0.0])
        with self.assertRaises(module.InvalidTextError):
            classifier.analyze("A sentence that tokenizes too long.")
        self.model.assert_not_called()

    def test_unexpected_class_is_not_mapped_to_general(self):
        classifier = self.classifier_for([0.0, 0.0, 1.0])
        with self.assertRaises(KeyError):
            classifier.analyze("A synthetic sentence.")

    def test_local_loader_uses_safetensors_and_disables_remote_code(self):
        tokenizer = Mock()
        model = Mock()
        model.config = SimpleNamespace(num_labels=2)
        with tempfile.TemporaryDirectory() as directory, \
                patch("transformers.AutoTokenizer.from_pretrained", return_value=tokenizer) as load_tokenizer, \
                patch("transformers.AutoModelForSequenceClassification.from_pretrained", return_value=model) as load_model:
            loaded = module.load_classifier(directory)

        self.assertIsInstance(loaded, module.MentalBERTClassifier)
        self.assertIs(loaded.tokenizer, tokenizer)
        self.assertIs(loaded.model, model)
        load_tokenizer.assert_called_once_with(
            str(Path(directory)), local_files_only=True, trust_remote_code=False
        )
        load_model.assert_called_once_with(
            str(Path(directory)), local_files_only=True,
            trust_remote_code=False, use_safetensors=True
        )
        model.to.assert_called_once_with("cpu")
        model.eval.assert_called_once()

    def test_wrong_label_count_is_reported_as_safe_load_failure(self):
        model = Mock()
        model.config = SimpleNamespace(num_labels=3)
        with tempfile.TemporaryDirectory() as directory, \
                patch("transformers.AutoTokenizer.from_pretrained", return_value=Mock()), \
                patch("transformers.AutoModelForSequenceClassification.from_pretrained", return_value=model):
            with self.assertRaises(module.ModelsUnavailableError):
                module.load_classifier(directory)

    def test_missing_local_files_are_reported_as_safe_load_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(module.ModelsUnavailableError):
                module.load_classifier(directory)

    def test_successful_load_is_cached_and_failed_load_can_retry(self):
        with patch.object(module, "_classifier", None), patch.object(module, "load_classifier") as loader:
            loader.side_effect = [module.ModelsUnavailableError(), Mock()]
            with self.assertRaises(module.ModelsUnavailableError):
                module.get_classifier()
            loaded = module.get_classifier()
            self.assertIs(loaded, module.get_classifier())
            self.assertEqual(loader.call_count, 2)


if __name__ == "__main__":
    unittest.main()
