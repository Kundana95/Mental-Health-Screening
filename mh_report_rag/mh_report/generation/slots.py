"""Evidence slots: what the narrative may talk about, decided by code.

Each slot names the only sources it may use. The LLM never chooses sources and
retrieval never ranges over the whole knowledge base for a clinical claim.
Slots carry bands and yes/no facts only: no questionnaire totals are ever sent.
"""
from dataclasses import dataclass

from ..schemas import Report

DEPRESSION_ONLY_AVOID = ("anxiety", "anxious", "gad", "generalised", "generalized")


@dataclass(frozen=True)
class SlotSpec:
    id: str
    heading: str
    purpose: str
    query: str
    source_ids: tuple[str, ...]
    facts: str                       # restated to the LLM; may be mentioned, not cited
    band: str | None = None          # the real band, for the verifier
    avoid: tuple[str, ...] = ()      # words this section may not use
    top_k: int = 3
    # Abstention gate (see Retriever.search). A section with no passage that
    # clears it says 'insufficient evidence' instead of using a weak passage.
    min_terms: int = 3
    min_term_fraction: float = 0.3

    @property
    def insufficient_text(self) -> str:
        return ("The research available to this prototype does not include "
                "enough evidence to support a statement here, so none is made.")


def _symptoms(result) -> str:
    items = [f"{e.symptom} ({e.response.lower()})" for e in result.endorsed_items
             if not (result.instrument == "PHQ-9" and e.number == 9)]
    return ", ".join(items) if items else "none"


def plan_slots(report: Report, report_mode: str = "all_in_one") -> list[SlotSpec]:
    """Which explanations this report can carry. Pure function of the report."""
    if report.status != "complete":
        return []
    depression_only = report_mode == "individual_depression"
    avoid = DEPRESSION_ONLY_AVOID if depression_only else ()
    slots = []
    for r in report.results:
        if depression_only and r.instrument != "PHQ-9":
            continue
        sources = ("kroenke2001", "levis2019") if r.instrument == "PHQ-9" else ("spitzer2006",)
        slots.append(SlotSpec(
            id=f"{r.instrument.lower().replace('-', '')}_accuracy",
            heading=f"What your {r.instrument} result means and how far it can be trusted",
            purpose=("Explain in words what the band means and what a screening "
                     "questionnaire can and cannot show. Describe accuracy only in "
                     "words such as 'most' or 'some', never with figures."),
            query=f"{r.instrument} severity bands cut-off sensitivity specificity accuracy",
            source_ids=sources,
            facts=(f"{r.instrument} band: {r.band}; follow-up suggested: "
                   f"{'yes' if r.at_or_above_follow_up_cutoff else 'no'}; "
                   f"reported: {_symptoms(r)}."),
            band=r.band, avoid=avoid))

    # General support advice is skipped when the safety rule fired, so that
    # habit tips never sit next to an urgent notice.
    reported = any(r.endorsed_items for r in report.results)
    if reported and not report.safety.urgent:
        names = {r.instrument for r in report.results}
        sources = (("nimh_caring", "who_anxiety")
                   if "GAD-7" in names and not depression_only else ("nimh_caring",))
        facts = "; ".join(f"reported: {_symptoms(r)}" for r in report.results)
        slots.append(SlotSpec(
            id="support_and_self_care",
            heading="General habits and when to ask for professional help",
            purpose=("Describe general habits and when seeking professional help is "
                     "advisable. No treatment advice."),
            query="habits that support mental health and when to seek professional help",
            source_ids=sources, facts=facts, avoid=avoid))

    if not depression_only and any(n.module == "bipolar_rf" for n in report.experimental):
        slots.append(SlotSpec(
            id="bipolar_context",
            heading="Why mood conditions need a professional assessment",
            purpose=("Explain how bipolar disorder is assessed and why that is hard. "
                     "Do not say what any model found."),
            query="how bipolar disorder is diagnosed and why diagnosis can be difficult",
            source_ids=("nimh_bipolar",),
            facts="An experimental model note appears elsewhere in the report; "
                  "do not restate or interpret it."))
    return slots
