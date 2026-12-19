"""Cautious, score-free report views for experimental individual model outputs.

These reports intentionally do not infer symptoms, causes, daily-life effects,
or treatment from experimental classifier labels. They use the existing model
category and, when provided, clearly marked self-reported context.
"""

from __future__ import annotations

import logging
from typing import Any

from modules.assessment_context import validate_individual_context

logger = logging.getLogger(__name__)


DISCLAIMER = (
    "This is an experimental screening estimate, not a clinical diagnosis or a "
    "substitute for professional assessment or care."
)

_MODULES = {
    "academic_anxiety": {
        "title": "Academic anxiety screening",
        "categories": {
            "Minimal Anxiety", "Mild Anxiety", "Moderate Anxiety", "Severe Anxiety",
        },
        "scope": (
            "This questionnaire focuses on experiences related to academic pressure. "
            "Its output should not be treated as a general anxiety assessment."
        ),
        "limits": (
            "The model category does not establish why you answered as you did or "
            "how these experiences affect your life."
        ),
        "disclaimer": "This academic-pressure model estimate is experimental and is not a general anxiety assessment or clinical diagnosis.",
    },
    "bipolar": {
        "title": "Bipolar-related experimental assessment",
        "categories": {"Bipolar Type 1", "Bipolar Type 2", "No Bipolar Indication"},
        "scope": (
            "This experimental model uses a small dataset and its inputs are not a "
            "validated clinical questionnaire. Its category cannot confirm or rule "
            "out bipolar disorder."
        ),
        "limits": (
            "This model output is not a clinically established pattern and cannot "
            "explain your experiences or their causes."
        ),
        "disclaimer": "This small-dataset model output is experimental, is not a clinical diagnosis, and cannot rule out bipolar disorder.",
    },
    "schizophrenia_text": {
        "title": "Schizophrenia-related text classification",
        "categories": {"general_community", "schizophrenia_community"},
        "scope": (
            "This experimental classifier compares text with research-text "
            "categories. It does not assess a person or establish a diagnosis."
        ),
        "limits": (
            "A text category cannot establish symptoms, personal circumstances, "
            "or effects on everyday life."
        ),
        "disclaimer": "This experimental text classification is not a clinical diagnosis and cannot establish or rule out schizophrenia.",
    },
    "schizophrenia_eeg": {
        "title": "EEG research classification",
        "categories": {"healthy", "schizophrenia", "unable"},
        "scope": (
            "This EEG output is an experimental research classification. "
            "Performance beyond chance has not been established for real clinical use."
        ),
        "limits": (
            "This classification is not a clinical EEG interpretation and cannot "
            "establish a person's symptoms or daily-life needs."
        ),
        "disclaimer": "This experimental EEG classification is not a clinical diagnosis and is not validated for medical decisions.",
    },
}


