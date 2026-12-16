"""The only report a user should ever see.

The internal Report and EnhancedReport carry questionnaire totals because the
deterministic logic needs them. PublicReport has no field that could hold a
total, and it refuses to be built if a digit appears anywhere a total, a cut-off,
a study percentage or a dataset size could hide. Only helpline numbers, reference
years and reference links may contain digits.
"""
import re
from typing import Literal

from pydantic import model_validator

from .compose import LayoutSection, compose
from .generation.models import EnhancedReport
from .instruments import GAD7, PHQ9
from .policy import PUBLIC_LIMITATIONS
from .report import DISCLAIMER
from .schemas import Claim, ExperimentalNote, Reference, Safety, Strict
from .knowledge.register import load_register
from .sources import SOURCES

ReportMode = Literal["individual_depression", "all_in_one"]
INSTRUMENTS = {"PHQ-9": PHQ9, "GAD-7": GAD7}

LIMITATIONS = [
    "Questionnaires cover only the symptoms they ask about, over the last two "
    "weeks, as you reported them.",
    "A screening result cannot show what is causing symptoms. Physical health, "
    "medicines, substances and life events can all matter.",
    "This report knows nothing about you beyond the answers you gave.",
]

UNDER_18 = ("This prototype is only for adults, so it does not interpret your "
            "answers. If something is troubling you, please talk to a parent, "
            "teacher, school counsellor or another adult you trust, or contact "
            "Tele-MANAS.")


class PublicEvidence(Strict):
    source_id: str
    title: str
    evidence_type: str
    published: str
    content_type: str
    limitations: str


class PublicSection(Strict):
    slot: str
    heading: str
    status: Literal["supported", "insufficient"]
    claims: list[Claim]
    evidence: list[PublicEvidence]
    evidence_note: str


class PublicResult(Strict):
    instrument: str
    heading: str
    band: str
    follow_up_suggested: bool
    explanation: list[Claim]


class NarrativeAudit(Strict):
    section: int
    accepted: int
    rejected: int
    rejection_codes: list[Literal["claim_length", "unknown_context", "missing_assessment",
        "missing_support", "unknown_passage", "repeated_answer", "missing_personal_support",
        "missing_recommendation_evidence", "unrelated_recommendation_evidence",
        "unsupported_causal_link", "declined_next_step", "safety_wording",
        "unsupported_personal_topic",
        "generic_narrative",
        "unsupported_frequency",
        "detached_narrative", "unsupported_impact",
        "evidence_overlap", "format_or_safety", "consistency"]]


class SectionEvidence(Strict):
    section: int
    references: list[Reference]


class PublicReport(Strict):
    mode: ReportMode
    generation_mode: Literal["local_only", "local_with_external_ai_notes",
                             "local_with_external_ai_narrative", "external_gemini_only"] = "local_only"
    external_request_attempted: bool = False
    # Section numbers identify accepted generated claims, never attempted drafts.
    ai_section_numbers: list[int] = []
    ai_evidence_section_numbers: list[int] = []
    narrative_provider: Literal["gemini", "openai", "groq", "external_ai"] | None = None
    combined_narrative: bool = False
    narrative_audit: list[NarrativeAudit] = []
    section_evidence: list[SectionEvidence] = []
    external_fallback_reason: Literal["not_configured", "provider_http_error", "provider_unavailable",
                                     "provider_incomplete", "provider_refusal", "provider_empty",
                                     "provider_error", "validation_failed", "setup_failed",
                                     "no_accepted_narrative"] | None = None
    status: Literal["complete", "not_available"]
    safety: Safety
    overview: list[Claim]
    results: list[PublicResult]
    experimental: list[ExperimentalNote]
    narrative: list[PublicSection]
    layout: list[LayoutSection] = []
    patterns: list[Claim]
    next_steps: list[Claim]
    limitations: list[str]
    references: list[Reference]
    disclaimer: str

    @model_validator(mode="after")
    def _checks(self):
        if (len(set(self.ai_section_numbers)) != len(self.ai_section_numbers)
                or any(number < 1 or number > 7 for number in self.ai_section_numbers)
                or not set(self.ai_evidence_section_numbers).issubset(self.ai_section_numbers)):
            raise ValueError("invalid generated section provenance")
        claims = ([c for r in self.results for c in r.explanation] + self.patterns
                  + self.next_steps + [c for s in self.narrative for c in s.claims]
                  + [c for s in self.layout for c in s.claims])
        cited = {s for c in claims for s in c.sources}
        if cited != {r.id for r in self.references}:
            raise ValueError("citations do not match references")
        leaks = find_numbers(self.model_dump())
        if leaks:
            raise ValueError("numbers in user-facing text: " + "; ".join(leaks[:5]))
        return self


# ---------- the score-free check ----------

_NAMES = re.compile(r"\b(?:PHQ|GAD)[- ]?\d\b", re.I)
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_EXEMPT_LAST = {"slot", "id", "url", "year", "title", "authors", "source_id",
                "published", "sources"}


def find_numbers(data) -> list[str]:
    """Paths of text fields containing digits, other than the allowed places."""
    hits: list[str] = []

    def walk(node, path):
        keys = [p for p in path if isinstance(p, str)]
        if isinstance(node, dict):
            for k, v in node.items():
                walk(v, path + [k])
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, path + [i])
        elif isinstance(node, str):
            if not keys or keys[0] == "safety" and keys[1:2] in (["message"], ["helplines"]):
                return
            if keys[-1] in _EXEMPT_LAST:
                return
            text = _NAMES.sub(" ", node)
            if keys[-1] == "evidence_note":
                text = _YEAR.sub(" ", text)
            if re.search(r"\d", text):
                hits.append(f"{'.'.join(map(str, path))}: {node[:60]!r}")

    walk(data, [])
    return hits


