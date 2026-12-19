"""End-to-end checks for the Stage 4 adapter using synthetic submissions."""

import json
import re
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from api import app
from modules.assessment_result import CONTEXT_OPTIONS
from modules.reporting import _generate_public_report, _get_retriever
from mh_report.generation.llm import LLMError
from mh_report.knowledge.register import load_register
from modules.unified.classifier import LABELS, LIMITATIONS
from mh_report.public import find_numbers


def completed_payload(age_group="18–24"):
    context = {key: choices[0] for key, choices in CONTEXT_OPTIONS.items()}
    context["age_group"] = age_group
    return {
        "text": "This synthetic text contains enough neutral words to run the combined assessment report integration test.",
        "phq9_responses": [0, 0, 0, 0, 0, 0, 0, 0, 1],
        "gad7_responses": [0, 1, 0, 0, 0, 0, 0],
        "context_answers": context,
        "bipolar_answers": {
            "Sadness": "Seldom", "Euphoric": "Sometimes", "Exhausted": "Usually",
            "Sleep dissorder": "Seldom", "Mood Swing": "NO", "Aggressive Response": "NO",
            "Admit Mistakes": "YES", "Overthinking": "NO", "Concentration": 5, "Optimisim": 6,
        },
    }


def fake_unified():
    classifier = Mock()
    classifier.analyze.return_value = {
        "model_id": "mh-classifier-final-v1", "label": "ordinary", "title": "Ordinary text",
        "scores": {label: 0.2 for label in LABELS}, "unclear": False,
        "short_text_warning": False, "decided_by": "MentalBERT", "crisis_flag": False,
        "limitations": list(LIMITATIONS),
    }
    return classifier


def fake_schizophrenia():
    classifier = Mock()
    classifier.analyze.return_value = {
        "category": "general_community", "model_id": "mentalbert-v6", "limitations": ["experimental"],
    }
    return classifier


def fake_bipolar():
    classifier = Mock()
    classifier.analyze.return_value = {
        "category": "No Bipolar Indication", "limitations": ["experimental"],
    }
    return classifier


def _prompt_passages(prompt):
    slots = {}
    for block in prompt.split("### SLOT ")[1:]:
        slot = block.split("\n", 1)[0].strip()
        slots[slot] = dict(re.findall(r"\[(P\d+)\] source:.*\ntext: (.*)", block))
    return slots


class FakeExternalLLM:
    name, external = "local-test-double", True
    narrative_provider = "GeminiClient"

    def __init__(self, fail=False):
        self.prompts = []
        self.system_prompts = []
        self.fail = fail

    def generate_json(self, system, prompt):
        self.prompts.append(prompt)
        self.system_prompts.append(system)
        if self.fail:
            raise LLMError("synthetic provider failure")
        request = json.loads(prompt)
        context = request.get("self_reported_context", {})
        if request.get("module_scope", "").startswith("combined"):
            passages = request["sections"][4]["evidence"]
            sections = [{"title": section["title"], "claims": []} for section in request["sections"]]
            if context and passages:
                key = "stress_level" if "stress_level" in context else next(iter(context))
                sections[0]["claims"] = [{"text": f"You described your current stress as {context[key]}.",
                                           "context_fields": [key]}]
                sections[1]["claims"] = [{"text": f"You described {context[key]} stress alongside reported worry in the anxiety-related responses.",
                                         "context_fields": [key], "assessment_result": True}]
                sections[2]["claims"] = [{"text": f"Your stress level was {context[key]}.",
                                         "context_fields": [key]}]
                sections[3]["claims"] = [{"text": f"You reported {context[key]} stress. Its impact is unclear.",
                                         "context_fields": [key], "assessment_result": True}]
                sections[4]["claims"] = [{"text": "Consider a consistent sleep schedule and reduced screen light before bed.",
                                         "context_fields": ["sleep_quality"], "passages": [passages[0]["label"]]},
                                        {"text": "For worry, try a relaxing breathing exercise.",
                                         "context_fields": [key], "passages": [passages[0]["label"]]}]
                sections[5]["claims"] = [{"text": "Seek support for worry.",
                                           "assessment_result": True}]
                refs = request["sections"][6]["evidence"]
                if refs:
                    sections[6]["claims"] = [{"text": "The evidence notes " + refs[0]["text"][:180],
                                               "passages": [refs[0]["label"]]}]
            return json.dumps({"sections": sections})
        if context:
            key, value = next(iter(context.items()))
            claims = [{"text": f"You selected {value}.", "passages": [],
                       "context_fields": [key], "assessment_result": False}]
        else:
            claims = []
        sections = [{"title": section["title"], "claims": claims}
                    for section in request["sections"]]
        return json.dumps({"sections": sections})


