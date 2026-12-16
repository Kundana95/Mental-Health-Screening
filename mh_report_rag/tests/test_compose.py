"""A3: the seven-section layout. Deterministic, grounded, score-free."""
import re

import pytest

from mh_report.compose import TITLES
from mh_report.generation import render_markdown
from test_generation import retriever  # noqa: F401 (fixture)
from test_public import payload, run, visible_text  # noqa: F401

CONTEXT = dict(sleep_duration="5–6 hours", sleep_quality="Poor", stress_level="High",
               physical_activity="Never", emotional_support="Rarely", current_status="Student")
GOOD = dict(sleep_duration="7–8 hours", sleep_quality="Good", stress_level="Low",
            physical_activity="5 or more days per week", emotional_support="Always")


def ctx(**kw):
    return {"context_answers": kw}


def sections(report):
    return {s.number: s for s in report.layout}


def text(sec):
    return " ".join(c.text for c in sec.claims)


def test_all_in_one_has_exactly_the_seven_sections_in_order(retriever):  # noqa: F811
    r = run(retriever)
    assert [s.number for s in r.layout] == list(range(1, 8))
    assert [s.title for s in r.layout] == [TITLES[n] for n in range(1, 8)]


def test_individual_depression_uses_relevant_sections_and_no_other_module(retriever):  # noqa: F811
    r = run(retriever, report_mode="individual_depression", bipolar_category=None)
    body = visible_text(r).lower()
    for word in ("anxiety", "anxious", "gad", "bipolar", "spitzer2006", "who_anxiety"):
        assert word not in body, word
    assert [s.number for s in r.layout][0] == 1 and r.layout[-1].number == 7


def test_context_answers_personalise_recommendations(retriever):  # noqa: F811
    r = run(retriever, **ctx(**CONTEXT))
    s = sections(r)
    recs = text(s[5]).lower()
    assert "sleep schedule" in recs and "exercise" in recs and "breathing" in recs
    assert "friends or family" in recs
    assert "regular meals" not in recs  # avoid an unrelated default tip
    assert "five to six hours" in text(s[4])
    assert "student" in text(s[4]).lower()


def test_good_context_gives_strengths_not_warnings(retriever):  # noqa: F811
    r = run(retriever, **ctx(**GOOD))
    s = sections(r)
    assert "often or always have emotional support" in text(s[2])
    assert "sleep schedule" not in text(s[5]).lower()
    assert "little physical activity" not in text(s[3])


def test_no_context_means_no_invented_context(retriever):  # noqa: F811
    r = run(retriever)
    body = " ".join(c.text for s in r.layout for c in s.claims).lower()
    for word in ("you said you usually sleep", "high stress", "little emotional support",
                 "student"):
        assert word not in body


def test_all_in_one_personal_context_is_restated_in_sections_without_affecting_safety(retriever):  # noqa: F811
    answers = {
        "assessment_reason": "A recent situation prompted me",
        "perceived_daily_impact": "Studies or work",
        "support_preference": "Someone to talk with",
    }
    r = run(retriever, **ctx(**answers))
    s = sections(r)
    assert "A recent situation prompted me" in text(s[1])
    assert "Studies or work" in text(s[4])
    assert "Someone to talk with" in text(s[5])
    assert "not a model finding" in text(s[1])
    assert "did not assess or verify" in text(s[4])


def test_urgent_context_does_not_add_non_deterministic_or_self_care_advice(retriever):  # noqa: F811
    r = run(retriever, phq9_responses=[1] * 8 + [2], **ctx(support_preference="Someone to talk with"))
    assert r.safety.urgent
    assert "You said this kind of information" not in text(sections(r)[5])


def test_tobacco_and_alcohol_never_appear(retriever):  # noqa: F811
    r = run(retriever, **ctx(**CONTEXT, tobacco_use="Daily", alcohol_frequency="3 or more times a week"))
    body = visible_text(r).lower()
    assert "tobacco" not in body and "alcohol" not in body and "smok" not in body


