"""Optional self-reported context for personalizing screening reports.

These answers are not model features or diagnostic questions. They are validated
against the choices shown by the frontend and are never persisted or logged.
"""

from __future__ import annotations

MAX_CONTEXT_TEXT_LENGTH = 1000
AGE_GROUPS = ("Under 18", "18–24", "25–34", "35–44", "45 and above", "Prefer not to say")


def validate_report_age_group(value):
    """Validate the age group used only for external-report eligibility."""
    if value is None or value == "":
        return None
    if not isinstance(value, str) or value not in AGE_GROUPS:
        raise ValueError("Select a valid age group.")
    return value

_COMMON = {
    "duration": (
        "Less than a month", "1–6 months", "More than 6 months",
        "It varies", "Not sure", "Prefer not to say",
    ),
    "impact": (
        "Studies or work", "Relationships or social life", "Daily routines",
        "More than one area", "None that I want to report", "Not sure",
        "Prefer not to say",
    ),
}

INDIVIDUAL_CONTEXT_OPTIONS = {
    "academic_anxiety": {
        "reason": (
            "Study pressure has been on my mind", "A recent academic situation prompted me",
            "Someone suggested I try this screening", "I am exploring the tool",
            "Prefer not to say",
        ),
        **_COMMON,
        "challenge": (
            "Planning or starting study tasks", "Keeping up with workload",
            "Deadlines or exam preparation", "Balancing study with other parts of life",
            "Something else", "Prefer not to say",
        ),
        "support_preference": (
            "Practical study routine ideas", "Help planning workload or deadlines",
            "Someone to talk with", "Information about professional support",
            "Understanding the tool's limits", "Something else", "Prefer not to say",
        ),
    },
    "bipolar": {
        "reason": (
            "Something about my situation made me curious", "A concern I have been reflecting on",
            "Someone suggested I try this screening", "I am exploring the tool",
            "Prefer not to say",
        ),
        **_COMMON,
        "challenge": (
            "Making sense of my situation", "Managing everyday responsibilities",
            "Deciding what support to seek", "Talking about my concerns",
            "Something else", "Prefer not to say",
        ),
        "support_preference": (
            "Help understanding this screening's limits", "Someone to talk with",
            "Information about professional support", "Practical next-step information",
            "I am not looking for a next step right now", "Something else",
            "Prefer not to say",
        ),
    },
    "schizophrenia_text": {
        "reason": (
            "I was curious about how the text or EEG tool works", "Something I shared or an image prompted me",
            "Someone suggested I try these tools", "I am exploring the tools",
            "Prefer not to say",
        ),
        **_COMMON,
        "challenge": (
            "My reason for trying the tool", "How this concern affects my day",
            "What I am unsure about", "What the tool can and cannot tell me",
            "Something else", "Prefer not to say",
        ),
        "support_preference": (
            "A clear explanation of the tools' limits", "Someone to talk with",
            "Information about professional support", "Practical next-step information",
            "I am not looking for a next step right now", "Something else",
            "Prefer not to say",
        ),
    },
    # The same optional context block appears on the dual text/EEG page, so users
    # answer it once and the report remains explicitly separate from both models.
    "schizophrenia_eeg": None,
}
INDIVIDUAL_CONTEXT_OPTIONS["schizophrenia_eeg"] = INDIVIDUAL_CONTEXT_OPTIONS["schizophrenia_text"]

ALL_IN_ONE_CONTEXT_OPTIONS = {
    "assessment_reason": (
        "I wanted to reflect on something I have noticed", "A recent situation prompted me",
        "Someone suggested I try this assessment", "I am exploring the tool",
        "Prefer not to say",
    ),
    "perceived_daily_impact": _COMMON["impact"],
    "support_preference": (
        "Practical ideas for daily routines", "Someone to talk with",
        "Information about professional support", "Help understanding the tool's limits",
        "I am not looking for a next step right now", "Prefer not to say",
    ),
}


def validate_individual_context(module: str, context=None) -> dict[str, str]:
    """Return supplied optional context after strict, non-scoring validation."""
    if context is None:
        return {}
    if not isinstance(context, dict):
        raise ValueError("Context answers must be an object.")
    options = INDIVIDUAL_CONTEXT_OPTIONS.get(module)
    if options is None:
        raise ValueError("Unsupported context module.")
    allowed = set(options) | {"anything_else"}
    if any(not isinstance(key, str) or key not in allowed for key in context):
        raise ValueError("Context contains an unsupported field.")
    cleaned = {}
    for key, value in context.items():
        if value is None or value == "":
            continue
        if not isinstance(value, str):
            raise ValueError("Context answers must be text choices.")
        value = value.strip()
        if not value:
            continue
        if key == "anything_else":
            if len(value) > MAX_CONTEXT_TEXT_LENGTH:
                raise ValueError("The optional note is too long.")
            if any(ord(char) < 32 and char not in "\n\r\t" for char in value):
                raise ValueError("The optional note contains unsupported characters.")
        elif value not in options[key]:
            raise ValueError("Choose a listed answer for each context question.")
        cleaned[key] = value
    return cleaned


def validate_all_in_one_context(context=None) -> dict[str, str]:
    """Validate the skippable All-in-One report-context choices."""
    if context is None:
        return {}
    if not isinstance(context, dict) or any(key not in ALL_IN_ONE_CONTEXT_OPTIONS for key in context):
        raise ValueError("Context contains an unsupported field.")
    cleaned = {}
    for key, value in context.items():
        if value is None or value == "":
            continue
        if not isinstance(value, str) or value not in ALL_IN_ONE_CONTEXT_OPTIONS[key]:
            raise ValueError("Choose a listed answer for each context question.")
        cleaned[key] = value
    return cleaned
