import unittest

from modules.assessment_context import validate_all_in_one_context, validate_individual_context


class TestAssessmentContext(unittest.TestCase):
    def test_all_individual_module_context_is_optional_and_whitelisted(self):
        for module in ("academic_anxiety", "bipolar", "schizophrenia_text", "schizophrenia_eeg"):
            with self.subTest(module=module):
                self.assertEqual(validate_individual_context(module), {})
                self.assertEqual(validate_individual_context(module, {"anything_else": ""}), {})
                with self.assertRaises(ValueError):
                    validate_individual_context(module, {"unexpected": "value"})

    def test_individual_answers_are_validated_as_context_not_scored_features(self):
        context = {"reason": "A recent academic situation prompted me", "impact": "Studies or work"}
        self.assertEqual(validate_individual_context("academic_anxiety", context), context)
        with self.assertRaises(ValueError):
            validate_individual_context("academic_anxiety", {"impact": "a diagnosis"})
        with self.assertRaises(ValueError):
            validate_individual_context("bipolar", {"anything_else": "x" * 1001})

    def test_unified_optional_context_is_independently_validated(self):
        valid = {"assessment_reason": "I am exploring the tool", "perceived_daily_impact": "Daily routines"}
        self.assertEqual(validate_all_in_one_context(valid), valid)
        self.assertEqual(validate_all_in_one_context({}), {})
        with self.assertRaises(ValueError):
            validate_all_in_one_context({"support_preference": "unlisted"})
        with self.assertRaises(ValueError):
            validate_all_in_one_context({"private_field": "value"})


if __name__ == "__main__":
    unittest.main()
