"""Tests that the combined service reuses every existing compatible module."""

import unittest
from unittest.mock import Mock, patch

from modules.assessment_result import CONTEXT_OPTIONS
from modules.unified.assessment import InvalidCombinedAssessmentError, run_combined_assessment


def valid_submission():
    return {
        "text": "This synthetic neutral passage contains enough words to exercise the combined assessment workflow in testing.",
        "phq9_responses": [0, 0, 0, 0, 0, 0, 0, 0, 1],
        "gad7_responses": [0] * 7,
        "context_answers": {key: options[0] for key, options in CONTEXT_OPTIONS.items()},
        "bipolar_answers": {
            "Sadness": "Seldom", "Euphoric": "Sometimes", "Exhausted": "Usually",
            "Sleep dissorder": "Seldom", "Mood Swing": "NO", "Aggressive Response": "NO",
            "Admit Mistakes": "YES", "Overthinking": "NO", "Concentration": 5, "Optimisim": 6,
        },
    }


def fake_unified_result():
    from modules.unified.classifier import LABELS, LIMITATIONS
    return {
        "model_id": "mh-classifier-final-v1", "label": "ordinary", "title": "Ordinary text",
        "scores": {label: 0.2 for label in LABELS}, "unclear": False,
        "short_text_warning": False, "decided_by": "MentalBERT", "crisis_flag": False,
        "limitations": list(LIMITATIONS),
    }


class TestCombinedAssessmentService(unittest.TestCase):
    def setUp(self):
        self.submission = valid_submission()
        self.unified = Mock()
        self.unified.analyze.return_value = fake_unified_result()
        self.schizophrenia = Mock()
        self.schizophrenia.analyze.return_value = {
            "category": "general_community", "model_id": "mentalbert-v6", "limitations": ["experimental"]
        }
        self.bipolar = Mock()
        self.bipolar.analyze.return_value = {"category": "No Bipolar Indication", "limitations": ["experimental"]}

    def run_service(self):
        with patch("modules.unified.assessment.get_unified_classifier", return_value=self.unified), \
                patch("modules.unified.assessment.get_schizophrenia_classifier", return_value=self.schizophrenia), \
                patch("modules.unified.assessment.get_bipolar_classifier", return_value=self.bipolar):
            return run_combined_assessment(**self.submission)

    def test_reuses_text_bipolar_and_existing_phq9_gad7_services(self):
        result = self.run_service()
        text = self.submission["text"]
        self.unified.analyze.assert_called_once_with(text)
        self.schizophrenia.analyze.assert_called_once_with(text)
        self.bipolar.analyze.assert_called_once_with(self.submission["bipolar_answers"])
        self.assertEqual(result["depression"]["questionnaire_results"]["PHQ-9"]["total_score"], 1)
        self.assertEqual(result["depression"]["questionnaire_results"]["GAD-7"]["total_score"], 0)
        self.assertTrue(result["depression"]["safety_flags"]["question_9"])
        self.assertNotIn("anxiety", result)
        self.assertEqual(result["bipolar"]["category"], "No Bipolar Indication")
        self.assertEqual(result["schizophrenia_text"]["category"], "general_community")
        self.assertEqual(set(result["text_analysis"]["scores"]), {"anxiety", "bipolar", "depression", "ordinary", "schizophrenia"})
        self.assertNotIn(text, repr(result))
        self.assertNotIn("context_answers", result)
        self.assertTrue(any("not added together" in item for item in result["combined_overview"]))

    def test_incomplete_or_invalid_component_is_rejected_before_models_run(self):
        self.submission["gad7_responses"][0] = None
        with self.assertRaises(InvalidCombinedAssessmentError):
            self.run_service()
        self.unified.analyze.assert_not_called()
        self.schizophrenia.analyze.assert_not_called()
        self.bipolar.analyze.assert_not_called()

    def test_missing_context_answer_is_rejected(self):
        self.submission["context_answers"].pop("age_group")
        with self.assertRaises(InvalidCombinedAssessmentError):
            self.run_service()


if __name__ == "__main__":
    unittest.main()
