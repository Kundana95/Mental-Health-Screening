"""Phase A4: provenance, citation support, and retrieval abstention."""
import random
import re
from datetime import date

import pytest
from pydantic import ValidationError

from mh_report.generation import pipeline
from mh_report.generation.slots import SlotSpec, plan_slots
from mh_report.knowledge.audit import audit_table, cited_by_report, problems
from mh_report.knowledge.register import KNOWLEDGE_DIR, SourceRecord, load_register
from mh_report.provenance import FIXED_SUPPORT, support_for
from mh_report.public import _public_reference
from test_generation import FakeLLM, retriever  # noqa: F401 (fixture)
from test_knowledge import record as make_record
from test_public import AGE_GROUPS, run

REG = load_register()
CHECKED = dict(verification="checked", verified_on="2026-12-13",
               verification_method="AI-assisted reading", verification_notes="found")


def note_text(source_id: str) -> str:
    return (KNOWLEDGE_DIR / REG[source_id].note).read_text(encoding="utf-8").lower()


# ---------- metadata ----------

def test_every_checked_source_says_when_how_and_what():
    for r in REG.values():
        if r.verification != "not_checked":
            assert r.verified_on and r.verification_method and r.verification_notes, r.id


@pytest.mark.parametrize("changes", [
    {"verification": "checked"},                                   # no date, method, notes
    {**CHECKED, "verified_on": "yesterday"},                        # invalid date
    {**CHECKED, "verification": "verified"},                        # unknown status
    {**CHECKED, "verification_notes": ""},
    {**CHECKED, "authors": "Authors not recorded"},                 # cannot be fully checked
])
def test_invalid_verification_metadata_is_rejected(changes):
    with pytest.raises((ValidationError, ValueError)):
        make_record(**changes)


def test_partly_checked_may_have_unknown_authors():
    make_record(**{**CHECKED, "verification": "partly_checked", "authors": "Authors not recorded"})


def test_unchecked_is_the_default_so_nothing_is_verified_by_accident():
    assert make_record().verification == "not_checked"


# ---------- what the report is allowed to rest on ----------

def test_everything_the_report_cites_has_indexed_text_and_is_at_least_partly_checked():
    from mh_report.knowledge.build import build
    chunks, _ = build(write=False)
    indexed = {c.source_id for c in chunks}
    for source_id in cited_by_report():
        assert source_id in REG, source_id
        assert source_id in indexed, f"{source_id} has no indexed text"
        assert REG[source_id].verification != "not_checked", source_id


def test_sources_behind_fixed_sentences_are_fully_checked():
    for entry in FIXED_SUPPORT:
        for s in entry.sources:
            assert REG[s].fully_checked, f"{s} backs a fixed sentence but is not checked"


def test_every_fixed_sentence_phrase_is_in_its_source_note():
    for entry in FIXED_SUPPORT:
        notes = " ".join(note_text(s) for s in entry.sources)
        for phrase in entry.phrases:
            assert phrase in notes, (entry.prefix, phrase)


def test_unsupported_phrase_would_be_caught():
    assert "cures depression" not in note_text("nimh_caring")
    assert support_for("Take this pill to cure depression") is None


def test_every_cited_fixed_sentence_in_generated_reports_is_listed_and_cites_an_allowed_source(
        retriever):  # noqa: F811
    rng = random.Random(3)
    checked = 0
    for case in range(60):
        mode = "individual_depression" if case % 2 else "all_in_one"
        r = run(retriever, report_mode=mode,
                bipolar_category=None if case % 2 else "No Bipolar Indication",
                age_group=rng.choice(AGE_GROUPS[1:]),
                phq9_responses=[rng.choice([0, 1, 2, 3]) for _ in range(9)],
                gad7_responses=[rng.choice([0, 1, 2, 3]) for _ in range(7)],
                context_answers=dict(sleep_quality="Poor", stress_level="High",
                                     physical_activity="Never", emotional_support="Rarely"))
        claims = ([c for x in r.results for c in x.explanation] + r.next_steps
                  + [c for s in r.layout for c in s.claims])
        for c in claims:
            if not c.sources:
                continue
            entry = support_for(c.text)
            assert entry, f"cited sentence with no support entry: {c.text[:60]}"
            assert set(c.sources) <= set(entry.sources), (c.text[:60], c.sources)
            checked += 1
    assert checked > 200


def test_depression_report_never_cites_the_anxiety_paper(retriever):  # noqa: F811
    r = run(retriever, report_mode="individual_depression", bipolar_category=None)
    assert "spitzer2006" not in {x.id for x in r.references}


# ---------- how sources are labelled for users ----------

def test_partly_checked_source_is_flagged_in_public_reference():
    flagged = _public_reference("who_anxiety").limitations
    assert "not been fully checked" in flagged
    assert "not been fully checked" not in _public_reference("kroenke2001").limitations


def test_public_references_have_no_digits_for_every_citable_source():
    for s in cited_by_report():
        assert not re.search(r"\d", _public_reference(s).limitations), s


def test_section_seven_says_the_evidence_is_project_summaries(retriever):  # noqa: F811
    r = run(retriever)
    text = " ".join(c.text for c in r.layout[-1].claims)
    assert "summaries" in text and "checked against the original" in text


