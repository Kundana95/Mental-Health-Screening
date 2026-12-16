"""The contract between the main application and this report engine.

The main application stays the authority for questionnaire totals, bands and the
PHQ-9 item 9 flag. This module accepts what it already holds, checks that this
engine would compute the same thing (failing closed if not), and keeps only the
context answers approved for the report.
"""
from typing import Literal

from pydantic import Field, StrictBool, model_validator

from .instruments import GAD7, PHQ9
from .schemas import (AgeGroup, Answer, Assessment, ExperimentalResult, GAD7Input,
                      PHQ9Input, Strict)

ReportMode = Literal["individual_depression", "all_in_one"]
BIPOLAR_CATEGORIES = ("Bipolar Type 1", "Bipolar Type 2", "No Bipolar Indication")
PREFER = "Prefer not to say"

CHOICES = {
    "current_status": ["Student", "Employed", "Self-employed", "Unemployed", "Other", PREFER],
    "sleep_duration": ["Less than 5 hours", "5–6 hours", "7–8 hours",
                       "More than 8 hours", "My sleep schedule varies considerably"],
    "sleep_quality": ["Very good", "Good", "Fair", "Poor", "Very poor"],
    "stress_level": ["Very low", "Low", "Moderate", "High", "Very high"],
    "physical_activity": ["Never", "1–2 days per week", "3–4 days per week",
                          "5 or more days per week"],
    "emotional_support": ["Always", "Often", "Sometimes", "Rarely", "Never", PREFER],
    "assessment_reason": ["I wanted to reflect on something I have noticed", "A recent situation prompted me",
                          "Someone suggested I try this assessment", "I am exploring the tool", PREFER],
    "perceived_daily_impact": ["Studies or work", "Relationships or social life", "Daily routines",
                               "More than one area", "None that I want to report", "Not sure", PREFER],
    "support_preference": ["Practical ideas for daily routines", "Someone to talk with",
                           "Information about professional support", "Help understanding the tool's limits",
                           "I am not looking for a next step right now", PREFER],
    # Collected by the app but never used in a report:
    "tobacco_use": ["No", "Occasionally", "Daily", PREFER],
    "alcohol_frequency": ["Never", "Less than once a month", "1–3 times a month",
                          "1–2 times a week", "3 or more times a week", PREFER],
}
APPROVED_FOR_REPORT = ("sleep_duration", "sleep_quality", "stress_level",
                       "physical_activity", "emotional_support", "current_status",
                       "assessment_reason", "perceived_daily_impact", "support_preference")


class CanonicalMismatch(ValueError):
    """The main application's results and this engine's recomputation disagree."""


class ContextAnswers(Strict):
    """Literal self-reported choices. They never change a score or a band."""
    age_group: AgeGroup | None = None
    current_status: str | None = None
    sleep_duration: str | None = None
    sleep_quality: str | None = None
    stress_level: str | None = None
    physical_activity: str | None = None
    tobacco_use: str | None = None
    alcohol_frequency: str | None = None
    emotional_support: str | None = None
    assessment_reason: str | None = None
    perceived_daily_impact: str | None = None
    support_preference: str | None = None

    @model_validator(mode="after")
    def _valid_choices(self):
        for field, allowed in CHOICES.items():
            value = getattr(self, field)
            if value is not None and value not in allowed:
                raise ValueError(f"{field}: {value!r} is not an offered answer")
        return self

    def for_report(self) -> dict[str, str]:
        """Approved fields only; 'Prefer not to say' counts as not provided."""
        found = {k: getattr(self, k) for k in APPROVED_FOR_REPORT}
        return {k: v for k, v in found.items() if v and v != PREFER}


class CanonicalQuestionnaire(Strict):
    total_score: int
    severity: str


class CanonicalResults(Strict):
    phq9: CanonicalQuestionnaire | None = None
    gad7: CanonicalQuestionnaire | None = None
    question_9: bool | None = None


class UnifiedInput(Strict):
    report_mode: ReportMode
    # Required, with no default: a missing value must never silently mean "synthetic".
    data_origin: Literal["synthetic", "real"]
    # Opt-in for real data only (see README, "External LLM and consent").
    external_llm_consent: StrictBool = False
    assessment_id: str = "unspecified"
    age_group: AgeGroup
    phq9_responses: list[Answer] = Field(min_length=9, max_length=9)
    gad7_responses: list[Answer] | None = Field(default=None, min_length=7, max_length=7)
    phq9_difficulty: Answer | None = None
    context_answers: ContextAnswers = Field(default_factory=ContextAnswers)
    bipolar_category: Literal["Bipolar Type 1", "Bipolar Type 2", "No Bipolar Indication"] | None = None
    canonical: CanonicalResults | None = None

    @model_validator(mode="after")
    def _mode_rules(self):
        if self.report_mode == "all_in_one" and self.gad7_responses is None:
            raise ValueError("all_in_one needs gad7_responses")
        if self.report_mode == "individual_depression" and self.bipolar_category:
            raise ValueError("an individual depression report takes no other module's output")
        ctx = self.context_answers.age_group
        if ctx is not None and ctx != self.age_group:
            raise ValueError("age_group and context_answers.age_group disagree")
        return self

    def to_assessment(self) -> Assessment:
        """No exact age is ever invented: only the chosen group is passed on."""
        experimental = []
        if self.bipolar_category:
            # The main app returns no model version, so the adapter names the one it knows.
            experimental.append(ExperimentalResult(
                module="bipolar_rf", version="main-app", label=self.bipolar_category))
        return Assessment(
            assessment_id=self.assessment_id, age_group=self.age_group,
            data_origin=self.data_origin,
            external_llm_consent=self.external_llm_consent,
            phq9=PHQ9Input(items=self.phq9_responses, difficulty=self.phq9_difficulty),
            gad7=GAD7Input(items=self.gad7_responses) if self.gad7_responses else None,
            experimental=experimental)

    def check_canonical(self) -> None:
        """Raise CanonicalMismatch unless the main app's results match ours exactly."""
        if self.canonical is None:
            return
        problems = []
        for name, inst, items, given in (
                ("PHQ-9", PHQ9, self.phq9_responses, self.canonical.phq9),
                ("GAD-7", GAD7, self.gad7_responses, self.canonical.gad7)):
            if given is None or items is None:
                continue
            total = sum(items)
            if given.total_score != total:
                problems.append(f"{name} total differs")
            if given.severity.strip().lower() != inst.band(total).lower():
                problems.append(f"{name} severity differs")
        if self.canonical.question_9 is not None and \
                self.canonical.question_9 != (self.phq9_responses[8] > 0):
            problems.append("PHQ-9 item 9 flag differs")
        if problems:
            raise CanonicalMismatch("; ".join(problems))
