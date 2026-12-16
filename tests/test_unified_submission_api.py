"""HTTP-level tests for complete All-in-One assessment submissions."""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api import app
from modules.assessment_result import CONTEXT_OPTIONS
from modules.reporting import ReportGenerationError
from modules.unified.classifier import LABELS, LIMITATIONS


def valid_payload():
    return {
        "text": "Synthetic passage for testing the combined assessment only.",
        "phq9_responses": [0, 0, 0, 0, 0, 0, 0, 0, 1],
        "gad7_responses": [0, 1, 0, 0, 0, 0, 0],
        "context_answers": {key: choices[0] for key, choices in CONTEXT_OPTIONS.items()},
        "external_llm_consent": False,
        "report_context": {},
        "bipolar_answers": {
            "Sadness": "Seldom", "Euphoric": "Sometimes", "Exhausted": "Usually",
            "Sleep dissorder": "Seldom", "Mood Swing": "NO", "Aggressive Response": "NO",
            "Admit Mistakes": "YES", "Overthinking": "NO", "Concentration": 5, "Optimisim": 6,
        },
    }


def valid_report():
    return {
        "assessment_id": "mindful_all_in_one_v1",
        "completion_status": "complete",
        "text_analysis": {
            "model_id": "mh-classifier-final-v1", "label": "ordinary", "title": "Ordinary text",
            "scores": {label: 0.2 for label in LABELS}, "unclear": False,
            "short_text_warning": False, "decided_by": "MentalBERT", "crisis_flag": False,
            "limitations": list(LIMITATIONS),
        },
        "depression": {
            "questionnaire_results": {
                "PHQ-9": {"total_score": 1, "severity": "Minimal", "completion_status": "complete"},
                "GAD-7": {"total_score": 1, "severity": "Minimal", "completion_status": "complete"},
            },
            "safety_flags": {"question_9": True}, "limitations": ["screening only"],
        },
        "bipolar": {"category": "No Bipolar Indication", "limitations": ["experimental"]},
        "schizophrenia_text": {"category": "general_community", "limitations": ["experimental"]},
        "combined_overview": ["Each component was run independently."],
        "limitations": ["Not a diagnosis."],
        "report": {
            "mode": "all_in_one", "status": "complete",
            "safety": {"urgent": True, "message": "Contact support at 112.",
                       "helplines": [{"name": "Emergency services", "number": "112"}]},
            "overview": [{"text": "This screening report summarizes responses.", "sources": []}],
            "results": [], "experimental": [], "narrative": [],
            "layout": [
                {"number": number, "title": title, "status": "supported",
                 "claims": [{"text": "This is a screening report.", "sources": []}]}
                for number, title in enumerate((
                    "Mental Health Assessment Overview",
                    "Emotional and Psychological Well-being",
                    "Areas of Concern",
                    "How These Experiences May Affect Daily Life",
                    "Personalized Recommendations",
                    "When to Seek Professional Support",
                    "Evidence and References",
                ), start=1)
            ],
            "patterns": [], "next_steps": [], "limitations": [], "references": [],
            "disclaimer": "This is a screening tool, not a diagnosis.",
        },
    }