def test_llm_evidence_is_labelled_as_a_project_summary(retriever):  # noqa: F811
    r = run(retriever, FakeLLM())
    assert r.narrative
    for section in r.narrative:
        assert {e.content_type for e in section.evidence} == {"project_summary"}


# ---------- audit ----------

def test_audit_flags_the_known_problems():
    rec = make_record(use="download", file="x.pdf", note="", authors="Authors not recorded",
                      published="")
    found = problems(rec, chunk_count=0, today=date(2026, 12, 13))
    assert "no indexed text" in found and "not checked" in found
    assert "authors not recorded" in found and "no date" in found
    stale = make_record(review_by="2020-01-01")
    assert "review overdue" in problems(stale, 1, today=date(2026, 12, 13))
    ok = make_record(**CHECKED)
    assert problems(ok, 1, today=date(2026, 1, 1)) == []


def test_audit_file_is_up_to_date():
    assert (KNOWLEDGE_DIR / "EVIDENCE_AUDIT.md").read_text(encoding="utf-8") == audit_table(), (
        "run: python -m mh_report.knowledge audit")


# ---------- retrieval abstention ----------

def search(retriever, query, ids, **kw):  # noqa: F811
    return retriever.search(query, top_k=3, mode="bm25", source_ids=ids,
                            min_matched_terms=3, min_term_fraction=0.3, **kw).passages


def test_unrelated_queries_return_nothing_with_the_gate(retriever):  # noqa: F811
    for query in ("how do I bake a chocolate cake", "football world cup results",
                  "accuracy of football predictions", "what the weather is like"):
        assert not search(retriever, query, ["kroenke2001", "levis2019"]), query


def test_a_single_shared_generic_word_is_not_enough(retriever):  # noqa: F811
    ungated = retriever.search("diagnosis of my car engine", top_k=3, mode="bm25",
                               source_ids=["nimh_bipolar"]).passages
    assert ungated            # without the gate a weak passage does come back
    assert not search(retriever, "diagnosis of my car engine", ["nimh_bipolar"])


def test_every_real_slot_still_finds_its_evidence_with_the_gate(retriever):  # noqa: F811
    from mh_report import generate_report
    report = generate_report({
        "assessment_id": "t", "age_group": "25–34",
        "phq9": {"items": [1] * 8 + [0]}, "gad7": {"items": [1] * 7},
        "experimental": [{"module": "bipolar_rf", "version": "v", "label": "Bipolar Type 1"}]})
    slots = plan_slots(report, "all_in_one")
    assert {s.id for s in slots} == {"phq9_accuracy", "gad7_accuracy",
                                     "support_and_self_care", "bipolar_context"}
    for s in slots:
        found = retriever.search(s.query, top_k=s.top_k, mode="bm25",
                                 source_ids=list(s.source_ids), max_per_source=2,
                                 min_matched_terms=s.min_terms,
                                 min_term_fraction=s.min_term_fraction).passages
        assert found, s.id
        assert {p.source_id for p in found} <= set(s.source_ids)


def test_gate_is_off_by_default_so_existing_callers_are_unchanged(retriever):  # noqa: F811
    assert retriever.search("diagnosis", top_k=3, mode="bm25").passages


def test_a_slot_with_only_weak_matches_says_insufficient_evidence(retriever, monkeypatch):  # noqa: F811
    weak = SlotSpec(id="phq9_accuracy", heading="h", purpose="p", band="moderate",
                    query="diagnosis of my car engine", source_ids=("nimh_bipolar",),
                    facts="band: moderate")
    monkeypatch.setattr(pipeline, "plan_slots", lambda report, mode: [weak])
    llm = FakeLLM()
    out = pipeline.generate_enhanced_report(
        {"assessment_id": "t", "age_group": "25–34", "data_origin": "synthetic",
         "phq9": {"items": [1] * 9}}, retriever, llm, mode="bm25")
    section = out.narrative[0]
    assert section.status == "insufficient" and not section.evidence
    assert all(not c.sources for c in section.claims)
    assert out.generation.slots[0].status == "no_evidence"
    assert not llm.prompts, "the model must not be asked when there is no evidence"
    assert out.public().status == "complete"


def test_empty_evidence_never_breaks_the_seven_sections(retriever, monkeypatch):  # noqa: F811
    monkeypatch.setattr(pipeline, "plan_slots", lambda report, mode: [])
    from mh_report.service import generate_public_report
    from test_public import payload
    r = generate_public_report(payload(), retriever, FakeLLM(), retrieval_mode="bm25")
    assert [s.number for s in r.layout] == list(range(1, 8)) and not r.narrative


def test_gad7_evidence_is_never_applied_to_the_academic_anxiety_questionnaire(retriever):  # noqa: F811
    for source_id in cited_by_report():
        assert "academic" not in note_text(source_id), source_id
    r = run(retriever, FakeLLM())
    body = " ".join(c.text for s in r.layout for c in s.claims).lower()
    assert "academic anxiety" not in body
    assert not any("academic" in s.slot for s in r.narrative)
