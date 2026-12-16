"""Orchestrate existing screening logic for one transient combined submission."""

from modules.assessment_result import build_unified_assessment_result, validate_unified_assessment_submission
from modules.bipolar.classifier import get_classifier as get_bipolar_classifier, validate_answers
from modules.schizophrenia.classifier import InvalidTextError, get_classifier as get_schizophrenia_classifier, validate_text as validate_schizophrenia_text
from modules.unified.classifier import InvalidUnifiedTextError, get_classifier as get_unified_classifier, validate_text
from modules.reporting import build_screening_report, canonical_results_from_assessment
from modules.assessment_context import validate_all_in_one_context


class InvalidCombinedAssessmentError(ValueError):
    """A component of the combined submission is incomplete or invalid."""


def run_combined_assessment(
    *, text, phq9_responses, gad7_responses, context_answers, bipolar_answers,
    external_llm_consent=False, report_context=None,
):
    """Run each existing compatible assessment separately and build a report.

    Questionnaire totals and model classifications remain separate; no combined
    score or diagnosis is produced. Inputs and results are held in memory only.
    """
    try:
        validate_text(text)
        validate_schizophrenia_text(text)
        validate_unified_assessment_submission(
            phq9_responses, gad7_responses, context_answers
        )
        validated_bipolar = validate_answers(bipolar_answers)
        report_context = validate_all_in_one_context(report_context)
    except (ValueError, TypeError) as error:
        raise InvalidCombinedAssessmentError(str(error)) from None

    depression = build_unified_assessment_result(
        phq9_responses, gad7_responses, context_answers
    )
    try:
        text_result = get_unified_classifier().analyze(text)
        schizophrenia_result = get_schizophrenia_classifier().analyze(text)
    except (InvalidTextError, InvalidUnifiedTextError) as error:
        raise InvalidCombinedAssessmentError(str(error)) from None
    bipolar_result = get_bipolar_classifier().analyze(validated_bipolar)

    questionnaire_results = depression["questionnaire_results"]
    phq9 = questionnaire_results["PHQ-9"]
    gad7 = questionnaire_results["GAD-7"]
    phq9_safety_flag = depression["safety_flags"]["PHQ-9"]["question_9"]

    report = build_screening_report(
        report_mode="all_in_one",
        phq9_responses=phq9_responses,
        gad7_responses=gad7_responses,
        context_answers=context_answers,
        canonical_results=canonical_results_from_assessment(depression),
        bipolar_category=bipolar_result["category"],
        experimental_outputs={
            "multi_category_text": text_result["label"],
            "schizophrenia_text": schizophrenia_result["category"],
            "bipolar": bipolar_result["category"],
        },
        external_llm_consent=external_llm_consent,
        report_context=report_context,
        submitted_text=text,
    )

    overview = [
        "Each component was run independently. Questionnaire results are not added together or compared.",
        f"Bipolar model category: {bipolar_result['category']}.",
        f"Schizophrenia-related text category: {schizophrenia_result['category']}.",
        f"Multi-category text result: {text_result['title']}.",
    ]

    return {
        "assessment_id": "mindful_all_in_one_v1",
        "completion_status": "complete",
        "text_analysis": {
            key: text_result[key]
            for key in (
                "model_id", "label", "title", "scores", "unclear",
                "short_text_warning", "decided_by", "crisis_flag", "limitations",
            )
        },
        "depression": {
            "questionnaire_results": {
                "PHQ-9": {key: phq9[key] for key in ("total_score", "severity", "completion_status")},
                "GAD-7": {key: gad7[key] for key in ("total_score", "severity", "completion_status")},
            },
            "safety_flags": {"question_9": phq9_safety_flag},
            "limitations": list(depression["limitations"]),
        },
        "bipolar": {
            "category": bipolar_result["category"],
            "limitations": list(bipolar_result["limitations"]),
        },
        "schizophrenia_text": {
            "category": schizophrenia_result["category"],
            "limitations": list(schizophrenia_result["limitations"]),
        },
        "combined_overview": overview,
        "limitations": [
            "This combined result is a screening report, not a diagnosis.",
            "Text-category scores are not clinical probabilities.",
            "The component assessments have different methods and must be interpreted separately.",
            "EEG image analysis is not included in this combined form; use its separate workflow.",
        ],
        "report": report,
    }