class ContradictoryExternalLLM:
    name, external = "local-test-double", True

    def __init__(self):
        self.prompts = []

    def generate_json(self, system, prompt):
        self.prompts.append(prompt)
        request = json.loads(prompt)
        return json.dumps({"sections": [
            {"title": item["title"], "claims": [
                {"text": "Your depression screening is severe.",
                 "passages": [], "context_fields": [], "assessment_result": True}
            ] if index == 0 else []}
            for index, item in enumerate(request["sections"])
        ]})


class EmptyStageRetriever:
    records = load_register()

    def search(self, query, **kwargs):
        return SimpleNamespace(passages=[])


def assert_markdown_has_no_unapproved_digits(markdown):
    headings = ("## Mental Health Assessment Overview",)
    starts = [markdown.find(heading) for heading in headings if markdown.find(heading) >= 0]
    body = markdown[min(starts):] if starts else markdown
    # Bibliography titles and URLs are citation metadata, not report claims.
    body = re.sub(r"^Sources: .*\n|^- \[.+\]\(https?://[^)]+\)\n", "", body, flags=re.M)
    assert not re.search(r"\d", body), body


class TestStage4Integration(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        environment = patch.dict("os.environ", {"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": "test-only-key"})
        environment.start()
        self.addCleanup(environment.stop)
        provider_patch = patch("modules.reporting.make_client", return_value=None)
        provider_patch.start()
        self.addCleanup(provider_patch.stop)

    def test_individual_depression_returns_phq_only_score_free_report_and_safety(self):
        payload = completed_payload()
        response = self.client.post("/api/depression/submit", json={
            key: payload[key] for key in ("phq9_responses", "gad7_responses", "context_answers")
        })
        self.assertEqual(response.status_code, 200)
        body = response.json()
        result = body["report"]
        self.assertEqual(result["mode"], "individual_depression")
        self.assertEqual([item["instrument"] for item in result["results"]], ["depression_related"])
        self.assertTrue(result["safety"]["urgent"])
        self.assertEqual(len(result["layout"]), 7)
        self.assertEqual(find_numbers(result), [])
        self.assertNotIn("GAD-7", str(result))
        self.assertTrue(result["references"])
        self.assertNotIn("total_score", response.text)
        self.assertTrue(body["report_markdown"].index("## Support") < body["report_markdown"].index("## Mental Health Assessment Overview"))
        assert_markdown_has_no_unapproved_digits(body["report_markdown"])
        self.assertTrue(body["report_markdown"].startswith("# Mindful screening report"))
        self.assertIn("## Support", body["report_markdown"])
        self.assertIn("## Evidence and References", body["report_markdown"])
        self.assertEqual(find_numbers(result), [])

    def test_all_in_one_returns_seven_sections_and_keeps_models_separate(self):
        payload = completed_payload()
        payload["external_llm_consent"] = True

        class ExtraCitationLLM(FakeExternalLLM):
            def generate_json(self, system, prompt):
                draft = json.loads(super().generate_json(system, prompt))
                draft["sections"][4]["claims"][0]["passages"].append("P5_2")
                return json.dumps(draft)

        llm = ExtraCitationLLM()
        unified, schizophrenia, bipolar = fake_unified(), fake_schizophrenia(), fake_bipolar()
        retriever = _get_retriever()
        retrieve = retriever.search

        def search_with_unrelated_passage(query, **options):
            found = retrieve(query, **options)
            if query.startswith("mental health self care") and found.passages:
                unrelated = found.passages[0].model_copy(update={
                    "source_id": "nimh_depression",
                    "text": "Walking and exercise are forms of physical activity.",
                })
                return found.model_copy(update={"passages": [found.passages[0], unrelated, *found.passages[1:]]})
            return found

        with patch("modules.unified.assessment.get_unified_classifier", return_value=unified), \
                patch("modules.unified.assessment.get_schizophrenia_classifier", return_value=schizophrenia), \
                patch("modules.unified.assessment.get_bipolar_classifier", return_value=bipolar), \
                patch("modules.reporting.make_client", return_value=llm), \
                patch.object(retriever, "search", side_effect=search_with_unrelated_passage) as search, \
                patch("modules.reporting._generate_public_report", wraps=_generate_public_report) as generator:
            response = self.client.post("/api/unified/submit", json=payload)

        self.assertEqual(response.status_code, 200)
        result = response.json()
        report = result["report"]
        self.assertEqual(report["mode"], "all_in_one")
        self.assertEqual([section["number"] for section in report["layout"]], list(range(1, 8)))
        self.assertEqual(set(result["text_analysis"]["scores"]), set(LABELS))
        self.assertEqual(result["bipolar"]["category"], "No Bipolar Indication")
        self.assertEqual(result["schizophrenia_text"]["category"], "general_community")
        self.assertTrue(result["depression"]["safety_flags"]["question_9"])
        self.assertTrue(report["safety"]["urgent"])
        self.assertEqual(find_numbers(report), [])
        self.assertFalse(any(re.search(r"\b(?:PHQ-9|GAD-7)\b", claim["text"])
                             for section in report["layout"] for claim in section["claims"]))
        self.assertTrue(report["references"])
        self.assertTrue(result["report_markdown"].startswith("# Mindful screening report"))
        self.assertIn("## Emotional and Psychological Well-being", result["report_markdown"])
        self.assertIn("## Evidence and References", result["report_markdown"])
        assert_markdown_has_no_unapproved_digits(result["report_markdown"])
        self.assertTrue(any("uncontrollable worry" in call.args[0] for call in search.call_args_list))
        self.assertIn("text classification limitations", search.call_args_list[-1].args[0])
        self.assertNotIn("total_score", response.text)
        self.assertNotIn("/ 27", response.text)
        self.assertNotIn("/ 21", response.text)
        self.assertNotIn(payload["text"], response.text)
        self.assertEqual(generator.call_args.args[0]["data_origin"], "real")
        self.assertIsNone(generator.call_args.kwargs["llm"])
        self.assertEqual(report["ai_section_numbers"], list(range(1, 8)))
        expected_titles = (
            "Mental Health Assessment Overview",
            "Emotional and Psychological Well-being",
            "Areas of Concern",
            "How These Experiences May Affect Daily Life",
            "Personalized Recommendations",
            "When to Seek Professional Support",
            "Evidence and References",
        )
        for title in expected_titles:
            self.assertIn(f"## {title}", result["report_markdown"])
        records = {record.url: record.title for record in load_register().values()}
        self.assertEqual(len(report["references"]), len({ref["url"] for ref in report["references"]}))
        for reference in report["references"]:
            self.assertEqual(reference["title"], records[reference["url"]])
            self.assertEqual(result["report_markdown"].count(f"[{reference['title']}]({reference['url']})"), 1)
            self.assertNotIn("id", reference)
        self.assertNotIn(load_register()["nimh_depression"].title,
                         [ref["title"] for entry in report["section_evidence"]
                          if entry["section"] == 5 for ref in entry["references"]])
        self.assertNotRegex(str(report), r"\bP[1-7]_[1-3]\b")

    def test_contradictory_generated_severity_returns_local_results_and_safety(self):
        payload = completed_payload()
        payload["external_llm_consent"] = True
        llm = ContradictoryExternalLLM()
        with patch("modules.unified.assessment.get_unified_classifier", return_value=fake_unified()), \
                patch("modules.unified.assessment.get_schizophrenia_classifier", return_value=fake_schizophrenia()), \
                patch("modules.unified.assessment.get_bipolar_classifier", return_value=fake_bipolar()), \
                patch("modules.reporting._get_retriever", return_value=EmptyStageRetriever()), \
                patch("modules.reporting.make_client", return_value=llm):
            response = self.client.post("/api/unified/submit", json=payload)
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["report"]["generation_mode"], "local_only")
        self.assertTrue(result["report"]["safety"]["urgent"])
        self.assertEqual(result["text_analysis"]["label"], "ordinary")
        self.assertEqual(len(llm.prompts), 1)
        self.assertNotIn("Your depression screening is severe.", response.text)
        self.assertIn("AI report unavailable", result["report_markdown"])

    def test_partial_gemini_report_uses_local_guidance_for_rejected_claim(self):
        class PartialDraft(FakeExternalLLM):
            discard_invalid_claims = True

            def generate_json(self, system, prompt):
                draft = json.loads(super().generate_json(system, prompt))
                draft["sections"][3]["claims"] = [{
                    "text": "Your depression screening is severe.",
                    "assessment_result": True,
                }]
                return json.dumps(draft)

        payload = completed_payload()
        payload["external_llm_consent"] = True
        llm = PartialDraft()
        with patch("modules.unified.assessment.get_unified_classifier", return_value=fake_unified()), \
                patch("modules.unified.assessment.get_schizophrenia_classifier", return_value=fake_schizophrenia()), \
                patch("modules.unified.assessment.get_bipolar_classifier", return_value=fake_bipolar()), \
                patch("modules.reporting.make_client", return_value=llm):
            response = self.client.post("/api/unified/submit", json=payload)
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(len(llm.prompts), 1)
        self.assertEqual(result["report"]["generation_mode"], "local_with_external_ai_narrative")
        self.assertEqual(result["report"]["ai_section_numbers"], [1, 2, 3, 5, 6, 7])
        self.assertTrue(result["report"]["safety"]["urgent"])
        self.assertNotIn("Your depression screening is severe.", response.text)
        self.assertIn("Local guidance", result["report_markdown"])

    def test_gemini_quota_returns_local_results_and_explicit_notice(self):
        payload = completed_payload()
        payload["external_llm_consent"] = True
        llm = FakeExternalLLM()
        with patch("modules.unified.assessment.get_unified_classifier", return_value=fake_unified()), \
                patch("modules.unified.assessment.get_schizophrenia_classifier", return_value=fake_schizophrenia()), \
                patch("modules.unified.assessment.get_bipolar_classifier", return_value=fake_bipolar()), \
                patch("modules.reporting.make_client", return_value=llm), \
                patch.object(llm, "generate_json", side_effect=LLMError("quota", reason="provider_quota_error")) as generate:
            response = self.client.post("/api/unified/submit", json=payload)
        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["report"]["generation_mode"], "local_only")
        self.assertTrue(result["report"]["safety"]["urgent"])
        self.assertIn("AI report unavailable. Gemini reported a quota or rate limit.", result["report_markdown"])
        generate.assert_called_once()

    def test_all_in_one_report_uses_questionnaire_context_only(self):
        payload = completed_payload()
        payload["phq9_responses"] = [0] * 9
        payload["external_llm_consent"] = True
        llm = FakeExternalLLM()
        with patch("modules.unified.assessment.get_unified_classifier", return_value=fake_unified()), \
                patch("modules.unified.assessment.get_schizophrenia_classifier", return_value=fake_schizophrenia()), \
                patch("modules.unified.assessment.get_bipolar_classifier", return_value=fake_bipolar()), \
                patch("modules.reporting.make_client", return_value=llm):
            response = self.client.post("/api/unified/submit", json=payload)
        self.assertEqual(response.status_code, 200)
        result = response.json()
        layout = {section["number"]: section for section in result["report"]["layout"]}
        self.assertTrue(result["report"]["external_request_attempted"])
        self.assertEqual(result["report"]["generation_mode"], "external_gemini_only")
        self.assertIn("impact is unclear", str(layout[4]))
        sent_context = json.loads(llm.prompts[0])["self_reported_context"]
        self.assertEqual(sent_context["stress_level"], payload["context_answers"]["stress_level"])
        for field in ("assessment_reason", "perceived_daily_impact", "support_preference"):
            self.assertNotIn(field, sent_context)

    def test_all_in_one_adult_opt_in_uses_one_fake_provider_call_and_keeps_scores_private(self):
        payload = completed_payload()
        payload["external_llm_consent"] = True
        llm = FakeExternalLLM()
        with patch("modules.unified.assessment.get_unified_classifier", return_value=fake_unified()), \
                patch("modules.unified.assessment.get_schizophrenia_classifier", return_value=fake_schizophrenia()), \
                patch("modules.unified.assessment.get_bipolar_classifier", return_value=fake_bipolar()), \
                patch("modules.reporting.make_client", return_value=llm):
            response = self.client.post("/api/unified/submit", json=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(llm.prompts), 1)
        self.assertNotIn(payload["text"], llm.prompts[0])
        facts = json.loads(llm.prompts[0])["fixed_screening_output"]
        self.assertEqual(facts["experimental_categories"], {
            "multi_category_text": "ordinary", "schizophrenia_text": "general_community",
        })
        self.assertEqual([result["area"] for result in facts["questionnaire_results"]],
                         ["depression-related", "anxiety-related"])
        self.assertIn("Leave Academic Anxiety and EEG out of the narrative", llm.system_prompts[0])
        result = response.json()
        self.assertTrue(result["report"]["external_request_attempted"])
        self.assertEqual(result["report"]["generation_mode"], "external_gemini_only")
        self.assertEqual(result["report"]["ai_section_numbers"], list(range(1, 8)))
        self.assertEqual(find_numbers(result["report"]), [])
        self.assertNotIn("total_score", response.text)
        self.assertNotIn("follow_up_suggested", llm.prompts[0])

    def test_under_eighteen_gets_support_only_report(self):
        payload = completed_payload("Under 18")
        payload["external_llm_consent"] = True
        llm = FakeExternalLLM()
        with patch("modules.unified.assessment.get_unified_classifier", return_value=fake_unified()), \
                patch("modules.unified.assessment.get_schizophrenia_classifier", return_value=fake_schizophrenia()), \
                patch("modules.unified.assessment.get_bipolar_classifier", return_value=fake_bipolar()), \
                patch("modules.reporting.make_client", return_value=llm):
            response = self.client.post("/api/unified/submit", json=payload)

        self.assertEqual(response.status_code, 200)
        report = response.json()["report"]
        self.assertEqual(report["status"], "not_available")
        self.assertFalse(report["external_request_attempted"])
        self.assertEqual(report["generation_mode"], "local_only")
        self.assertEqual(report["layout"], [])
        self.assertEqual(report["results"], [])
        self.assertTrue(report["safety"]["urgent"])
        self.assertEqual(report.get("supplemental_summary", []), [])
        self.assertTrue(report["overview"])
        self.assertEqual(llm.prompts, [])
        self.assertNotIn("## 1.", response.json()["report_markdown"])
        self.assertIn(report["overview"][0]["text"], response.json()["report_markdown"])

    def test_adult_consent_calls_the_fake_provider_once_and_returns_notes(self):
        payload = completed_payload()
        llm = FakeExternalLLM()
        request = {key: payload[key] for key in ("phq9_responses", "gad7_responses", "context_answers")}
        request["external_llm_consent"] = True
        with patch("modules.reporting.make_client", return_value=llm):
            response = self.client.post("/api/depression/submit", json=request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(llm.prompts), 1)
        report = response.json()["report"]
        self.assertTrue(report["external_request_attempted"])
        self.assertEqual(report["generation_mode"], "local_with_external_ai_narrative")
        self.assertTrue(any(section["status"] == "supported" for section in report["layout"]))
        self.assertEqual(find_numbers(report), [])

    def test_no_consent_minor_and_unknown_age_never_call_external_provider(self):
        base = completed_payload()
        for age_group, consent in (("18–24", False), ("Under 18", True), ("Prefer not to say", True)):
            llm = FakeExternalLLM()
            request = {key: base[key] for key in ("phq9_responses", "gad7_responses", "context_answers")}
            request["context_answers"] = {**request["context_answers"], "age_group": age_group}
            request["external_llm_consent"] = consent
            with self.subTest(age_group=age_group, consent=consent), patch("modules.reporting.make_client", return_value=llm):
                response = self.client.post("/api/depression/submit", json=request)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(llm.prompts, [])
                self.assertFalse(response.json()["report"]["external_request_attempted"])
                self.assertEqual(response.json()["report"]["generation_mode"], "local_only")
                self.assertEqual(find_numbers(response.json()["report"]), [])

    def test_external_llm_failure_returns_full_deterministic_report(self):
        payload = completed_payload()
        request = {key: payload[key] for key in ("phq9_responses", "gad7_responses", "context_answers")}
        request["external_llm_consent"] = True
        with patch("modules.reporting.make_client", return_value=FakeExternalLLM(fail=True)):
            response = self.client.post("/api/depression/submit", json=request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()["report"]["layout"]), 7)
        self.assertTrue(response.json()["report"]["external_request_attempted"])
        self.assertEqual(response.json()["report"]["generation_mode"], "local_only")

    def test_consent_is_strict_and_provider_config_never_returns_a_key(self):
        payload = completed_payload()
        invalid = {key: payload[key] for key in ("phq9_responses", "gad7_responses", "context_answers")}
        invalid["external_llm_consent"] = "true"
        self.assertEqual(self.client.post("/api/depression/submit", json=invalid).status_code, 422)
        with patch.dict("os.environ", {"LLM_PROVIDER": "groq", "GROQ_API_KEY": "do-not-return"}):
            response = self.client.get("/api/report/config")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"provider": "groq", "enabled": True})
        self.assertNotIn("do-not-return", response.text)


if __name__ == "__main__":
    unittest.main()