# ---------- building it from the internal report ----------

def _interpretation(r, measures: str) -> list[Claim]:
    inst = INSTRUMENTS[r.instrument]
    claims = [Claim(
        text=f"Your responses suggest a {r.band} level of {measures} over the past two "
             f"weeks. This is a screening result, not a diagnosis.",
        sources=[inst.source_id])]
    claims += [c for c in r.explanation[1:] if not c.sources]    # restated answers
    if r.at_or_above_follow_up_cutoff:
        text = ("Your responses are in the range where a conversation with a doctor or "
                "mental health professional is usually suggested. Questionnaires like "
                "this one pick up most people who have the condition, but not everyone, "
                "and they also flag some people who do not, so this result cannot tell "
                "you what is happening for you personally.")
    else:
        text = ("Your responses are below the range where a follow-up conversation is "
                "usually suggested. Questionnaires like this one can still miss people "
                "who are struggling, so if something is worrying you it is fine to ask "
                "for support whatever the result.")
    claims.append(Claim(text=text, sources=[inst.source_id]))
    return claims


def _next_steps(e: EnhancedReport) -> list[Claim]:
    r = e.report
    depression_only = e.report_mode == "individual_depression"
    steps = []
    if r.safety.urgent:
        steps += [c for c in r.next_steps[:2]]      # fixed Stage 1 wording
    above = [x for x in r.results if x.at_or_above_follow_up_cutoff]
    if above:
        steps.append(Claim(
            text="Arrange to talk with a doctor, psychologist or counsellor about your "
                 "answers. You can take this report with you.", sources=["nimh_caring"]))
    elif not r.safety.urgent and any(x.endorsed_items for x in r.results):
        steps.append(Claim(
            text="If the problems you reported continue, get worse or affect your "
                 "studies, work or relationships, talk with a doctor or counsellor. "
                 "You do not need a high result to ask for help."))
    steps += [c for c in r.next_steps if c.text.startswith("If you see a professional")]
    if not steps:
        steps.append(Claim(
            text="No specific follow-up is suggested by these answers. Seek support at "
                 "any time if something is worrying you."))
    return steps


def to_public(e: EnhancedReport, context: dict | None = None,
              age_group: str | None = None) -> PublicReport:
    r = e.report
    depression_only = e.report_mode == "individual_depression"
    if e.minor:
        return _build(e, status="not_available", overview=[Claim(text=UNDER_18)],
                      results=[], notes=[], patterns=[], steps=[], limitations=[])
    if r.status != "complete":
        return _build(e, status="not_available", overview=list(r.overview), results=[],
                      notes=[], patterns=[], steps=[], limitations=[])

    results = []
    for x in r.results:
        if depression_only and x.instrument != "PHQ-9":
            continue
        measures = INSTRUMENTS[x.instrument].measures
        claims = _interpretation(x, measures)
        if depression_only:   # other reported experiences are folded in, not shown separately
            extra = [s.symptom for y in r.results if y.instrument == "GAD-7"
                     for s in y.endorsed_items]
            if extra:
                claims.insert(-1, Claim(text="You also reported some other difficult "
                                        f"experiences: {', '.join(extra)}. These are worth "
                                        "mentioning to a professional too."))
        results.append(PublicResult(
            instrument=x.instrument,
            heading="Depression screening" if depression_only else f"{x.instrument} screening",
            band=x.band, follow_up_suggested=x.at_or_above_follow_up_cutoff,
            explanation=claims))

    overview = ([Claim(text="This report looks at your responses to the depression "
                            "screening questions.")] if depression_only else list(r.overview))
    notes = [ExperimentalNote(module=n.module, title=n.title, statement=n.statement,
                              limitations=PUBLIC_LIMITATIONS[n.module])
             for n in r.experimental] if not depression_only else []
    patterns = [] if depression_only else list(r.patterns)
    layout = compose(e, results, context or {}, age_group)
    return _build(e, status="complete", overview=overview, results=results, notes=notes,
                  patterns=patterns, steps=_next_steps(e), limitations=list(LIMITATIONS),
                  layout=layout)


def _build(e, *, status, overview, results, notes, patterns, steps, limitations,
           layout=()):
    sections = [PublicSection(
        slot=s.slot, heading=s.heading, status=s.status, claims=s.claims,
        evidence_note=s.evidence_note,
        evidence=[PublicEvidence(source_id=x.source_id, title=x.title,
                                 evidence_type=x.evidence_type, published=x.published,
                                 content_type=x.content_type, limitations=x.limitations)
                  for x in s.evidence]) for s in e.narrative]
    claims = ([c for x in results for c in x.explanation] + patterns + steps
              + [c for s in sections for c in s.claims] + [c for s in layout for c in s.claims])
    ids = sorted({s for c in claims for s in c.sources})
    return PublicReport(
        mode=e.report_mode,
        generation_mode=("local_with_external_ai_notes"
                         if e.generation.external_request_attempted and
                         any(section.status == "supported" for section in sections)
                         else "local_only"),
        external_request_attempted=e.generation.external_request_attempted,
        status=status, safety=e.report.safety, overview=overview,
        results=results, experimental=notes, narrative=sections, layout=list(layout),
        patterns=patterns,
        next_steps=steps, limitations=limitations,
        references=[_public_reference(i) for i in ids], disclaimer=DISCLAIMER)


def _public_reference(source_id: str) -> Reference:
    """Same reference, with the limitation worded for users (no figures)."""
    record = load_register()[source_id]
    limits = record.shown_limitations
    if not record.fully_checked:
        limits += (" This project's summary of this source has not been fully "
                   "checked against the original.")
    return SOURCES[source_id].model_copy(update={"limitations": limits})
