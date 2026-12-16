"""Phase A5 synthetic coverage across modes, bands, safety, and report safeguards.

All inputs in this file are fabricated test answers. Nothing here is clinical data.
"""
import pytest

from test_generation import FakeLLM, LLMError, retriever  # noqa: F401
from test_public import run, visible_text


PHQ_BANDS = [
    (0, "Minimal"), (4, "Minimal"), (5, "Mild"), (9, "Mild"),
    (10, "Moderate"), (14, "Moderate"), (15, "Moderately severe"),
    (19, "Moderately severe"), (20, "Severe"), (27, "Severe"),
]
GAD_BANDS = [
    (0, "Minimal"), (4, "Minimal"), (5, "Mild"), (9, "Mild"),
    (10, "Moderate"), (14, "Moderate"), (15, "Severe"), (21, "Severe"),
]


def _responses(total: int, count: int) -> list[int]:
    """Spread a valid total over item responses without exceeding the item maximum."""
    values = []
    for _ in range(count):
        value = min(total, 3)
        values.append(value)
        total -= value
    assert total == 0
    return values


@pytest.mark.parametrize("mode", ["individual_depression", "all_in_one"])
@pytest.mark.parametrize("total, expected", PHQ_BANDS)
def test_phq_band_edges_remain_consistent_in_both_report_modes(
        retriever, mode, total, expected):  # noqa: F811
    report = run(
        retriever,
        report_mode=mode,
        age_group="Prefer not to say",
        phq9_responses=_responses(total, 9),
        gad7_responses=[0] * 7,
        bipolar_category=None if mode == "individual_depression" else "No Bipolar Indication",
        context_answers={},
    )
    assert report.results[0].band.lower() == expected.lower()
    assert len(report.layout) == 7
    assert not any(char.isdigit() for char in visible_text(report))


@pytest.mark.parametrize("total, expected", GAD_BANDS)
def test_gad_band_edges_remain_consistent_in_all_in_one(retriever, total, expected):  # noqa: F811
    report = run(
        retriever,
        report_mode="all_in_one",
        phq9_responses=[0] * 9,
        gad7_responses=_responses(total, 7),
        bipolar_category="No Bipolar Indication",
        context_answers={},
    )
    assert report.results[1].band.lower() == expected.lower()
    assert len(report.layout) == 7
    assert not any(char.isdigit() for char in visible_text(report))


@pytest.mark.parametrize("mode", ["individual_depression", "all_in_one"])
def test_missing_context_still_produces_a_cited_score_free_report(retriever, mode):  # noqa: F811
    report = run(
        retriever,
        report_mode=mode,
        age_group="25–34",
        context_answers={},
        bipolar_category=None if mode == "individual_depression" else "No Bipolar Indication",
    )
    assert report.status == "complete"
    assert len(report.layout) == 7
    assert not any(char.isdigit() for char in visible_text(report))
    reference_ids = {reference.id for reference in report.references}
    claims = [claim for result in report.results for claim in result.explanation]
    claims += list(report.patterns) + list(report.next_steps)
    claims += [claim for section in report.layout for claim in section.claims]
    claims += [claim for section in report.narrative for claim in section.claims]
    assert all(set(claim.sources) <= reference_ids for claim in claims)


def test_low_total_item_nine_flag_survives_llm_failure(retriever):  # noqa: F811
    report = run(
        retriever,
        FakeLLM(replies=[LLMError("synthetic generation failure")]),
        report_mode="all_in_one",
        phq9_responses=[0] * 8 + [1],
        gad7_responses=[0] * 7,
        bipolar_category="No Bipolar Indication",
        context_answers={},
    )
    assert report.safety.urgent
    assert report.safety.helplines
    assert not any(char.isdigit() for char in visible_text(report))


def test_high_total_without_item_nine_does_not_raise_urgent_flag(retriever):  # noqa: F811
    report = run(
        retriever,
        report_mode="all_in_one",
        phq9_responses=[3] * 8 + [0],
        gad7_responses=[0] * 7,
        bipolar_category="No Bipolar Indication",
        context_answers={},
    )
    assert report.results[0].band == "severe"
    assert report.safety.urgent is False


@pytest.mark.parametrize("mode", ["individual_depression", "all_in_one"])
def test_under_eighteen_is_support_only_even_without_context(retriever, mode):  # noqa: F811
    report = run(
        retriever,
        report_mode=mode,
        age_group="Under 18",
        context_answers={},
        bipolar_category=None if mode == "individual_depression" else "No Bipolar Indication",
    )
    assert report.status == "not_available"
    assert report.safety.helplines
    assert report.results == []
    assert report.narrative == []
    assert report.references == []
