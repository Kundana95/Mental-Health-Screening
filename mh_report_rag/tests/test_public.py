"""A1 and A2: score-free public reports, the unified input contract, age and parity.

Every check here is about what a USER could see. Internal objects keep totals.
"""
import json
import random
import re

import pytest
from pydantic import ValidationError

from mh_report import generate_report
from mh_report.adapter import (CanonicalMismatch, ContextAnswers, UnifiedInput)
from mh_report.generation import LLMError, generate_enhanced_report, render_markdown
from mh_report.generation.slots import plan_slots
from mh_report.instruments import GAD7, PHQ9
from mh_report.knowledge.register import load_register
from mh_report.public import PublicReport, find_numbers
from mh_report.schemas import Assessment
from mh_report.service import generate_public_report

from test_generation import FakeLLM, parse_prompt, retriever  # noqa: F401 (fixture)

AGE_GROUPS = ["Under 18", "18–24", "25–34", "35–44", "45 and above",
              "Prefer not to say"]


def payload(**changes):
    base = {"report_mode": "all_in_one", "data_origin": "synthetic",
            "age_group": "18–24", "assessment_id": "ID-SECRET-9001",
            "phq9_responses": [2, 1, 3, 2, 0, 1, 2, 1, 0],
            "gad7_responses": [2, 2, 1, 2, 2, 1, 0],
            "bipolar_category": "No Bipolar Indication"}
    return {**base, **changes}


def run(retriever, llm=None, **changes):
    return generate_public_report(payload(**changes), retriever, llm, retrieval_mode="bm25")


def visible_text(report: PublicReport) -> str:
    """Everything a user could read, minus the places digits are allowed."""
    data = report.model_dump()
    for key in ("safety",):
        data.pop(key)
    for ref in data["references"]:
        for field in ("id", "url", "year", "title", "authors"):
            ref.pop(field)
    for section in data["layout"]:
        section.pop("number")      # the display position, not a result
    for section in data["narrative"]:
        for field in ("slot",):
            section.pop(field)
        for ev in section["evidence"]:
            for field in ("source_id", "published", "title"):
                ev.pop(field)
        section["evidence_note"] = re.sub(r"\b(?:19|20)\d\d\b", "", section["evidence_note"])
    for claims in [r["explanation"] for r in data["results"]] + [data["patterns"], data["next_steps"],
                   [c for s in data["narrative"] for c in s["claims"]],
                   [c for s in data["layout"] for c in s["claims"]]]:
        for c in claims:
            c.pop("sources")
    return re.sub(r"\b(?:PHQ|GAD)[- ]?\d\b", "", json.dumps(data, ensure_ascii=False), flags=re.I)


# ---------- no raw numbers, anywhere a user can look ----------

def test_synthetic_matrix_has_no_digits_in_any_user_visible_output(retriever):  # noqa: F811
    rng = random.Random(7)
    seen_bands = set()
    for case in range(200):
        phq = [rng.choice([0, 0, 1, 2, 3]) for _ in range(9)]
        if case % 3:
            phq[8] = 0 if case % 2 else rng.choice([0, 1])
        gad = [rng.choice([0, 1, 2, 3]) for _ in range(7)]
        mode = "individual_depression" if case % 2 else "all_in_one"
        extra = {"bipolar_category": rng.choice(["Bipolar Type 1", "Bipolar Type 2",
                                                 "No Bipolar Indication", None])
                 if mode == "all_in_one" else None}
        llm = [None, FakeLLM(), FakeLLM(replies=[LLMError("down")])][case % 3]
        report = run(retriever, llm, report_mode=mode, age_group=rng.choice(AGE_GROUPS),
                     phq9_responses=phq, gad7_responses=gad,
                     phq9_difficulty=rng.choice([None, 0, 1, 2, 3]), **extra)
        seen_bands |= {r.band for r in report.results}
        assert not re.search(r"\d", visible_text(report)), (case, mode)
        md = render_markdown(report)
        body = md.split("## Support")[1].split("**References**")[0]
        body = re.sub(r"(?m)^## \d\. ", "## ", body)
        body = re.sub(r"- [^\n]*: 14416[^\n]*|- [^\n]*: 112", "", body)
        body = re.sub(r"\b(?:PHQ|GAD)-\d\b|\[\w+\d+(?:, \w+\d+)*\]|112|\b(?:19|20)\d\d\b", "", body)
        assert not re.search(r"\d", body), (case, mode, re.search(r".{30}\d.{10}", body))
    assert {"minimal", "mild", "moderate", "moderately severe", "severe"} <= seen_bands


