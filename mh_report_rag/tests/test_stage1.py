import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from mh_report import generate_report
from mh_report.instruments import GAD7, PHQ9

SAMPLES = Path(__file__).parent.parent / "samples"


def items(total: int, count: int) -> list[int]:
    """Spread a total across `count` answers of 0-3, filling from the start."""
    return [max(0, min(3, total - 3 * i)) for i in range(count)]


def make(**extra) -> dict:
    return {"assessment_id": "t", "age": 21, **extra}


def text_of(report) -> str:
    return report.model_dump_json().lower()


# ---------- scoring: every possible total ----------

PHQ_BANDS = (["minimal"] * 5 + ["mild"] * 5 + ["moderate"] * 5
             + ["moderately severe"] * 5 + ["severe"] * 8)
GAD_BANDS = ["minimal"] * 5 + ["mild"] * 5 + ["moderate"] * 5 + ["severe"] * 7


@pytest.mark.parametrize("total", range(28))
def test_phq9_every_total(total):
    result = generate_report(make(phq9={"items": items(total, 9)})).results[0]
    assert (result.score, result.band) == (total, PHQ_BANDS[total])
    assert result.at_or_above_follow_up_cutoff == (total >= 10)


@pytest.mark.parametrize("total", range(22))
def test_gad7_every_total(total):
    result = generate_report(make(gad7={"items": items(total, 7)})).results[0]
    assert (result.score, result.band) == (total, GAD_BANDS[total])
    assert result.at_or_above_follow_up_cutoff == (total >= 10)


@pytest.mark.parametrize("instrument,bad", [(PHQ9, -1), (PHQ9, 28), (GAD7, 22)])
def test_out_of_range_score_rejected(instrument, bad):
    with pytest.raises(ValueError):
        instrument.band(bad)


# ---------- input validation ----------

@pytest.mark.parametrize("phq9", [
    {"items": [0] * 8},
    {"items": [0] * 10},
    {"items": [0] * 8 + [4]},
    {"items": [0] * 8 + [-1]},
    {"items": [0] * 8 + ["1"]},
    {"items": [0] * 8 + [True]},
])
def test_bad_answers_rejected(phq9):
    with pytest.raises(ValidationError):
        generate_report(make(phq9=phq9))


def test_misspelled_field_rejected():
    with pytest.raises(ValidationError):
        generate_report(make(phq_9={"items": [0] * 9}))


# ---------- safety ----------

@pytest.mark.parametrize("answer", [0, 1, 2, 3])
@pytest.mark.parametrize("others", [0, 3])
def test_item9_decides_urgency_whatever_the_total(answer, others):
    report = generate_report(make(phq9={"items": [others] * 8 + [answer]}))
    assert report.safety.urgent == (answer > 0)
    assert any("14416" in h.number for h in report.safety.helplines)


def test_urgent_with_low_total_never_says_wait_and_see():
    report = generate_report(make(phq9={"items": [0] * 8 + [1]}))
    steps = " ".join(c.text for c in report.next_steps)
    assert "soon" in steps and "continue" not in steps


def test_under_18_gets_no_interpretation_but_keeps_safety():
    report = generate_report({"assessment_id": "t", "age": 17,
                              "phq9": {"items": [0] * 8 + [2]}})
    assert report.status == "not_available"
    assert report.results == [] and report.next_steps == []
    assert report.safety.urgent


# ---------- excluded and experimental models ----------

@pytest.mark.parametrize("module", [
    "depression_type", "schizophrenia_text", "eeg_schizophrenia", "new_model"])
def test_excluded_modules_leave_no_trace(module):
    base = make(phq9={"items": items(7, 9)})
    with_model = {**base, "experimental": [
        {"module": module, "version": "1", "label": "SECRET-LABEL"}]}
    assert generate_report(with_model) == generate_report(base)


@pytest.mark.parametrize("label", ["Bipolar Type 1", "Bipolar Type 2"])
def test_bipolar_type_is_never_shown(label):
    report = generate_report(make(experimental=[
        {"module": "bipolar_rf", "version": "1", "label": label}]))
    assert len(report.experimental) == 1
    assert "type 1" not in text_of(report) and "type 2" not in text_of(report)


def test_unknown_bipolar_label_is_dropped():
    report = generate_report(make(experimental=[
        {"module": "bipolar_rf", "version": "1", "label": "maybe"}]))
    assert report.experimental == []
    assert report.status == "not_available"


# ---------- personalization and citations ----------

def test_one_changed_answer_changes_only_that_questionnaire():
    a = make(phq9={"items": [2, 1, 3, 2, 0, 1, 2, 1, 0]},
             gad7={"items": [2, 2, 1, 2, 2, 1, 0]})
    b = {**a, "gad7": {"items": [2, 2, 1, 2, 2, 1, 1]}}
    first, second = generate_report(a), generate_report(b)
    assert first.results[0] == second.results[0]
    assert first.results[1] != second.results[1]


def test_restlessness_pattern_needs_both_answers():
    def patterns(phq_item8, gad_item5):
        phq = [0] * 7 + [phq_item8, 0]
        gad = [0] * 4 + [gad_item5, 0, 0]
        return generate_report(make(phq9={"items": phq},
                                    gad7={"items": gad})).patterns
    assert patterns(1, 1)
    assert not patterns(1, 0) and not patterns(0, 1)


def test_missing_questionnaire_is_not_mentioned_in_results():
    report = generate_report(make(gad7={"items": [1] * 7}))
    assert [r.instrument for r in report.results] == ["GAD-7"]
    assert [r.id for r in report.references] == ["spitzer2006"]


@pytest.mark.parametrize("path", sorted((SAMPLES / "inputs").glob("*.json")),
                         ids=lambda p: p.stem)
def test_samples_are_current_and_citations_resolve(path):
    report = generate_report(json.loads(path.read_text(encoding="utf-8")))
    saved = json.loads((SAMPLES / "outputs" / path.name).read_text(encoding="utf-8"))
    assert report.model_dump() == saved
    claims = [c for r in report.results for c in r.explanation]
    claims += report.patterns + report.next_steps
    assert {s for c in claims for s in c.sources} == {r.id for r in report.references}