def build_individual_model_report(
    module: str, category: str, *, answer_choices: list[str] | None = None,
    context: dict[str, str] | None = None, external_llm_consent: bool = False,
    age_group: str | None = None, submitted_text: str | None = None,
) -> dict[str, Any]:
    """Build a deterministic report without changing a model's category."""
    config = _MODULES.get(module)
    if config is None or category not in config["categories"]:
        raise ValueError("Unsupported individual screening result.")
    context = {
        key: value for key, value in validate_individual_context(module, context).items()
        if value != "Prefer not to say"
    }

    themes = []
    standalone_text = module == "schizophrenia_text" and submitted_text is not None
    if module == "schizophrenia_text":
        from modules.schizophrenia.report_themes import reported_text_themes
        themes = reported_text_themes(submitted_text)
    result_text = _result_text(module, category)
    pattern_text = _pattern_summary(module, context, bool(answer_choices))
    sections = [
        {
            "title": "Your Screening Overview",
            "text": f"{config['title']}: {result_text} {config['scope']}",
        },
        {
            "title": "Understanding Your Results",
            "text": _interpretation_limit(module, config),
        },
        {
            "title": "Patterns Worth Noticing",
            "text": pattern_text,
        },
        {
            "title": "Everyday Well-being",
            "text": _daily_life_text(context),
        },
        {
            "title": "Personalized Recommendations",
            "text": _recommendation_text(module, context),
        },
        {
            "title": "Professional Support",
            "text": (
                "You can seek support whenever you feel worried, regardless of this "
                "result. A qualified mental-health professional can consider your "
                "full circumstances and answer questions about next steps."
            ),
        },
        {
            "title": "Screening Summary",
            "text": (
                f"Keep in mind: {config['limits']}"
                + (" The optional context here is self-reported and does not confirm, "
                   "change or explain the model category." if context else "")
            ),
        },
    ]
    result_label = _result_label(module, category)
    if standalone_text:
        result_label = ("Schizophrenia-community research text" if category == "schizophrenia_community"
                        else "General-community research text")
        sections[0]["text"] = ("MentalBERT V6 classified the passage as closer to examples in the research-text "
                               "category shown above. It classifies writing patterns and cannot establish symptoms "
                               "or diagnose schizophrenia.")
        sections[2]["text"] = _text_pattern_summary(themes, context)
        sections[3]["text"] = _text_daily_life(themes, context)
        sections[4]["text"] = _text_recommendations(themes, context)
        sections[1]["text"] = ("The category describes similarities to research text. "
                               "It cannot establish what you are experiencing or why.")
        sections[6]["text"] = ("Your own description is separate from "
                               "the experimental text category. This report cannot establish a diagnosis.")
    report = {
        "status": "complete",
        "module": module,
        "title": config["title"],
        "category": category,
        "result_label": result_label,
        "sections": sections,
        "disclaimer": config["disclaimer"],
        "generation": "deterministic_template",
        "generation_mode": "local_only",
        "external_request_attempted": False,
        "references": [],
    }
    if standalone_text:
        report["disclaimer"] += " For concerns, speak with a qualified mental-health professional."
    if not external_llm_consent or age_group not in {"18–24", "25–34", "35–44", "45 and above"}:
        if standalone_text:
            logger.info("schizophrenia text report local reason=%s",
                        "consent_not_granted" if not external_llm_consent else "age_not_eligible")
        return report
    if standalone_text:
        report["external_report_unavailable"] = True

    try:
        from modules.reporting import _get_retriever, get_llm_configuration
        from mh_report.generation import make_client
        from mh_report.generation.full_report import FullNarrativeError, MODULE_DISPLAY, generate_full_report
        from mh_report.generation.llm import GeminiClient

        if not get_llm_configuration()["enabled"]:
            if standalone_text:
                logger.warning("schizophrenia text report local reason=provider_not_configured")
            return report
        llm = make_client()
        if llm is None or not llm.external:
            if standalone_text:
                logger.warning("schizophrenia text report local reason=external_provider_unavailable")
            return report
        if standalone_text and isinstance(llm, GeminiClient):
            llm.max_attempts = 1
            llm.retry_validation = False
            llm.timeout = min(llm.timeout, 90)
            if llm.model == "gemini-3.5-flash":
                llm.thinking_level = "low"
    except Exception as error:
        import logging
        logging.getLogger(__name__).warning(
            "individual report provider unavailable (error_type=%s)", type(error).__name__)
        return report

    safe_context = {
        key: value for key, value in context.items()
        if key != "anything_else" and value != "Prefer not to say"
    }
    if "duration" in safe_context:
        safe_context["duration"] = _duration_words(safe_context["duration"])
    facts = {
        "module_scope": MODULE_DISPLAY[module],
        "fixed_model_category": category,
        "result_label": report["result_label"],
        "limitations": list(report["sections"][0:2]) + [
            {"text": report["disclaimer"]},
        ],
        "note": "This is an experimental model output, not a clinical finding.",
    }
    if standalone_text or (module == "schizophrenia_text" and themes):
        facts["self_reported_text_themes"] = themes
    try:
        generated = generate_full_report(
            module=module, assessment_facts=facts, context_answers=safe_context,
            retriever=_get_retriever(), llm=llm,
        )
    except FullNarrativeError as error:
        report["external_request_attempted"] = error.request_attempted
        if standalone_text:
            logger.warning("schizophrenia text report local reason=%s validation_code=%s attempted=%s",
                           error.reason, getattr(error, "validation_code", None), error.request_attempted)
        return report
    except Exception as error:
        import logging
        logging.getLogger(__name__).warning(
            "individual narrative fell back to local report (error_type=%s)", type(error).__name__)
        return report

    report["external_request_attempted"] = True
    references = generated["references"]
    by_id = {item["id"]: item for item in references}
    applied = False
    cited = set()
    for index, generated_section in enumerate(generated["sections"]):
        if standalone_text and index not in {2, 4}:
            continue
        if generated_section.get("status") != "supported" or not generated_section.get("claims"):
            continue
        paragraphs = []
        for claim in generated_section["claims"]:
            text = claim["text"]
            titles = [by_id[source]["title"] for source in claim["sources"] if source in by_id]
            if titles and not standalone_text:
                text += " (Evidence: " + "; ".join(dict.fromkeys(titles)) + ")"
            cited.update(claim["sources"])
            paragraphs.append(text)
        report["sections"][index]["text"] = " ".join(paragraphs)
        applied = True
    if not applied:
        if standalone_text:
            logger.warning("schizophrenia text report local reason=no_validated_narrative")
        return report
    report.pop("external_report_unavailable", None)
    report["generation"] = "llm_narrative"
    report["generation_mode"] = "local_with_external_ai_narrative"
    report["references"] = [
        {key: value for key, value in source.items() if key not in {"id", "authors"}}
        for source in references if not standalone_text or source["id"] in cited
    ]
    return report