def test_public_model_has_no_field_that_could_hold_a_total(retriever):  # noqa: F811
    keys = set()

    def walk(node):
        if isinstance(node, dict):
            keys.update(node)
            [walk(v) for v in node.values()]
        elif isinstance(node, list):
            [walk(v) for v in node]
    walk(run(retriever, FakeLLM()).model_dump())
    assert not keys & {"score", "max_score", "total", "total_score", "value", "items",
                       "endorsed_items", "at_or_above_follow_up_cutoff"}


def test_the_validator_refuses_a_report_with_a_leaked_number(retriever):  # noqa: F811
    data = run(retriever, FakeLLM()).model_dump()
    for path, edit in [
            (lambda d: d["results"][0]["explanation"][0], "text"),
            (lambda d: d["limitations"], 0),
            (lambda d: d["narrative"][0]["claims"][0], "text"),
            (lambda d: d["results"][0], "band")]:
        broken = json.loads(json.dumps(data))
        target = path(broken)
        target[edit] = "You scored 12 out of 27."
        with pytest.raises(ValidationError, match="numbers in user-facing text"):
            PublicReport.model_validate(broken)
    assert find_numbers({"safety": {"message": "call 112"}}) == []       # allowed place
    assert find_numbers({"overview": [{"text": "12/27"}]})


def test_internal_totals_still_exist_for_the_deterministic_logic(retriever):  # noqa: F811
    enhanced = generate_enhanced_report(
        UnifiedInput.model_validate(payload()).to_assessment(), retriever, None, mode="bm25")
    assert [r.score for r in enhanced.report.results] == [12, 10]
    assert "12" not in render_markdown(enhanced.public()).replace("112", "")


def test_deterministic_fallback_is_also_score_free(retriever):  # noqa: F811
    for llm in (None, FakeLLM(replies=["nonsense", "nonsense"]), FakeLLM(external=True)):
        report = run(retriever, llm, data_origin="real" if llm and llm.external else "synthetic")
        assert report.status == "complete" and report.results
        assert not re.search(r"\d", visible_text(report))


def test_public_register_text_for_every_slot_source_has_no_figures():
    records = load_register()
    for slot in plan_slots(generate_report({"assessment_id": "x", "age": 30,
            "phq9": {"items": [1] * 9}, "gad7": {"items": [1] * 7},
            "experimental": [{"module": "bipolar_rf", "version": "1", "label": "Bipolar Type 1"}]})):
        for source in slot.source_ids:
            assert not re.search(r"\d", records[source].shown_limitations), source


# ---------- individual depression vs all-in-one ----------

def test_individual_depression_never_mentions_anxiety_or_gad7(retriever):  # noqa: F811
    llm = FakeLLM()
    report = run(retriever, llm, report_mode="individual_depression", bipolar_category=None)
    text = (json.dumps(report.model_dump()) + " ".join(llm.prompts)).lower()
    for word in ("anxiety", "anxious", "gad", "generalized", "generalised", "bipolar", "spitzer2006"):
        assert word not in text, word
    assert [r.instrument for r in report.results] == ["PHQ-9"]
    assert {r.id for r in report.references} <= {"kroenke2001", "levis2019", "nimh_caring"}
    # the other questionnaire still informs follow-up and is restated, but not named
    assert any("nervous" in c.text or "worry" in c.text
               for r in report.results for c in r.explanation)


def test_gad7_alone_can_still_trigger_follow_up_in_a_depression_report(retriever):  # noqa: F811
    report = run(retriever, None, report_mode="individual_depression", bipolar_category=None,
                 phq9_responses=[0] * 9, gad7_responses=[3, 3, 3, 3, 3, 3, 3])
    assert not report.results[0].follow_up_suggested
    assert any("talk with a doctor" in c.text for c in report.next_steps)
    assert not any("anxiety" in c.text.lower() for c in report.next_steps)


def test_individual_depression_rejects_other_modules_outputs():
    with pytest.raises(ValidationError):
        UnifiedInput.model_validate(payload(report_mode="individual_depression"))  # bipolar set
    UnifiedInput.model_validate(payload(report_mode="individual_depression",
                                        bipolar_category=None, gad7_responses=None))


