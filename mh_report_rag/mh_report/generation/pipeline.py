"""generate_enhanced_report(): the one function Stage 4 adds.

    Assessment -> generate_report()   deterministic scores, safety, template
               -> plan_slots()        which explanations are allowed
               -> retrieve per slot   only from that slot's sources
               -> LLM                 writes claims citing passage labels
               -> verify              citations, numbers, bands, wording
               -> EnhancedReport      anything that fails is dropped

The LLM sees nothing that decides a score or a safety message, and it can only
add to the report, never change the Stage 1 part.
"""
from ..knowledge.retrieval import Evidence, RetrievalError
from ..report import generate_report, is_minor
from ..schemas import Assessment, Claim
from ..sources import SOURCES
from .llm import LLMClient, LLMError
from .models import (EnhancedReport, EvidenceUsed, GenerationInfo,
                     NarrativeSection, SlotOutcome)
from .prompt import SYSTEM, build_prompt, labels, parse_response
from .slots import SlotSpec, plan_slots
from .verify import MAX_CLAIMS, check_claim


def _limit(p: Evidence, records) -> str:
    """The wording safe to show a user (no figures)."""
    return records[p.source_id].shown_limitations


def _evidence_note(passages: list[Evidence], records) -> str:
    seen, lines = set(), []
    for p in passages:
        if p.source_id in seen:
            continue
        seen.add(p.source_id)
        line = (f"{p.title} ({p.evidence_type}, {p.published or 'undated'}). "
                f"Limitation: {_limit(p, records)}")
        if p.content_type == "project_summary":
            line += " Summarised by the project team: check against the original."
        if p.evidence_type == "preprint":
            line += " Not peer reviewed."
        lines.append(line)
    return " ".join(lines)


def _used(p: Evidence, records) -> EvidenceUsed:
    return EvidenceUsed(source_id=p.source_id, chunk_id=p.chunk_id, title=p.title,
                        evidence_type=p.evidence_type, published=p.published,
                        section=p.section, content_type=p.content_type,
                        limitations=_limit(p, records))


def _insufficient(slot: SlotSpec) -> NarrativeSection:
    return NarrativeSection(slot=slot.id, heading=slot.heading, status="insufficient",
                            claims=[Claim(text=slot.insufficient_text)], evidence=[],
                            evidence_note="")


def _check_section(raw, slot: SlotSpec, evidence: list[Evidence], records):
    """Return (NarrativeSection | None, errors)."""
    found = labels(evidence)
    errors = []
    if len(raw.claims) > MAX_CLAIMS:
        errors.append(f"more than {MAX_CLAIMS} claims")
    claims, cited_passages = [], []
    for number, claim in enumerate(raw.claims[:MAX_CLAIMS], 1):
        unknown = [c for c in claim.passages if c not in found]
        if not claim.passages:
            errors.append(f"claim {number} cites nothing")
        if unknown:
            errors.append(f"claim {number} cites passages that were not provided: "
                          f"{', '.join(unknown)}")
        if not claim.passages or unknown:
            continue
        texts = [found[c].text for c in claim.passages]
        errors += [f"claim {number}: {problem}"
                   for problem in check_claim(claim.text, texts, slot)]
        used = [found[c] for c in dict.fromkeys(claim.passages)]
        cited_passages += used
        claims.append(Claim(text=" ".join(claim.text.split()),
                            sources=list(dict.fromkeys(p.source_id for p in used))))
    if errors:
        return None, errors
    if not claims:      # the model found nothing useful: say so, in fixed words
        return _insufficient(slot), []
    unique = list({p.chunk_id: p for p in cited_passages}.values())
    return NarrativeSection(slot=slot.id, heading=slot.heading, status="supported",
                            claims=claims, evidence=[_used(p, records) for p in unique],
                            evidence_note=_evidence_note(unique, records)), []


def external_use_blocked(a: Assessment) -> str | None:
    """Why real data may not go to an external LLM, or None if it may.

    Real data needs an explicit opt-in AND a known adult. "Prefer not to say" is
    treated as possibly under 18, so it never reaches an external service.
    """
    if not a.external_llm_consent:
        return "real assessment data is not sent to an external LLM without consent"
    if is_minor(a) or (a.age is None and a.age_group in (None, "Prefer not to say")):
        return "real data is sent to an external LLM only for people known to be adults"
    return None