def test_prefer_not_to_say_context_is_not_mentioned(retriever):  # noqa: F811
    r = run(retriever, **ctx(emotional_support="Prefer not to say", current_status="Prefer not to say"))
    body = visible_text(r).lower()
    assert "prefer not" not in body and "emotional support" not in body


def test_prefer_not_to_say_age_gets_normal_report_plus_adults_note(retriever):  # noqa: F811
    r = run(retriever, age_group="Prefer not to say")
    assert r.status == "complete"
    assert "designed for adults" in text(sections(r)[1])
    other = run(retriever, age_group="25–34")
    assert "designed for adults" not in text(sections(other)[1])


def test_under_18_has_no_layout_and_no_interpretation(retriever):  # noqa: F811
    r = run(retriever, age_group="Under 18", **ctx(**CONTEXT))
    assert r.status == "not_available" and not r.layout and not r.results


def test_urgent_report_has_no_self_care_tips_and_keeps_safety_first(retriever):  # noqa: F811
    items = [1] * 8 + [2]
    r = run(retriever, phq9_responses=items, **ctx(**CONTEXT))
    assert r.safety.urgent
    assert "regular meals" not in text(sections(r)[5])
    md = render_markdown(r)
    assert md.index("## Support") < md.index("## 1. ")


def test_daily_life_never_invents_a_difficulty(retriever):  # noqa: F811
    r = run(retriever, phq9_difficulty=None)
    s4 = text(sections(r)[4]).lower()
    assert "only you can say" in s4
    for word in ("lose your job", "fail", "unable to", "relationship problems", "cannot work"):
        assert word not in s4
    r2 = run(retriever, phq9_difficulty=2)
    assert "very difficult" in text(sections(r2)[4])


def test_difficulty_answer_restated_not_scored(retriever):  # noqa: F811
    r = run(retriever, phq9_difficulty=3)
    assert "extremely difficult" in text(sections(r)[4])


def test_every_cited_source_is_a_reference_and_markdown_is_seven_sections(retriever):  # noqa: F811
    r = run(retriever, **ctx(**CONTEXT))
    cited = {x for s in r.layout for c in s.claims for x in c.sources}
    assert cited <= {x.id for x in r.references}
    md = render_markdown(r)
    heads = re.findall(r"(?m)^## (\d)\. ", md)
    assert heads == [str(n) for n in range(1, 8)]
    assert md.index("**References**") > md.index("## 7. ")


def test_layout_has_no_causal_language(retriever):  # noqa: F811
    r = run(retriever, **ctx(**CONTEXT))
    body = " ".join(c.text for s in r.layout for c in s.claims).lower()
    for phrase in ("because of", "caused by", "is causing", "leads to", "as a result of",
                   "you have depression", "you have anxiety", "you are depressed"):
        assert phrase not in body


def test_local_report_summarizes_item_themes_without_repeating_question_labels(retriever):  # noqa: F811
    report = run(retriever, phq9_responses=[1, 1, 1, 0, 0, 0, 0, 0, 0],
                 gad7_responses=[1, 1, 0, 0, 0, 0, 0])
    area_text = text(sections(report)[3]).lower()
    assert "mood or interest" in area_text
    assert "worry or feeling on edge" in area_text
    assert "little interest or pleasure" not in area_text
    assert "uncontrollable worry" not in area_text


def test_local_recommendations_match_endorsed_areas_and_respect_reported_strengths(retriever):  # noqa: F811
    report = run(retriever, phq9_responses=[1, 0, 1, 0, 0, 0, 0, 0, 0],
                 **ctx(**GOOD))
    recs = text(sections(report)[5]).lower()
    assert "enjoyable activity" in recs
    assert "sleep schedule" not in recs  # current context reports good sleep
    assert "regular meals" not in recs