def test_all_in_one_shows_both_questionnaires_and_the_bipolar_note(retriever):  # noqa: F811
    report = run(retriever, FakeLLM())
    assert [r.instrument for r in report.results] == ["PHQ-9", "GAD-7"]
    assert report.experimental and report.mode == "all_in_one"
    assert {"phq9_accuracy", "gad7_accuracy"} <= {s.slot for s in report.narrative}
    assert "Bipolar Type" not in json.dumps(report.model_dump())     # raw label never shown


# ---------- safety stays independent ----------

@pytest.mark.parametrize("mode", ["all_in_one", "individual_depression"])
def test_item_nine_safety_is_first_and_unchanged_in_every_mode(retriever, mode):  # noqa: F811
    phq = [0] * 8 + [1]
    report = run(retriever, FakeLLM(), report_mode=mode, phq9_responses=phq,
                 bipolar_category=None if mode == "individual_depression" else "No Bipolar Indication")
    internal = generate_report({"assessment_id": "x", "age": 30, "phq9": {"items": phq}})
    assert report.safety == internal.safety and report.safety.urgent
    assert "support_and_self_care" not in {s.slot for s in report.narrative}
    assert any("support contacts" in c.text for c in report.next_steps)
    text = render_markdown(report)
    assert text.index("Support") < text.index("This report")


def test_the_llm_failing_never_hides_safety(retriever):  # noqa: F811
    report = run(retriever, FakeLLM(replies=[LLMError("down")]), phq9_responses=[0] * 8 + [2])
    assert report.safety.urgent and report.safety.helplines


# ---------- age ----------

def test_under_18_gets_support_guidance_only_and_no_llm_call(retriever):  # noqa: F811
    llm = FakeLLM()
    report = run(retriever, llm, age_group="Under 18")
    assert llm.prompts == [] and report.status == "not_available"
    assert report.results == [] and report.narrative == [] and report.references == []
    assert report.safety.helplines and "adults" in report.overview[0].text


def test_under_18_with_item_nine_still_shows_urgent_support(retriever):  # noqa: F811
    report = run(retriever, None, age_group="Under 18", phq9_responses=[0] * 8 + [1])
    assert report.safety.urgent and report.status == "not_available"


def test_prefer_not_to_say_gets_a_normal_report(retriever):  # noqa: F811
    report = run(retriever, FakeLLM(), age_group="Prefer not to say")
    assert report.status == "complete" and report.results


def test_an_age_group_is_never_turned_into_an_age():
    for group in AGE_GROUPS:
        assessment = UnifiedInput.model_validate(payload(age_group=group)).to_assessment()
        assert assessment.age is None and assessment.age_group == group
    with pytest.raises(ValidationError):
        Assessment(assessment_id="x")                       # neither age nor group
    with pytest.raises(ValidationError):
        Assessment(assessment_id="x", age_group="30s")
    assert generate_report({"assessment_id": "x", "age": 17,
                            "phq9": {"items": [0] * 9}}).status == "not_available"


def test_conflicting_age_answers_are_rejected():
    with pytest.raises(ValidationError):
        UnifiedInput.model_validate(payload(context_answers={"age_group": "25–34"}))


# ---------- canonical results ----------

def test_matching_canonical_results_pass(retriever):  # noqa: F811
    canonical = {"phq9": {"total_score": 12, "severity": "Moderate"},
                 "gad7": {"total_score": 10, "severity": "moderate"}, "question_9": False}
    # the sample answers sum to 12 for PHQ-9 and 10 for GAD-7
    assert run(retriever, None, canonical=canonical).status == "complete"


@pytest.mark.parametrize("canonical", [
    {"phq9": {"total_score": 13, "severity": "Moderate"}},                 # wrong total
    {"phq9": {"total_score": 12, "severity": "Mild"}},                     # wrong band
    {"gad7": {"total_score": 10, "severity": "Severe"}},
    {"question_9": True},                                                  # flag disagrees
])
def test_mismatched_canonical_results_stop_everything(retriever, canonical):  # noqa: F811
    llm = FakeLLM()
    with pytest.raises(CanonicalMismatch):
        run(retriever, llm, canonical=canonical)
    assert llm.prompts == []