def generate_enhanced_report(data: Assessment | dict, retriever, llm: LLMClient | None = None,
                             *, mode: str = "hybrid", max_attempts: int = 2,
                             report_mode: str = "all_in_one") -> EnhancedReport:
    """`retriever` is a knowledge.retrieval.Retriever. Never raises for LLM trouble.

    `mode` is the retrieval mode; `report_mode` is "all_in_one" or
    "individual_depression" (PHQ-9 centred, GAD-7 never discussed by name).
    """
    a = data if isinstance(data, Assessment) else Assessment.model_validate(data)
    report = generate_report(a)
    slots = plan_slots(report, report_mode)
    reasons: list[str] = []
    outcomes = {s.id: SlotOutcome(slot=s.id, status="not_attempted") for s in slots}
    accepted: dict[str, NarrativeSection] = {}
    attempts = 0
    external_request_attempted = False

    def finish() -> EnhancedReport:
        sections = [accepted[s.id] for s in slots if s.id in accepted]
        supported = sum(s.status == "supported" for s in sections)
        wanted = sum(o.status != "no_evidence" for o in outcomes.values())
        info_mode = ("template" if not supported
                     else "llm" if supported == wanted else "partial")
        ids = list(dict.fromkeys(src for s in sections for c in s.claims for src in c.sources))
        return EnhancedReport(
            report_mode=report_mode, minor=is_minor(a),
            report=report, narrative=sections, references=[SOURCES[i] for i in ids],
            generation=GenerationInfo(mode=info_mode, model=getattr(llm, "name", None),
                                      attempts=attempts,
                                      external_request_attempted=external_request_attempted,
                                      reasons=reasons,
                                      slots=[outcomes[s.id] for s in slots]))

    if not slots:
        reasons.append("no questionnaire results to explain")
        return finish()

    # 1. Evidence first: it is local, and it tells us what can be said at all.
    evidence: dict[str, list[Evidence]] = {}
    try:
        for slot in slots:
            known = [s for s in slot.source_ids if s in retriever.records]
            found = (retriever.search(slot.query, top_k=slot.top_k, mode=mode,
                                      source_ids=known, max_per_source=2,
                                      min_matched_terms=slot.min_terms,
                                      min_term_fraction=slot.min_term_fraction).passages
                     if known else [])
            if found:
                evidence[slot.id] = found
            else:
                accepted[slot.id] = _insufficient(slot)
                outcomes[slot.id] = SlotOutcome(slot=slot.id, status="no_evidence",
                                                detail="no passage from the allowed sources")
    except RetrievalError as error:
        reasons.append(f"retrieval unavailable: {error}")
        return finish_template(report, slots, outcomes, reasons, llm,
                               report_mode, is_minor(a))

    pending = [s for s in slots if s.id in evidence]
    if not pending:
        reasons.append("no evidence for any section")
        return finish()
    if llm is None:
        reasons.append("no LLM configured")
        return finish_without_llm(finish, accepted, pending, outcomes)
    if a.data_origin == "real" and llm.external:
        blocked = external_use_blocked(a)
        if blocked:
            reasons.append(blocked)
            return finish_without_llm(finish, accepted, pending, outcomes)
        reasons.append("an external LLM wrote the evidence notes with the person's consent")

    # 2. Ask, verify, and retry only what failed.
    feedback: dict[str, list[str]] = {}
    while pending and attempts < max_attempts:
        attempts += 1
        if a.data_origin == "real" and llm.external:
            # Mark immediately before the call so failed requests are still
            # disclosed accurately in the user-facing report.
            external_request_attempted = True
        try:
            reply = llm.generate_json(SYSTEM, build_prompt(pending, evidence, feedback or None))
        except LLMError as error:
            reasons.append(f"LLM unavailable: {error}")
            break
        feedback = {}
        try:
            parsed = {s.slot: s for s in parse_response(reply).sections}
        except ValueError as error:
            feedback = {s.id: [str(error)] for s in pending}
            parsed = {}
        for slot in list(pending):
            if slot.id in feedback:
                continue
            raw = parsed.get(slot.id)
            section, errors = (_check_section(raw, slot, evidence[slot.id], retriever.records) if raw
                               else (None, ["the section was missing from the reply"]))
            if section:
                accepted[slot.id] = section
                outcomes[slot.id] = SlotOutcome(slot=slot.id, status="written")
                pending.remove(slot)
            else:
                feedback[slot.id] = errors
    for slot in pending:
        why = "; ".join(feedback.get(slot.id, ["not attempted"]))
        outcomes[slot.id] = SlotOutcome(
            slot=slot.id, status="unverified" if slot.id in feedback else "not_attempted",
            detail=why)
        if slot.id in feedback:
            reasons.append(f"{slot.id} failed verification: {why}")
    return finish()


def finish_without_llm(finish, accepted, pending, outcomes):
    for slot in pending:
        outcomes[slot.id] = SlotOutcome(slot=slot.id, status="not_attempted")
    return finish()


def finish_template(report, slots, outcomes, reasons, llm, report_mode, minor):
    return EnhancedReport(
        report_mode=report_mode, minor=minor, report=report, narrative=[], references=[],
        generation=GenerationInfo(mode="template", model=getattr(llm, "name", None),
                                  attempts=0, reasons=reasons,
                                  slots=[outcomes[s.id] for s in slots]))