def _interpretation_limit(module: str, config: dict[str, Any]) -> str:
    if module == "academic_anxiety":
        return ("This category comes from an experimental model using an academic-pressure "
                "questionnaire. It does not establish a general anxiety pattern and cannot "
                "explain what is causing your experience.")
    return (config["limits"] + " The category should be read only as the output of this "
            "experimental tool, alongside your own experience and any professional guidance.")


def _text_pattern_summary(themes: list[str], context: dict[str, str]) -> str:
    parts = []
    interpersonal = [theme for theme in ("feeling suspicious", "difficulty trusting others",
                     "pulling away from others") if theme in themes]
    experiences = [theme for theme in ("hearing voices", "confusing thoughts") if theme in themes]
    if interpersonal:
        parts.append("Your paragraph mentions " + ", ".join(interpersonal) + ".")
    if experiences:
        parts.append("You also describe " + " and ".join(experiences) + ".")
    if (interpersonal or experiences) and ("sleep difficulties" in themes or "effects on studies" in themes):
        parts.append("You describe these experiences alongside effects on your routine; the paragraph alone does not establish a cause.")
    if not parts and themes:
        parts.append("Your paragraph mentions " + " and ".join(themes) + ".")
    if not parts:
        parts.append("The paragraph did not provide clear first-person wording for the patterns this local report can summarize.")
    if context.get("duration") not in (None, "Not sure", "It varies", "Prefer not to say"):
        parts.append("You indicated you have been thinking about the concern for " +
                     _duration_words(context["duration"]) + ".")
    return " ".join(parts)


def _text_daily_life(themes: list[str], context: dict[str, str]) -> str:
    parts = []
    if "effects on studies" in themes or "sleep difficulties" in themes:
        areas = [label for theme, label in (("effects on studies", "studies"),
                 ("sleep difficulties", "sleep")) if theme in themes]
        parts.append("Your paragraph describes effects on " + " and ".join(areas) + ".")
    impact = context.get("impact")
    if impact in {"Studies or work", "Relationships or social life", "Daily routines", "More than one area"}:
        label = {"Relationships or social life": "relationships or social connections",
                 "Studies or work": "study or work responsibilities",
                 "Daily routines": "everyday routines", "More than one area": "more than one area of daily life"}[impact]
        parts.append("You identified " + label + " as an area that may feel affected.")
    return " ".join(parts) or "There was not enough clear information to describe an effect on daily life."


def _text_recommendations(themes: list[str], context: dict[str, str]) -> str:
    suggestions = []
    if "sleep difficulties" in themes:
        suggestions.append("If sleep is difficult, consider noting when it happens and discussing it with a health professional.")
    if "effects on studies" in themes or context.get("impact") == "Studies or work":
        suggestions.append("For study or work demands, consider asking a tutor, adviser, or trusted person for help with one manageable task.")
    if "hearing voices" in themes or "feeling suspicious" in themes or "confusing thoughts" in themes:
        suggestions.append("If these experiences feel distressing or interfere with daily life, consider telling a qualified mental-health professional what you notice and how it affects you.")
    if context.get("support_preference") == "I am not looking for a next step right now":
        return "You indicated that you are not looking for a next step right now. You can return to this report if you choose."
    if not suggestions:
        suggestions.append("If something is concerning you, consider discussing your own experience with a qualified professional or someone you trust.")
    return " ".join(suggestions)


