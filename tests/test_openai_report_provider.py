"""OpenAI adapter checks using synthetic data and a mocked HTTP transport."""

import io
import json
import unittest
import urllib.error
from unittest.mock import patch

from modules.reporting import get_llm_configuration
from modules.reporting import build_screening_report, canonical_results_from_assessment, ReportGenerationError
from modules.assessment_result import CONTEXT_OPTIONS, build_unified_assessment_result
from modules.individual_reporting import build_individual_model_report
from mh_report.generation import make_client
from mh_report.generation.llm import LLMError, OPENAI_DEFAULT_MODEL, OpenAIClient


def response_body(payload):
    return io.BytesIO(json.dumps(payload).encode("utf-8"))


class TestOpenAIReportProvider(unittest.TestCase):
    def test_configuration_requires_explicit_provider_and_key(self):
        with patch.dict("os.environ", {"LLM_PROVIDER": "openai"}, clear=True):
            self.assertEqual(get_llm_configuration(), {"provider": "openai", "enabled": False})
            with patch.dict("os.environ", {"OPENAI_API_KEY": "synthetic-key"}):
                self.assertEqual(get_llm_configuration(), {"provider": "openai", "enabled": True})
                self.assertIsInstance(make_client(), OpenAIClient)
        with patch.dict("os.environ", {"OPENAI_API_KEY": "synthetic-key"}, clear=True):
            self.assertFalse(get_llm_configuration()["enabled"])
            self.assertIsNone(make_client())

    def test_request_is_stateless_structured_and_keeps_key_out_of_url(self):
        reply = {"status": "completed", "output": [
            {"type": "reasoning"},
            {"type": "message", "content": [{"type": "output_text", "text": '{"sections": []}'}]},
        ]}
        with patch("urllib.request.urlopen", return_value=response_body(reply)) as send:
            self.assertEqual(OpenAIClient(api_key="synthetic-key").generate_json("system", "synthetic"),
                             '{"sections": []}')
        request = send.call_args.args[0]
        body = json.loads(request.data)
        self.assertEqual(request.full_url, "https://api.openai.com/v1/responses")
        self.assertEqual(request.get_header("Authorization"), "Bearer synthetic-key")
        self.assertIs(body["store"], False)
        self.assertEqual(body["model"], OPENAI_DEFAULT_MODEL)
        self.assertEqual(body["text"]["format"]["type"], "json_schema")
        self.assertTrue(body["text"]["format"]["strict"])
        self.assertFalse(body["text"]["format"]["schema"]["additionalProperties"])
        self.assertNotIn("synthetic-key", request.full_url)
        self.assertNotIn("synthetic-key", request.data.decode())

    def test_failures_do_not_return_provider_content_or_key(self):
        cases = [
            {"status": "incomplete", "output": []},
            {"status": "completed", "output": []},
            {"status": "completed", "output": [{"type": "message", "content": [
                {"type": "refusal", "refusal": "private detail"}]}]},
        ]
        for reply in cases:
            with self.subTest(reply=reply), patch("urllib.request.urlopen", return_value=response_body(reply)):
                with self.assertRaises(LLMError) as error:
                    OpenAIClient(api_key="synthetic-key").generate_json("s", "p")
                self.assertNotIn("private detail", str(error.exception))
        failure = urllib.error.HTTPError("https://example.invalid", 401, "synthetic-key", {}, None)
        with patch("urllib.request.urlopen", side_effect=failure):
            with self.assertRaises(LLMError) as error:
                OpenAIClient(api_key="synthetic-key").generate_json("s", "p")
        self.assertNotIn("synthetic-key", str(error.exception))

    def test_missing_key_never_makes_request(self):
        with patch.dict("os.environ", {}, clear=True), patch("urllib.request.urlopen") as send:
            with self.assertRaises(LLMError):
                OpenAIClient().generate_json("s", "p")
            send.assert_not_called()

    def test_consented_report_identifies_missing_configuration_without_calling_provider(self):
        context = {key: options[0] for key, options in CONTEXT_OPTIONS.items()}
        context["age_group"] = "18–24"
        phq, gad = [0] * 9, [0] * 7
        result = build_unified_assessment_result(phq, gad, context)
        with patch.dict("os.environ", {"LLM_PROVIDER": "openai"}, clear=True), \
                patch("urllib.request.urlopen") as send:
            with self.assertRaises(ReportGenerationError) as caught:
                build_screening_report(
                    report_mode="all_in_one", phq9_responses=phq, gad7_responses=gad,
                    context_answers=context, canonical_results=canonical_results_from_assessment(result),
                    external_llm_consent=True)
        self.assertEqual(caught.exception.reason, "not_configured")
        send.assert_not_called()

    def test_consented_individual_reports_use_adapter_without_transmitting_free_notes(self):
        from mh_report.generation.full_report import SECTION_TITLES

        def fake_response(request, **kwargs):
            body = json.loads(request.data)
            prompt = json.loads(body["input"])
            self.assertNotIn("private synthetic note", body["input"])
            self.assertNotIn("age_group", prompt["self_reported_context"])
            sections = [{"title": title, "claims": [
                {"text": "The experimental category has limitations.", "passages": [],
                 "context_fields": [], "assessment_result": True}
            ] if index == 0 else []} for index, title in enumerate(SECTION_TITLES)]
            return response_body({"status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": json.dumps({"sections": sections})}]}]})

        cases = (("academic_anxiety", "Mild Anxiety"), ("bipolar", "Bipolar Type 1"),
                 ("schizophrenia_text", "general_community"), ("schizophrenia_eeg", "unable"))
        with patch.dict("os.environ", {"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "synthetic-key"}), \
                patch("urllib.request.urlopen", side_effect=fake_response) as send:
            for module, category in cases:
                with self.subTest(module=module):
                    report = build_individual_model_report(
                        module, category, age_group="18–24", external_llm_consent=True,
                        context={"anything_else": "private synthetic note"},
                    )
                    self.assertEqual(report["generation_mode"], "local_with_external_ai_narrative")
                    self.assertTrue(report["external_request_attempted"])
            self.assertEqual(send.call_count, len(cases))

    def test_individual_depression_keeps_safety_and_minimizes_prompt(self):
        from mh_report.generation.full_report import SECTION_TITLES

        prompts = []

        def fake_response(request, **kwargs):
            prompt = json.loads(json.loads(request.data)["input"])
            prompts.append(prompt)
            self.assertTrue(all("assessment_facts" not in section for section in prompt["sections"]))
            sections = [{"title": title, "claims": []} for title in SECTION_TITLES]
            return response_body({"status": "completed", "output": [{"type": "message", "content": [
                {"type": "output_text", "text": json.dumps({"sections": sections})}]}]})

        context = {key: options[0] for key, options in CONTEXT_OPTIONS.items()}
        context["age_group"] = "18–24"
        phq, gad = [0] * 8 + [1], [1] * 7
        result = build_unified_assessment_result(phq, gad, context)
        with patch.dict("os.environ", {"LLM_PROVIDER": "openai", "OPENAI_API_KEY": "synthetic-key"}), \
                patch("urllib.request.urlopen", side_effect=fake_response):
            for mode in ("individual_depression",):
                report = build_screening_report(
                    report_mode=mode, phq9_responses=phq, gad7_responses=gad,
                    context_answers=context, canonical_results=canonical_results_from_assessment(result),
                    external_llm_consent=True,
                )
                self.assertTrue(report["safety"]["urgent"])
                self.assertTrue(report["external_request_attempted"])
                self.assertEqual(report["generation_mode"], "local_only")
        self.assertEqual(len(prompts), 1)
        for prompt in prompts:
            self.assertNotIn("age_group", prompt["self_reported_context"])
            self.assertNotIn("question_9", json.dumps(prompt["fixed_screening_output"]))
            self.assertNotIn("total_score", json.dumps(prompt["fixed_screening_output"]))


if __name__ == "__main__":
    unittest.main()