def test_every_total_and_band_matches_the_main_apps_definitions(retriever):  # noqa: F811
    """The main app: PHQ-9 0-4/5-9/10-14/15-19/20-27, GAD-7 0-4/5-9/10-14/15-21."""
    phq = {0: "Minimal", 4: "Minimal", 5: "Mild", 9: "Mild", 10: "Moderate", 14: "Moderate",
           15: "Moderately severe", 19: "Moderately severe", 20: "Severe", 27: "Severe"}
    gad = {0: "Minimal", 4: "Minimal", 5: "Mild", 9: "Mild", 10: "Moderate", 14: "Moderate",
           15: "Severe", 21: "Severe"}
    assert {t: PHQ9.band(t).capitalize() for t in phq} == phq
    assert {t: GAD7.band(t).capitalize() for t in gad} == gad


# ---------- input contract and privacy ----------

@pytest.mark.parametrize("changes", [
    {"data_origin": None}, {"report_mode": "everything"}, {"age_group": "30s"},
    {"phq9_responses": [0] * 8}, {"phq9_responses": [0] * 8 + [4]},
    {"phq9_responses": [0] * 8 + [True]}, {"gad7_responses": None},
    {"unknown_field": 1}, {"bipolar_category": "Bipolar Type 3"},
    {"context_answers": {"sleep_quality": "Excellent"}},
])
def test_invalid_input_is_rejected(changes):
    with pytest.raises(ValidationError):
        UnifiedInput.model_validate(payload(**changes))


def test_data_origin_has_no_default():
    data = payload()
    del data["data_origin"]
    with pytest.raises(ValidationError):
        UnifiedInput.model_validate(data)


def test_real_data_never_reaches_an_external_llm(retriever):  # noqa: F811
    external = FakeLLM(external=True)
    report = run(retriever, external, data_origin="real")
    assert external.prompts == [] and report.results and report.narrative == []


def test_prompt_has_no_totals_no_ids_no_age_no_context(retriever):  # noqa: F811
    llm = FakeLLM()
    run(retriever, llm, context_answers={"sleep_quality": "Poor", "alcohol_frequency": "Never"})
    prompt = " ".join(llm.prompts)
    assert "ID-SECRET-9001" not in prompt and "18–24" not in prompt
    for slot, facts in re.findall(r"### SLOT (\S+)\n.*?Facts[^:]*: ([^\n]*)", prompt, re.S):
        assert not re.search(r"\d", re.sub(r"(?:PHQ|GAD)-\d", "", facts)), (slot, facts)
    assert "Poor" not in prompt and "alcohol" not in prompt.lower()


def test_context_keeps_only_approved_fields_and_drops_prefer_not_to_say():
    ctx = ContextAnswers.model_validate({
        "age_group": "18–24", "current_status": "Student", "sleep_quality": "Poor",
        "stress_level": "Prefer not to say" if False else "High", "tobacco_use": "Daily",
        "alcohol_frequency": "Never", "emotional_support": "Prefer not to say"})
    assert ctx.for_report() == {"current_status": "Student", "sleep_quality": "Poor",
                                "stress_level": "High"}
    assert ContextAnswers().for_report() == {}


def test_the_sample_inputs_run(retriever):  # noqa: F811
    from pathlib import Path
    for sample in sorted(Path(__file__).parent.parent.glob("samples/unified/*.json")):
        data = json.loads(sample.read_text(encoding="utf-8"))
        report = generate_public_report(data, retriever, FakeLLM(), retrieval_mode="bm25")
        assert report.safety.helplines, sample.name


def test_a_narrative_that_would_leak_a_figure_is_dropped_not_shown(retriever):  # noqa: F811
    from mh_report.service import public_or_template
    enhanced = generate_enhanced_report(UnifiedInput.model_validate(payload()).to_assessment(),
                                        retriever, FakeLLM(), mode="bm25")
    assert enhanced.narrative
    leaky = enhanced.model_copy(update={"narrative": [
        enhanced.narrative[0].model_copy(update={"evidence_note": "Based on 580 patients."})]})
    with pytest.raises(ValidationError):
        leaky.public()
    safe = public_or_template(leaky)
    assert safe.narrative == [] and safe.results and not re.search(r"\d", visible_text(safe))


@pytest.mark.parametrize("text", ["You scored twelve on this.", "A total of fifteen is severe.",
                                  "Scores above twenty were flagged."])
def test_totals_written_as_words_are_rejected(text):
    from mh_report.generation.verify import check_claim
    slot = plan_slots(generate_report({"assessment_id": "x", "age": 30,
                                       "phq9": {"items": [2] * 9}}))[0]
    assert any("as a word" in p for p in check_claim(text, [text], slot))
    assert not any("as a word" in p for p in check_claim("Symptoms over two weeks matter.",
                                                         ["Symptoms over two weeks"], slot))

