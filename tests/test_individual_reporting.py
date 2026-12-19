import re
import unittest
from unittest.mock import Mock, patch

from modules.individual_reporting import (
    build_individual_model_report,
    render_individual_model_report,
)
from modules.assessment_context import INDIVIDUAL_CONTEXT_OPTIONS
from modules.schizophrenia.report_themes import reported_text_themes


class TestIndividualModelReports(unittest.TestCase):
    def test_schizophrenia_report_uses_submitted_text_not_unrelated_context(self):
        text = ("I feel suspicious and I hear voices. I have difficulty trusting others. "
                "I have confusing thoughts and social withdrawal. My sleep is poor. "
                "It affects my studies.")
        report = build_individual_model_report(
            "schizophrenia_text", "general_community", submitted_text=text,
            context={"reason": "I was curious about how the text or EEG tool works",
                     "challenge": "What I am unsure about", "impact": "Studies or work"},
        )
        patterns, daily, advice = (report["sections"][i]["text"] for i in (2, 3, 4))
        for phrase in ("feeling suspicious", "hearing voices", "difficulty trusting others",
                       "confusing thoughts", "pulling away from others"):
            self.assertIn(phrase, patterns)
        self.assertIn("studies and sleep", daily)
        self.assertIn("health professional", advice)
        self.assertIn("tutor", advice)
        self.assertNotIn("curiosity about how", patterns)
        self.assertNotIn("working out what remains unclear", patterns)
        self.assertEqual(report["generation_mode"], "local_only")
        self.assertNotIn(text, str(report))

    def test_text_themes_do_not_treat_negated_or_quoted_text_as_self_reports(self):
        for text in ("I do not hear voices.", 'My friend said "I hear voices".',
                     "If I hear voices, I will call someone.", "The character hears voices."):
            self.assertEqual(reported_text_themes(text), [])

    def test_consented_text_report_keeps_the_classification_and_cites_accepted_guidance(self):
        generated = {
            "references": [
                {"id": "care", "title": "Caring for Your Mental Health", "url": "https://www.nimh.nih.gov/health/topics/caring-for-your-mental-health"},
                {"id": "unused", "title": "Unused source", "url": "https://example.com"},
            ],
            "sections": [{"status": "not_enough_information", "claims": []} for _ in range(7)],
        }
        generated["sections"][0] = {
            "status": "supported", "claims": [{"text": "A generated explanation.", "sources": ["unused"]}],
        }
        generated["sections"][4] = {
            "status": "supported", "claims": [{
                "text": "For the sleep difficulties you describe, consider keeping a consistent sleep schedule.",
                "sources": ["care"],
            }],
        }
        with patch("modules.reporting.get_llm_configuration", return_value={"enabled": True}), \
                patch("modules.reporting._get_retriever", return_value=object()), \
                patch("mh_report.generation.make_client", return_value=Mock(external=True)), \
                patch("mh_report.generation.full_report.generate_full_report", return_value=generated) as generate:
            report = build_individual_model_report(
                "schizophrenia_text", "general_community", submitted_text="I hear voices and cannot sleep.",
                age_group="18–24", external_llm_consent=True)
        facts = generate.call_args.kwargs["assessment_facts"]
        self.assertEqual(facts["self_reported_text_themes"], ["hearing voices", "sleep difficulties"])
        self.assertNotIn("I hear voices and cannot sleep.", str(generate.call_args))
        self.assertEqual(report["result_label"], "General-community research text")
        self.assertIn("MentalBERT V6", report["sections"][0]["text"])
        self.assertIn("hearing voices", report["sections"][2]["text"])
        self.assertIn("consistent sleep schedule", report["sections"][4]["text"])
        self.assertEqual([source["title"] for source in report["references"]], ["Caring for Your Mental Health"])
        self.assertNotIn("optional answers", str(report))
        self.assertEqual(report["generation_mode"], "local_with_external_ai_narrative")

    def test_consented_text_without_a_recognized_theme_can_receive_research_explanation(self):
        generated = {
            "references": [{"id": "research", "title": "Research methods", "url": "https://example.com"}],
            "sections": [{"status": "not_enough_information", "claims": []} for _ in range(7)],
        }
        generated["sections"][2] = {
            "status": "supported",
            "claims": [{"text": "Research-text classification has limitations.", "sources": ["research"]}],
        }
        paragraph = "I visited the library and organized my notes for a project before walking home in the afternoon."
        with patch("modules.reporting.get_llm_configuration", return_value={"enabled": True}), \
                patch("modules.reporting._get_retriever", return_value=object()), \
                patch("mh_report.generation.make_client", return_value=Mock(external=True)), \
                patch("mh_report.generation.full_report.generate_full_report", return_value=generated) as generate:
            report = build_individual_model_report(
                "schizophrenia_text", "general_community", submitted_text=paragraph,
                age_group="18–24", external_llm_consent=True,
            )
        self.assertEqual(generate.call_args.kwargs["assessment_facts"]["self_reported_text_themes"], [])
        self.assertNotIn(paragraph, str(generate.call_args))
        self.assertEqual(report["generation_mode"], "local_with_external_ai_narrative")
        self.assertEqual(report["category"], "general_community")
        self.assertEqual(report["sections"][2]["text"], "Research-text classification has limitations.")

    def test_each_supported_model_result_gets_seven_score_free_sections(self):
        cases = (
            ("academic_anxiety", "Mild Anxiety"),
            ("bipolar", "Bipolar Type 1"),
            ("schizophrenia_text", "schizophrenia_community"),
            ("schizophrenia_eeg", "unable"),
        )
        for module, category in cases:
            with self.subTest(module=module):
                context = {"reason": INDIVIDUAL_CONTEXT_OPTIONS[module]["reason"][0],
                           "impact": INDIVIDUAL_CONTEXT_OPTIONS[module]["impact"][0]}
                report = build_individual_model_report(module, category, context=context)
                self.assertEqual(report["category"], category)
                self.assertEqual(len(report["sections"]), 7)
                self.assertTrue(all(section["text"] for section in report["sections"]))
                self.assertTrue(all(not re.search(r"\d", section["text"])
                                    for section in report["sections"]))
                self.assertNotIn(context["reason"], report["sections"][2]["text"])
                self.assertIn("context you shared centers on", report["sections"][2]["text"])
                self.assertIn("area that may feel affected", report["sections"][3]["text"])
                markdown = render_individual_model_report(report)
                self.assertIn("Screening Summary", markdown)
                self.assertNotIn("score:", markdown.lower())

    def test_academic_anxiety_report_does_not_reuse_gad7_or_generalize_scope(self):
        report = build_individual_model_report("academic_anxiety", "Severe Anxiety")
        text = " ".join(section["text"] for section in report["sections"])
        self.assertIn("academic pressure", text)
        self.assertIn("not be treated as a general anxiety assessment", text)
        self.assertNotIn("GAD-7", text)

    def test_context_is_restated_without_confirming_model_output(self):
        context = {
            "reason": "A recent academic situation prompted me", "duration": "1–6 months",
            "impact": "Studies or work", "challenge": "Deadlines or exam preparation",
            "support_preference": "Help planning workload or deadlines",
            "anything_else": "Please consider how this affects my schedule.",
        }
        report = build_individual_model_report("academic_anxiety", "Mild Anxiety", context=context)
        sections = {section["title"]: section["text"] for section in report["sections"]}
        self.assertIn("recent academic situation", sections["Patterns Worth Noticing"])
        self.assertIn("a few months", sections["Patterns Worth Noticing"])
        self.assertIn("managing deadlines", sections["Patterns Worth Noticing"])
        self.assertIn("study or work responsibilities", sections["Everyday Well-being"])
        self.assertIn("break upcoming tasks into manageable steps", sections["Personalized Recommendations"])
        self.assertNotIn(context["anything_else"], sections["Patterns Worth Noticing"])
        self.assertIn("does not confirm, change or explain", sections["Screening Summary"])
        self.assertEqual(report["category"], "Mild Anxiety")

    def test_missing_context_does_not_invent_personal_details_and_invalid_context_is_rejected(self):
        report = build_individual_model_report("bipolar", "Bipolar Type 2")
        self.assertIn("did not establish how your experiences affect daily life", report["sections"][3]["text"])
        self.assertNotIn("you said you came", " ".join(section["text"] for section in report["sections"]).lower())
        with self.assertRaises(ValueError):
            build_individual_model_report("bipolar", "Bipolar Type 2", context={"duration": "one year"})

    def test_prefer_not_to_say_is_not_rewritten_as_no_or_repeated_as_a_personal_fact(self):
        report = build_individual_model_report(
            "bipolar", "Bipolar Type 2",
            context={"impact": "Prefer not to say", "support_preference": "Prefer not to say"},
        )
        body = " ".join(section["text"] for section in report["sections"])
        self.assertNotIn("Prefer not to say", body)
        self.assertNotIn("None that I want to report", body)

    def test_unsupported_model_labels_fail_closed(self):
        with self.assertRaises(ValueError):
            build_individual_model_report("bipolar", "clinical diagnosis")
        with self.assertRaises(ValueError):
            build_individual_model_report("unknown", "category")

    def test_consented_adult_individual_reports_use_only_permitted_facts_and_context(self):
        cases = (
            ("academic_anxiety", "Mild Anxiety"),
            ("bipolar", "Bipolar Type 1"),
            ("schizophrenia_text", "schizophrenia_community"),
            ("schizophrenia_eeg", "unable"),
        )
        generated_sections = [
            {"status": "supported", "claims": [{"text": f"Generated section {word}.", "sources": []}]}
            for word in ("one", "two", "three", "four", "five", "six", "seven")
        ]
        fake_client = Mock(external=True)

        for module, category in cases:
            with self.subTest(module=module), \
                    patch("modules.reporting.get_llm_configuration", return_value={"enabled": True}), \
                    patch("modules.reporting._get_retriever", return_value=object()), \
                    patch("mh_report.generation.make_client", return_value=fake_client), \
                    patch("mh_report.generation.full_report.generate_full_report",
                          return_value={"sections": generated_sections, "references": []}) as generate:
                context = {
                    "reason": INDIVIDUAL_CONTEXT_OPTIONS[module]["reason"][0],
                    "challenge": INDIVIDUAL_CONTEXT_OPTIONS[module]["challenge"][0],
                    "impact": INDIVIDUAL_CONTEXT_OPTIONS[module]["impact"][0],
                    "anything_else": "synthetic private note that must stay local",
                }
                report = build_individual_model_report(
                    module, category, context=context, age_group="18–24",
                    external_llm_consent=True,
                )

                self.assertEqual(report["generation_mode"], "local_with_external_ai_narrative")
                self.assertTrue(report["external_request_attempted"])
                self.assertEqual(generate.call_count, 1)
                facts = generate.call_args.kwargs["assessment_facts"]
                sent_context = generate.call_args.kwargs["context_answers"]
                self.assertEqual(facts["fixed_model_category"], category)
                self.assertNotIn("anything_else", sent_context)
                self.assertNotIn("synthetic private note", str(generate.call_args))
                self.assertEqual(sent_context["challenge"], context["challenge"])
                self.assertNotIn("age_group", sent_context)
                markdown = render_individual_model_report(report)
                mode_note = "This report’s narrative was drafted by an external AI service"
                self.assertIn(mode_note, markdown)

    def test_all_abstentions_keep_local_report_and_disclose_attempt(self):
        abstaining_sections = [
            {"status": "not_enough_information", "claims": [
                {"text": "There is not enough information.", "sources": []}]}
            for _ in range(7)
        ]
        with patch("modules.reporting.get_llm_configuration", return_value={"enabled": True}), \
                patch("modules.reporting._get_retriever", return_value=object()), \
                patch("mh_report.generation.make_client", return_value=Mock(external=True)), \
                patch("mh_report.generation.full_report.generate_full_report",
                      return_value={"sections": abstaining_sections, "references": []}):
            report = build_individual_model_report(
                "bipolar", "Bipolar Type 1", age_group="18–24",
                external_llm_consent=True,
            )
        self.assertEqual(report["generation_mode"], "local_only")
        self.assertEqual(report["generation"], "deterministic_template")
        self.assertTrue(report["external_request_attempted"])
        self.assertIn("provider may have received", render_individual_model_report(report))
        self.assertNotIn("drafted by an external AI service", render_individual_model_report(report))

    def test_partial_generation_replaces_only_accepted_sections(self):
        generated_sections = [
            {"status": "supported", "claims": [{"text": "Accepted section wording.", "sources": []}]},
            *[{"status": "not_enough_information", "claims": [
                {"text": "Not enough information.", "sources": []}]} for _ in range(6)],
        ]
        with patch("modules.reporting.get_llm_configuration", return_value={"enabled": True}), \
                patch("modules.reporting._get_retriever", return_value=object()), \
                patch("mh_report.generation.make_client", return_value=Mock(external=True)), \
                patch("mh_report.generation.full_report.generate_full_report",
                      return_value={"sections": generated_sections, "references": []}):
            report = build_individual_model_report(
                "bipolar", "Bipolar Type 1", age_group="18–24",
                external_llm_consent=True,
            )
        self.assertEqual(report["generation_mode"], "local_with_external_ai_narrative")
        self.assertEqual(report["sections"][0]["text"], "Accepted section wording.")
        self.assertNotIn("Not enough information.", " ".join(
            section["text"] for section in report["sections"][1:]))

    def test_individual_reports_do_not_call_provider_without_consent_or_known_adult_age(self):
        cases = (
            ("academic_anxiety", "Mild Anxiety"),
            ("bipolar", "Bipolar Type 1"),
            ("schizophrenia_text", "general_community"),
            ("schizophrenia_eeg", "healthy"),
        )
        for module, category in cases:
            for age_group, consent in (("18–24", False), ("Under 18", True), (None, True),
                                       ("Prefer not to say", True)):
                with self.subTest(module=module, age_group=age_group, consent=consent), \
                        patch("modules.reporting.get_llm_configuration") as configuration:
                    report = build_individual_model_report(
                        module, category, age_group=age_group,
                        external_llm_consent=consent,
                    )
                    self.assertEqual(report["generation_mode"], "local_only")
                    self.assertFalse(report["external_request_attempted"])
                    configuration.assert_not_called()


if __name__ == "__main__":
    unittest.main()
