"""Output of Stage 4. The Stage 1 Report is carried unchanged inside it."""
from typing import Literal

from pydantic import model_validator

from ..schemas import Claim, Reference, Report, Strict


class EvidenceUsed(Strict):
    """A passage a claim cites, with what a reader needs to judge it."""
    source_id: str
    chunk_id: str
    title: str
    evidence_type: str
    published: str
    section: str
    content_type: str          # "document" or "project_summary"
    limitations: str


class NarrativeSection(Strict):
    slot: str
    heading: str
    status: Literal["supported", "insufficient"]
    claims: list[Claim]
    evidence: list[EvidenceUsed]
    evidence_note: str         # written by code from source metadata, not by the LLM


class SlotOutcome(Strict):
    slot: str
    status: Literal["written", "no_evidence", "unverified", "not_attempted"]
    detail: str = ""


class GenerationInfo(Strict):
    mode: Literal["llm", "partial", "template"]
    model: str | None = None
    attempts: int = 0
    external_request_attempted: bool = False
    reasons: list[str]
    slots: list[SlotOutcome]


class EnhancedReport(Strict):
    """INTERNAL: contains questionnaire totals. Show users `.public()` only."""
    report_mode: Literal["individual_depression", "all_in_one"] = "all_in_one"
    minor: bool = False                  # age gate applied: no interpretation
    report: Report                       # deterministic: scores, safety, template text
    narrative: list[NarrativeSection]    # the only part an LLM can write
    references: list[Reference]          # sources cited by the narrative
    generation: GenerationInfo

    def public(self, context: dict | None = None, age_group: str | None = None):
        """The user-facing version: no totals, no diagnostics. See public.py."""
        from ..public import to_public
        return to_public(self, context, age_group)

    @model_validator(mode="after")
    def _citations_resolve(self):
        cited = {s for sec in self.narrative for c in sec.claims for s in c.sources}
        if cited != {r.id for r in self.references}:
            raise ValueError("narrative citations do not match its references")
        for sec in self.narrative:
            have = {e.source_id for e in sec.evidence}
            if any(not set(c.sources) <= have for c in sec.claims):
                raise ValueError(f"{sec.slot}: a claim cites a source with no evidence")
            if sec.status == "supported" and not all(c.sources for c in sec.claims):
                raise ValueError(f"{sec.slot}: a supported claim has no citation")
        return self