class TestUnifiedSubmissionApi(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def test_complete_payload_is_forwarded_and_separate_report_is_returned(self):
        payload = valid_payload()
        with patch("modules.unified.api.run_combined_assessment", return_value=valid_report()) as runner:
            response = self.client.post("/api/unified/submit", json=payload)
        self.assertEqual(response.status_code, 200)
        runner.assert_called_once_with(**payload)
        result = response.json()
        self.assertEqual(result["depression"]["questionnaire_results"]["PHQ-9"]["severity"], "Minimal")
        self.assertNotIn("total_score", response.text)
        self.assertNotIn("/ 27", response.text)
        self.assertNotIn("/ 21", response.text)
        self.assertTrue(result["depression"]["safety_flags"]["question_9"])
        self.assertTrue(result["report"]["safety"]["urgent"])
        self.assertIn("## Mental Health Assessment Overview", result["report_markdown"])
        self.assertIn("## Evidence and References", result["report_markdown"])
        self.assertIn("## Evidence and References", result["report_markdown"])
        self.assertNotIn("PHQ-9", result["report_markdown"])
        self.assertNotIn("GAD-7", result["report_markdown"])
        self.assertNotIn("anxiety", result)
        self.assertEqual(result["bipolar"]["category"], "No Bipolar Indication")
        self.assertEqual(result["schizophrenia_text"]["category"], "general_community")
        self.assertEqual(set(result["text_analysis"]["scores"]), set(LABELS))
        self.assertNotIn(payload["text"], response.text)
        self.assertNotIn("context_answers", result)

    def test_optional_report_context_is_forwarded_but_not_echoed_as_raw_fields(self):
        payload = valid_payload()
        payload["report_context"] = {
            "assessment_reason": "I am exploring the tool",
            "perceived_daily_impact": "Daily routines",
            "support_preference": "Someone to talk with",
        }
        with patch("modules.unified.api.run_combined_assessment", return_value=valid_report()) as runner:
            response = self.client.post("/api/unified/submit", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(runner.call_args.kwargs["report_context"], payload["report_context"])
        self.assertNotIn("report_context", response.json())

    def test_missing_invalid_and_unexpected_input_is_rejected_without_echoing_values(self):
        payload = valid_payload()
        incomplete = dict(payload, phq9_responses=payload["phq9_responses"][:-1])
        invalid_context = dict(payload, context_answers={**payload["context_answers"], "age_group": "private-sentinel"})
        unexpected = dict(payload, private_field="private-sentinel")
        removed_anxiety_component = dict(payload, anxiety_responses=[0] * 7)
        invalid_bipolar = dict(payload, bipolar_answers={**payload["bipolar_answers"], "Concentration": 99})
        string_consent = dict(payload, external_llm_consent="true")
        invalid_report_context = dict(payload, report_context={"assessment_reason": "not an option"})
        for body in (incomplete, invalid_context, invalid_report_context, unexpected, removed_anxiety_component, invalid_bipolar, string_consent):
            with self.subTest(case="invalid combined answers"):
                response = self.client.post("/api/unified/submit", json=body)
                self.assertEqual(response.status_code, 422)
                self.assertNotIn("private-sentinel", response.text)

    def test_missing_top_level_section_returns_sanitized_validation_error(self):
        payload = valid_payload()
        del payload["bipolar_answers"]
        response = self.client.post("/api/unified/submit", json=payload)
        self.assertEqual(response.status_code, 422)
        self.assertNotIn(payload["text"], response.text)

    def test_model_service_failure_returns_generic_message(self):
        with self.assertLogs("modules.unified.api", level="ERROR") as logs:
            with patch("modules.unified.api.run_combined_assessment", side_effect=RuntimeError("private answer or local path")):
                response = self.client.post("/api/unified/submit", json=valid_payload())
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private answer", response.text)
        self.assertNotIn("local path", response.text)
        self.assertIn("error_type=RuntimeError", "\n".join(logs.output))
        self.assertNotIn("private answer", "\n".join(logs.output))
        self.assertNotIn("local path", "\n".join(logs.output))

    def test_adult_missing_consent_gets_a_safe_forbidden_response(self):
        payload = valid_payload()
        payload["context_answers"]["age_group"] = "18–24"
        with self.assertLogs("modules.unified.api", level="WARNING") as logs:
            with patch("modules.unified.api.run_combined_assessment", side_effect=ReportGenerationError("consent_required")):
                response = self.client.post("/api/unified/submit", json=payload)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["detail"], "Explicit consent is required to generate the All-in-One AI report for an eligible adult.")
        self.assertIn("reason=consent_required", "\n".join(logs.output))
        self.assertNotIn(payload["text"], response.text)

    def test_gemini_quota_failure_is_explicit_and_does_not_return_local_report(self):
        payload = valid_payload()
        payload["context_answers"]["age_group"] = "18–24"
        payload["external_llm_consent"] = True
        with patch("modules.unified.api.run_combined_assessment", side_effect=ReportGenerationError("provider_quota_error")):
            response = self.client.post("/api/unified/submit", json=payload)
        self.assertEqual(response.status_code, 503)
        self.assertIn("quota is currently unavailable", response.json()["detail"])
        self.assertIn("No All-in-One report was generated", response.json()["detail"])
        self.assertNotIn("report", response.json())

    def test_invalid_request_logs_safe_field_names_only(self):
        payload = valid_payload()
        payload["context_answers"] = "private-sentinel"
        with self.assertLogs("api", level="WARNING") as logs:
            response = self.client.post("/api/unified/submit", json=payload)
        self.assertEqual(response.status_code, 422)
        self.assertIn("context_answers", "\n".join(logs.output))
        self.assertNotIn("private-sentinel", "\n".join(logs.output))


if __name__ == "__main__":
    unittest.main()
