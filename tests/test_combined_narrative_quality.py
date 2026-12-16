import json
import pytest

from modules.report_themes import broader_reported_themes
from modules.reporting import build_screening_report, canonical_results_from_assessment, ReportGenerationError
from modules.assessment_result import build_unified_assessment_result, CONTEXT_OPTIONS
from mh_report.generation.full_report import _asserts_unsupported_causality, _unsupported_experiences, _near_duplicate
from mh_report.schemas import Claim


def test_explicit_themes_are_separate_from_negated_or_quoted_text():
    assert "persistent worry" in broader_reported_themes("I worry constantly.")
    assert "difficulty concentrating" in broader_reported_themes("I have trouble concentrating.")
    assert not broader_reported_themes('I do not worry constantly. She said "I hear voices".')


def test_generated_experiences_and_repetition_need_support():
    facts = {"questionnaire_results": [{"reported_experiences": ["sleep problems"]}]}
    assert not _unsupported_experiences("You reported sleep problems.", facts, {})
    assert _unsupported_experiences("You reported hearing voices.", facts, {})
    assert _near_duplicate("You reported sleep problems.", [Claim(text="You reported sleep problems.")])


def test_causality_check_allows_explicit_denial_but_rejects_causal_claims():
    assert not _asserts_unsupported_causality(
        "You reported both experiences, but this does not mean one caused the other.")
    assert _asserts_unsupported_causality("Persistent worry can make sleep more difficult.")


def test_all_in_one_does_not_return_a_local_report_when_consent_is_absent():
    context = {key: options[0] for key, options in CONTEXT_OPTIONS.items()}
    context["age_group"] = "18–24"
    context["sleep_quality"] = "Poor"
    context["stress_level"] = "High"
    phq = [1, 1, 2, 0, 0, 0, 1, 0, 0]
    gad = [1, 2, 1, 0, 0, 0, 0]
    scores = build_unified_assessment_result(phq, gad, context)
    with pytest.raises(ReportGenerationError, match="consent_required"):
        build_screening_report(
            report_mode="all_in_one", phq9_responses=phq, gad7_responses=gad,
            context_answers=context, canonical_results=canonical_results_from_assessment(scores),
            report_context={"perceived_daily_impact": "Studies or work",
                            "support_preference": "I am not looking for a next step right now"},
            submitted_text="I am stressed about my studies.",
        )


def test_item_nine_safety_flag_remains_deterministic_when_ai_consent_is_absent():
    context = {key: options[0] for key, options in CONTEXT_OPTIONS.items()}
    context["age_group"] = "18–24"
    phq, gad = [0] * 8 + [1], [1] * 7
    scores = build_unified_assessment_result(phq, gad, context)
    assert scores["safety_flags"]["PHQ-9"]["question_9"] is True
    with pytest.raises(ReportGenerationError, match="consent_required"):
        build_screening_report(
            report_mode="all_in_one", phq9_responses=phq, gad7_responses=gad,
            context_answers=context, canonical_results=canonical_results_from_assessment(scores),
        )