def _duration_words(value: str) -> str:
    return {
        "Less than a month": "a short time",
        "1–6 months": "a few months",
        "More than 6 months": "a longer time",
        "It varies": "a period that varies",
        "Not sure": "an unclear period",
    }.get(value, value)


def _pattern_summary(module: str, context: dict[str, str], had_questionnaire_answers: bool) -> str:
    observations = []
    reason = context.get("reason")
    if reason:
        reason_summary = {
            "Study pressure has been on my mind": "academic pressure",
            "A recent academic situation prompted me": "reflection after a recent academic situation",
            "Something about my situation made me curious": "curiosity about personal circumstances",
            "A concern I have been reflecting on": "ongoing reflection about a concern",
            "I was curious about how the text or EEG tool works": "curiosity about how the tools work",
            "Something I shared or an image prompted me": "reflection prompted by something shared or an image",
            "Someone suggested I try this screening": "a suggestion from someone to try the screening",
            "Someone suggested I try these tools": "a suggestion from someone to try the tools",
            "I am exploring the tool": "exploration of the screening",
            "I am exploring the tools": "exploration of the tools",
        }.get(reason)
        if reason_summary:
            observations.append(reason_summary)
    duration = context.get("duration")
    if duration and duration != "Prefer not to say":
        observations.append(f"a time frame of {_duration_words(duration)}")
    challenge = context.get("challenge")
    if challenge and challenge != "Something else":
        challenge_summary = {
            "Planning or starting study tasks": "getting organized or starting study tasks",
            "Keeping up with workload": "keeping up with study demands",
            "Deadlines or exam preparation": "managing deadlines or exam preparation",
            "Balancing study with other parts of life": "balancing study with other parts of life",
            "Making sense of my situation": "making sense of your situation",
            "Managing everyday responsibilities": "managing everyday responsibilities",
            "Deciding what support to seek": "deciding what support might be useful",
            "Talking about my concerns": "finding a way to talk about your concerns",
            "My reason for trying the tool": "your reason for trying the tool",
            "How this concern affects my day": "understanding how a concern affects your day",
            "What I am unsure about": "working out what remains unclear",
            "What the tool can and cannot tell me": "understanding the tool's limits",
        }.get(challenge)
        if challenge_summary:
            observations.append(f"the challenge of {challenge_summary}")
    if observations:
        text = "The context you shared centers on " + "; ".join(observations) + "."
        return text + " These are your own priorities, not findings inferred from the model."
    if context.get("anything_else"):
        return ("You shared an optional note, but this report does not interpret free-text notes. "
                "The experimental category alone cannot describe your personal pattern.")
    if had_questionnaire_answers:
        return ("The questionnaire produces an experimental category, but it cannot identify "
                "a personal pattern or explain your circumstances. Your own concerns remain "
                "the best guide to what may be worth discussing.")
    return ("No optional context was shared, so this report cannot describe personal patterns. "
            "The experimental category alone does not explain your circumstances.")


def _daily_life_text(context: dict[str, str]) -> str:
    impact = context.get("impact")
    if impact:
        if impact == "None that I want to report":
            return ("You did not identify an area of daily life you wanted to report as affected. "
                    "This reflects your answer and was not independently assessed by the model.")
        if impact == "Not sure":
            return ("You were unsure whether daily life feels affected. The screening did not "
                    "assess or verify day-to-day impact.")
        impact_summary = {
            "Studies or work": "study or work responsibilities",
            "Relationships or social life": "relationships or social connections",
            "Daily routines": "everyday routines",
            "More than one area": "more than one area of daily life",
        }.get(impact, impact.lower())
        return (f"You identified {impact_summary} as an area that may feel affected. "
                "This reflects your perspective; the screening did not assess or verify impact.")
    return (
        "This assessment did not establish how your experiences affect daily life. "
        "There is not enough information here to make that claim."
    )


