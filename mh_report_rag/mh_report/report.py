"""Builds the report from templates.

Stage 4 will let the LLM rewrite the *explanations* using retrieved evidence.
Scores, bands, safety text and next-step choices stay here in code, and this
template version remains the fallback if the LLM output fails verification.
"""
from .instruments import DIFFICULTY, GAD7, PHQ9, RESPONSES, Instrument
from .policy import experimental_notes, is_flagged
from .safety import assess_safety
from .schemas import (Assessment, Claim, EndorsedItem, QuestionnaireResult,
                      Report)
from .sources import ACCURACY, SOURCES

MINIMUM_AGE = 18
SOURCE_FOR = {i.name: i.source_id for i in (PHQ9, GAD7)}

DISCLAIMER = (
    "This is an experimental student research prototype. It is not a "
    "diagnosis, not medical advice, and not a substitute for assessment by a "
    "qualified professional."
)

LIMITATIONS = [
    "Questionnaires cover only the symptoms they ask about, over the last 2 "
    "weeks, as you reported them.",
    "A screening score cannot show what is causing symptoms. Physical health, "
    "medicines, substances and life events can all matter.",
    "This report knows nothing about you beyond the answers you gave.",
]


def is_minor(a: Assessment) -> bool:
    """Uses the exact age if there is one, otherwise the chosen age group."""
    if a.age is not None:
        return a.age < MINIMUM_AGE
    return a.age_group == "Under 18"


def _join(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def _result(instrument: Instrument, items: list[int],
            difficulty: int | None = None) -> QuestionnaireResult:
    score = sum(items)
    band = instrument.band(score)
    above = score >= instrument.follow_up_cutoff
    endorsed = [
        EndorsedItem(number=i + 1, symptom=instrument.symptoms[i], value=v,
                     response=RESPONSES[v])
        for i, v in enumerate(items) if v > 0
    ]

    explanation = [Claim(
        text=f"You scored {score} out of {instrument.max_score} on the "
             f"{instrument.name}, which is in the {band} range for "
             f"{instrument.measures}.",
        sources=[instrument.source_id])]

    # PHQ-9 item 9 is handled by the safety block, not listed as a "top symptom".
    symptoms = [e for e in endorsed
                if not (instrument is PHQ9 and e.number == 9)]
    if symptoms:
        top = max(e.value for e in symptoms)
        names = [e.symptom for e in symptoms if e.value == top]
        explanation.append(Claim(
            text=f"Your highest answer was \"{RESPONSES[top].lower()}\", for: "
                 f"{_join(names)}."))
    elif not endorsed:
        explanation.append(Claim(
            text="You answered \"not at all\" to every question."))

    condition, sensitivity, specificity = ACCURACY[instrument.name]
    position = "at or above" if above else "below"
    explanation.append(Claim(
        text=f"Your score is {position} {instrument.follow_up_cutoff}, a "
             f"common point for suggesting further assessment. In the study "
             f"cited, this cut-off had {sensitivity}% sensitivity and "
             f"{specificity}% specificity for {condition}. That means a score "
             f"on either side of it can be wrong about an individual.",
        sources=[instrument.source_id]))

    if difficulty is not None and endorsed:
        explanation.append(Claim(
            text=f"You said these problems have made daily life "
                 f"{DIFFICULTY[difficulty]}."))

    return QuestionnaireResult(
        instrument=instrument.name, score=score,
        max_score=instrument.max_score, band=band,
        at_or_above_follow_up_cutoff=above,
        endorsed_items=endorsed, explanation=explanation)


def _patterns(a: Assessment, results: list[QuestionnaireResult]) -> list[Claim]:
    """Only observations we can read directly off the answers. No causes."""
    patterns = []
    if a.phq9 and a.gad7:
        # PHQ-9 item 8 covers slowness OR restlessness, so we say exactly that.
        if a.phq9.items[7] > 0 and a.gad7.items[4] > 0:
            patterns.append(Claim(
                text="You reported restlessness on the GAD-7. You also reported "
                     "something on the PHQ-9 question about moving slowly or "
                     "being restless. This report cannot tell why."))
        if all(r.at_or_above_follow_up_cutoff for r in results):
            patterns.append(Claim(
                text="Both your depression and anxiety scores reached the "
                     "level where further assessment is usually suggested, so "
                     "it is worth mentioning both."))
    return patterns


def _next_steps(a: Assessment, results: list[QuestionnaireResult],
                urgent: bool) -> list[Claim]:
    steps = []
    if urgent:
        steps.append(Claim(text="First, use the support contacts at the top of "
                                "this report today."))
        steps.append(Claim(
            text="See a doctor or mental health professional soon and tell "
                 "them about these thoughts, whatever your total score is."))

    above = [r for r in results if r.at_or_above_follow_up_cutoff]
    if above:
        names = _join([r.instrument for r in above])
        noun = "result" if len(above) == 1 else "results"
        steps.append(Claim(
            text=f"Arrange to talk with a doctor, psychologist or counsellor "
                 f"about your {names} {noun}. You can take this report with "
                 f"you.",
            sources=[SOURCE_FOR[r.instrument] for r in above]))
    elif not urgent and any(r.endorsed_items for r in results):
        steps.append(Claim(
            text="If the problems you reported continue, get worse or affect "
                 "your studies, work or relationships, talk with a doctor or "
                 "counsellor. You do not need a high score to ask for help."))

    if is_flagged(a.experimental, "bipolar_rf"):
        steps.append(Claim(
            text="If you see a professional, you can mention any changes you "
                 "have noticed in your mood, energy or sleep over time. Do "
                 "not treat the experimental model's result as a finding."))

    if not steps:
        steps.append(Claim(
            text="No specific follow-up is suggested by these answers. Seek "
                 "support at any time if something is worrying you."))
    return steps


def generate_report(data: Assessment | dict) -> Report:
    """The single entry point your backend calls."""
    a = data if isinstance(data, Assessment) else Assessment.model_validate(data)
    safety = assess_safety(a)

    if is_minor(a):
        message = (
            "This prototype is only for people aged 18 or over, so it does "
            "not interpret your answers. If something is troubling you, "
            "please talk to a parent, teacher, school counsellor or another "
            "adult you trust, or contact Tele-MANAS.")
        # The safety block is still returned: age must never hide a helpline.
        return Report(assessment_id=a.assessment_id, status="not_available",
                      safety=safety, overview=[Claim(text=message)],
                      disclaimer=DISCLAIMER)

    results = []
    if a.phq9:
        results.append(_result(PHQ9, a.phq9.items, a.phq9.difficulty))
    if a.gad7:
        results.append(_result(GAD7, a.gad7.items))
    notes = experimental_notes(a.experimental)

    if results:
        overview = "This report covers: " + _join(
            [r.instrument for r in results]) + "."
    else:
        overview = "No questionnaire answers were provided, so there are no scores."

    patterns = _patterns(a, results)
    next_steps = _next_steps(a, results, safety.urgent)

    # References = exactly the sources the report cites, nothing extra.
    claims = [c for r in results for c in r.explanation] + patterns + next_steps
    cited = sorted({s for c in claims for s in c.sources})

    return Report(
        assessment_id=a.assessment_id,
        status="complete" if results or notes else "not_available",
        safety=safety,
        overview=[Claim(text=overview)],
        results=results,
        experimental=notes,
        patterns=patterns,
        next_steps=next_steps,
        limitations=LIMITATIONS,
        references=[SOURCES[s] for s in cited],
        disclaimer=DISCLAIMER,
    )
