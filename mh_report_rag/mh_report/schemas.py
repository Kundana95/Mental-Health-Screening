"""Input and output contracts.

Your backend sends an Assessment and gets back a Report. Both are Pydantic
models, so bad data fails loudly here instead of producing a wrong report.
"""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

# One questionnaire answer: 0 = not at all ... 3 = nearly every day.
# strict=True stops "2", 2.0 or True from being silently accepted.
Answer = Annotated[int, Field(ge=0, le=3, strict=True)]


class Strict(BaseModel):
    """Reject unknown fields, so a typo like "phq_9" cannot be ignored."""
    model_config = ConfigDict(extra="forbid")


# ---------- input ----------

class PHQ9Input(Strict):
    items: Annotated[list[Answer], Field(min_length=9, max_length=9)]
    # Optional follow-up question: how difficult have these problems made
    # daily life? 0 = not difficult at all ... 3 = extremely difficult.
    difficulty: Answer | None = None


class GAD7Input(Strict):
    items: Annotated[list[Answer], Field(min_length=7, max_length=7)]


class ExperimentalResult(Strict):
    """Output of one ML model. policy.py decides whether a user ever sees it."""
    module: str
    version: str
    label: str


AgeGroup = Literal["Under 18", "18\u201324", "25\u201334", "35\u201344",
                   "45 and above", "Prefer not to say"]


class Assessment(Strict):
    assessment_id: str
    # An exact age, or only the group a person chose. A group is never turned
    # into an invented exact age.
    age: Annotated[int, Field(ge=0, le=120, strict=True)] | None = None
    age_group: AgeGroup | None = None
    # The LLM stage will use this to keep real data away from a free API tier.
    data_origin: Literal["synthetic", "real"] = "synthetic"
    # True only if the person ticked a clear opt-in to send the minimal facts to
    # an external LLM. Must be a real boolean; "yes", 1 or "true" are rejected.
    external_llm_consent: StrictBool = False
    phq9: PHQ9Input | None = None
    gad7: GAD7Input | None = None
    experimental: list[ExperimentalResult] = Field(default_factory=list)

    @model_validator(mode="after")
    def _age_information_is_required(self):
        if self.age is None and self.age_group is None:
            raise ValueError("give an exact age or an age group")
        return self


# ---------- output ----------

class Claim(Strict):
    """One statement and the sources that support it.

    An empty list means the text is a fixed rule or restates the person's own
    answers, so there is no research claim to cite.
    """
    text: str
    sources: list[str] = Field(default_factory=list)


class Helpline(Strict):
    name: str
    number: str


class Safety(Strict):
    urgent: bool
    message: str
    helplines: list[Helpline]


class EndorsedItem(Strict):
    number: int          # 1-based item number on the questionnaire
    symptom: str
    value: int
    response: str


class QuestionnaireResult(Strict):
    instrument: Literal["PHQ-9", "GAD-7"]
    score: int
    max_score: int
    band: str
    at_or_above_follow_up_cutoff: bool
    endorsed_items: list[EndorsedItem]
    explanation: list[Claim]

    @model_validator(mode="after")
    def _score_matches_answers(self):
        if not 0 <= self.score <= self.max_score:
            raise ValueError("score is outside the instrument's range")
        if sum(item.value for item in self.endorsed_items) != self.score:
            raise ValueError("score does not equal the sum of the answers")
        return self


class ExperimentalNote(Strict):
    module: str
    title: str
    statement: str
    limitations: list[str]


class Reference(Strict):
    id: str
    authors: str
    year: int | None      # None when the source shows no date
    title: str
    url: str
    evidence_type: str
    topic: str
    limitations: str


class Report(Strict):
    schema_version: str = "1.0"
    assessment_id: str
    status: Literal["complete", "not_available"]
    safety: Safety
    overview: list[Claim]
    results: list[QuestionnaireResult] = Field(default_factory=list)
    experimental: list[ExperimentalNote] = Field(default_factory=list)
    patterns: list[Claim] = Field(default_factory=list)
    next_steps: list[Claim] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    references: list[Reference] = Field(default_factory=list)
    disclaimer: str

    @model_validator(mode="after")
    def _citations_resolve(self):
        """Every cited id has a reference, and no reference is unused.

        This also guards Stage 4: LLM output with an invented citation fails.
        """
        claims = self.overview + self.patterns + self.next_steps
        claims += [c for r in self.results for c in r.explanation]
        cited = {s for c in claims for s in c.sources}
        listed = {r.id for r in self.references}
        if cited != listed:
            raise ValueError(f"citations {sorted(cited)} do not match "
                             f"references {sorted(listed)}")
        return self
