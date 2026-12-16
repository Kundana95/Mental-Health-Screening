"""Focused regression tests for the integrated seven-section narrative path."""
import json

import pytest

from mh_report.generation.full_report import (
    FullNarrativeError,
    SECTION_TITLES,
    generate_full_report,
    validate_claim_consistency,
)
from mh_report.knowledge.retrieval import RetrievalResult


class EmptyRetriever:
    def search(self, query, **kwargs):
        return RetrievalResult(query=query, mode="bm25", passages=[])


class FakeLLM:
    external = False

    def __init__(self, claim=None):
        self.claim = claim
        self.prompts = []
        self.systems = []

    def generate_json(self, system, prompt):
        self.prompts.append(prompt)
        self.systems.append(system)
        return json.dumps({"sections": [
            {"title": title, "claims": [self.claim] if index == 0 and self.claim else []}
            for index, title in enumerate(SECTION_TITLES)
        ]})


def test_rejects_severity_assigned_to_the_wrong_questionnaire():
    facts = {"questionnaire_results": [
        {"area": "depression-related", "interpretation": "Moderate"},
        {"area": "anxiety-related", "interpretation": "Mild"},
    ]}
    with pytest.raises(ValueError, match="severity conflicts"):
        validate_claim_consistency(
            "Your depression screening is severe.", facts, "all_in_one")
    with pytest.raises(ValueError, match="severity conflicts"):
        validate_claim_consistency(
            "Your screening is severe.", facts, "all_in_one")


@pytest.mark.parametrize("claim,facts,module", [
    ({"text": "You may be depressed.", "context_fields": ["reason"]},
     {}, "individual_depression"),
    ({"text": "The screening suggests depression.", "assessment_result": True},
     {"questionnaire_results": []}, "individual_depression"),
    ({"text": "The Bipolar Type 2 category is indicated.", "assessment_result": True},
     {"fixed_model_category": "Bipolar Type 1"}, "bipolar"),
    ({"text": "This suggests you have bipolar disorder.", "assessment_result": True},
     {"fixed_model_category": "Bipolar Type 1"}, "bipolar"),
])
def test_invalid_or_conflicting_narrative_is_rejected_and_marked_as_attempted(
        claim, facts, module):
    llm = FakeLLM(claim)
    with pytest.raises(FullNarrativeError) as error:
        generate_full_report(
            module=module, assessment_facts=facts,
            context_answers={"reason": "I am exploring this tool"},
            retriever=EmptyRetriever(), llm=llm,
        )
    assert error.value.request_attempted is True
    assert len(llm.prompts) == 1


def test_all_sections_abstaining_returns_local_mode_without_generated_claims():
    result = generate_full_report(
        module="individual_depression",
        assessment_facts={"questionnaire_results": []},
        context_answers={},
        retriever=EmptyRetriever(),
        llm=FakeLLM(),
    )
    assert len(result["sections"]) == 7
    assert all(section["status"] == "not_enough_information"
               for section in result["sections"])
    assert result["generation_mode"] == "local_only"
    assert result["external_request_attempted"] is True
    assert result["references"] == []


def test_prompt_requires_synthesis_and_verifier_rejects_verbatim_context_echo():
    context = {"reason": "I am exploring this tool"}
    llm = FakeLLM({
        "text": "You said I am exploring this tool.",
        "context_fields": ["reason"],
    })
    with pytest.raises(FullNarrativeError):
        generate_full_report(
            module="bipolar", assessment_facts={"fixed_model_category": "Bipolar Type 1"},
            context_answers=context, retriever=EmptyRetriever(), llm=llm,
        )
    assert "Do not repeat supplied answer choices" in llm.systems[0]