def _recommendation_text(module: str, context: dict[str, str]) -> str:
    preference = context.get("support_preference")
    suggestions = []
    challenge = context.get("challenge")
    if module == "academic_anxiety" and challenge in {
        "Planning or starting study tasks", "Keeping up with workload", "Deadlines or exam preparation",
    }:
        suggestions.append("For the study challenge you identified, try writing down one upcoming task and its first small action. You could use that list to plan a conversation with a tutor or someone you trust.")
    if preference == "Someone to talk with":
        suggestions.append("If it feels right, a conversation with someone you trust or a qualified professional may help you think through your concerns.")
    elif preference == "Information about professional support":
        suggestions.append("A qualified mental-health professional can explain support options based on your circumstances.")
    elif preference == "Help planning workload or deadlines":
        suggestions.append("Consider asking a tutor, adviser, or trusted person to help break upcoming tasks into manageable steps.")
    elif preference == "Practical study routine ideas":
        suggestions.append("A simple written plan with one priority at a time is a low-pressure place to start.")
    elif preference == "I am not looking for a next step right now":
        suggestions.append("You indicated that you are not looking for a next step right now. You can return to this report or seek support later if you choose.")
    elif preference == "Help understanding this screening's limits" or preference == "A clear explanation of the tools' limits":
        suggestions.append("The limitations section can help you decide what this tool can and cannot tell you; it may also be useful to discuss remaining questions with a qualified professional.")
    elif preference == "Understanding the tool's limits":
        suggestions.append("The limitations section can help you decide what this tool can and cannot tell you; remaining questions can be discussed with a qualified professional.")
    elif preference == "Practical next-step information":
        suggestions.append("If you want a next step, consider discussing your own concerns with a qualified professional, who can consider your full circumstances.")
    elif preference == "Practical ideas for daily routines":
        suggestions.append("Choose one everyday routine that feels manageable to adjust, and review whether that change feels useful to you.")
    if not suggestions and context.get("impact") not in {None, "None that I want to report", "Prefer not to say"}:
        suggestions.append("If the area you identified continues to concern you, consider noting what kind of support would feel useful and discussing it with someone you trust.")
    if not suggestions:
        suggestions.append("This experimental output cannot identify what support you need. If something is concerning you, consider discussing your own experience with a qualified professional; you do not need to act on the model category alone.")
    return " ".join(suggestions)


def render_individual_model_report(report: dict[str, Any]) -> str:
    """Render the same score-free individual report as plain Markdown."""
    if report.get("generation") not in ("deterministic_template", "llm_narrative"):
        raise ValueError("Unsupported individual report format.")
    if report.get("generation_mode") == "local_with_external_ai_narrative":
        generation_note = "This report’s narrative was drafted by an external AI service after your consent and checked automatically against retrieved evidence and permitted assessment facts. It has not been reviewed by a person."
    elif report.get("external_request_attempted"):
        generation_note = "This report was generated locally. An external request was attempted after consent; the provider may have received the permitted summary, but no generated narrative was included."
    else:
        generation_note = "This report was generated locally. No external AI service was contacted."
    lines = ["# Screening report", "", f"*{generation_note}*", ""]
    for section in report["sections"]:
        lines.extend((f"## {section['title']}", "", section["text"], ""))
    lines.extend((f"*{report['disclaimer']}*", ""))
    if report.get("references"):
        lines.extend(("## Evidence and References", ""))
        for source in report["references"]:
            lines.append(f"- [{source['title']}]({source['url']})")
        lines.append("")
    return "\n".join(lines)


def _result_text(module: str, category: str) -> str:
    if module == "schizophrenia_text":
        return (
            "Text resembles schizophrenia."
            if category == "schizophrenia_community"
            else "Text does not resemble schizophrenia."
        )
    if module == "schizophrenia_eeg":
        return {
            "healthy": "The experimental model assigned the healthy-control research category.",
            "schizophrenia": "The experimental model assigned the schizophrenia research category.",
            "unable": "The experimental model could not reliably classify this input.",
        }[category]
    if module == "bipolar":
        words = {"Bipolar Type 1": "Bipolar Type One", "Bipolar Type 2": "Bipolar Type Two",
                 "No Bipolar Indication": "No Bipolar Indication"}
        return f"The experimental model returned the {words[category]} category."
    if module == "academic_anxiety":
        return category
    return f"The experimental model returned the {category} category."


def _result_label(module: str, category: str) -> str:
    if module == "schizophrenia_text":
        return _result_text(module, category)
    if module == "schizophrenia_eeg":
        return {
            "healthy": "EEG pattern resembles the healthy-control research group.",
            "schizophrenia": "EEG pattern resembles the schizophrenia research group.",
            "unable": "Unable to reliably classify the uploaded EEG image.",
        }[category]
    return category
