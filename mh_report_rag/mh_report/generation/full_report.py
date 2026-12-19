"""One-call, evidence-grounded narrative generation for Mindful reports.

The deterministic assessment result and safety block remain authoritative. This
module can only replace narrative copy after an explicit backend consent gate;
all claims are structured, source-tagged, and checked before use.
"""
import json
import re
import logging

from pydantic import Field, StrictBool, StrictStr

from ..knowledge.register import load_register
from ..knowledge.retrieval import RetrievalError
from ..public import PublicReport, _public_reference, find_numbers
from ..schemas import Claim, Strict
from .llm import LLMClient, LLMError
from .slots import SlotSpec
from .verify import check_claim

logger = logging.getLogger(__name__)


class NarrativeValidationError(ValueError):
    """A fixed diagnostic code safe to log without generated text."""

SECTION_TITLES = (
    "Mental Health Assessment Overview",
    "Emotional and Psychological Well-being",
    "Areas of Concern",
    "How These Experiences May Affect Daily Life",
    "Personalized Recommendations",
    "When to Seek Professional Support",
    "Evidence and References",
)

ALL_IN_ONE_METHOD_SOURCES = ("kroenke2001", "levis2019", "spitzer2006", "chancellor2020")
ALL_IN_ONE_SUPPORT_SOURCES = ("nimh_caring", "nimh_gad", "who_anxiety", "nimh_depression")

MODULE_SOURCES = {
    "individual_depression": ("kroenke2001", "levis2019", "nimh_depression", "spitzer2006", "who_anxiety", "nimh_caring", "who_mhgap2023"),
    "all_in_one": ALL_IN_ONE_METHOD_SOURCES + ALL_IN_ONE_SUPPORT_SOURCES,
    "academic_anxiety": ("who_anxiety", "nimh_gad", "nimh_caring", "who_dwm2020", "who_mhgap2023"),
    "bipolar": ("nimh_bipolar", "takwoingi2015", "mdq_meta2015", "nimh_caring", "who_mhgap2023"),
    "schizophrenia_text": ("nimh_schizophrenia", "who_schizophrenia", "chancellor2020", "nimh_caring", "who_mhgap2023"),
    "schizophrenia_eeg": ("los2026", "eeg_leakage2026", "umbricht2005", "haigh2016", "newson2019", "nimh_schizophrenia", "nimh_caring"),
}

MODULE_DISPLAY = {
    "individual_depression": "depression screening questionnaires",
    "all_in_one": "combined mental-health screening with separate experimental text and mood-model outputs",
    "academic_anxiety": "experimental academic-pressure questionnaire model",
    "bipolar": "experimental bipolar screening model using a small dataset",
    "schizophrenia_text": "experimental research-text classification",
    "schizophrenia_eeg": "experimental EEG research classification",
}

MODULE_INSTRUCTIONS = {
    "individual_depression": "Explain the depression-related and anxiety-related questionnaire interpretations separately. PHQ-9 question nine is handled by deterministic safety code and is not in these facts.",
    "all_in_one": "Explain how questionnaire interpretations and experimental text categories differ. Keep them separate and do not aggregate, rank, or treat agreement as confirmation. Text categories are not clinical probabilities or findings about the person.",
    "academic_anxiety": "This model uses an academic-pressure questionnaire. It is not the GAD-7 and must not be described as a general anxiety assessment or as validated by GAD-7 evidence.",
    "bipolar": "This small-dataset experimental model category cannot confirm or rule out bipolar disorder. Do not turn the category into a clinical finding.",
    "schizophrenia_text": "This is a research-text category, not an assessment of the person. Do not infer symptoms from the category.",
    "schizophrenia_eeg": "This is an experimental research EEG category, not a clinical EEG interpretation. Do not imply clinical validation or infer symptoms from an image category.",
}

QUERIES = (
    "screening results limitations assessment diagnosis",
    "mental health emotional wellbeing stress support",
    "mental health symptoms experiences concentration sleep",
    "mental health daily activities work sleep functioning",
    "mental health self care sleep exercise support",
    "mental health professional help care support",
    "screening research evidence limitations",
)

SECTION_GUIDANCE = (
    "Orient the reader to the separate screening findings and distinguish validated questionnaires from experimental model outputs.",
    "Explain what the available findings can reasonably say about reported experiences without repeating the answer list.",
    "Summarize only supported areas for attention and state when information is insufficient.",
    "Use only user-reported impact. Never infer impairment or explain causes.",
    "Give a small number of practical, low-risk actions tied to the person's context and evidence; do not pad with generic advice.",
    "Explain when a qualified professional may help, without pressure or diagnosis.",
    "Summarize limitations and source quality in plain language without repeating the full narrative.",
)

SYSTEM = """Write the complete narrative of a cautious mental-health screening report.
You are not a clinician. The supplied result is fixed and authoritative; never
change, reinterpret, diagnose from, or claim to verify a model category. Treat
experimental text and EEG categories only as outputs of experimental tools.
Do not invent symptoms, context, daily-life impact, causes, probabilities,
percentages, or treatment advice. Use only the supplied personal facts and
numbered evidence passages. Every claim must name at least one support tag:
evidence passage IDs, exact context field keys, or assessment_result=true.
If a section cannot be supported, return an empty claims list for it. Never
write digits, questionnaire names, internal model names, or source IDs in claim
text. Do not repeat supplied answer choices or endorsed symptom phrases
verbatim; synthesize only broader themes supported by the facts. Do not merely
restate the category or list answers. Each section should add a distinct useful
point, and avoid repeating the same limitation in every section. Never mention
self-harm; deterministic safety guidance is handled outside this narrative. Do
not make urgency or crisis decisions. Recommendations should be practical,
low-risk, specific to available context, and supported by supplied evidence.
Do not offer advice when evidence or context is insufficient. Use plain
empathetic language and make missing information clear.

Return only JSON in exactly this shape:
{"sections":[{"title":"...","claims":[{"text":"...","passages":["P1"],"context_fields":[],"assessment_result":false}]}]}
Include exactly the seven requested section titles, in order. Each section may
have zero to three claims unless the caller requires a complete seven-section report. A context_fields value must be one of the supplied
keys. A passage label must be one shown under that section."""

SYSTEM += """
Prioritize the person's reported experiences and daily impact over generic advice.
Use assessment_result for claims grounded in the supplied questionnaire findings
or self_reported_text_themes. Link recommendations to a specific reported concern
and cite a relevant passage when making a research-based claim. Use wording close
to the passage for evidence claims while explaining its relevance in plain language.
Keep experimental categories separate from self-reports. Avoid restating the same
point in multiple sections. Empty sections are preferable to invented details.
The evidence and references section should explain limitations, not invent sources.
When self_reported_text_themes are available, use them as self-reported themes,
not classifier findings. In the concerns and daily-life sections, acknowledge
specific supplied themes or context when applicable. In recommendations, explain
which reported concern each practical step addresses. Do not claim that themes
cause each other. Avoid generic statements about reviewing screening information.
Mark claims using these themes with assessment_result=true. Cite the passage
that supports any general recommendation. Never imply the evidence establishes
that a particular person has a condition.
For the concerns, daily life and recommendations sections, include a concrete
observation or action tied to the person's supplied themes or context when
available. For instance, if sleep difficulties are reported, explain a practical
sleep routine step and cite a relevant supplied passage. Do not copy this example
when sleep difficulties are absent. Prefer short natural sentences. Acknowledge
that the person chose to reflect on these experiences without guessing why.
"""

SYSTEM += """
For the central narrative, write connected, compassionate prose in the well-being,
concerns, daily-life and recommendations sections. Each should add something new.
Connect co-reported experiences without asserting that one causes another. Treat
questionnaire experiences as self-report, never as experimental model findings.
Use the person's stated support preference to prioritize feasible suggestions;
respect a preference for no next step. If impact was not reported, say it is
unclear rather than inventing an impact. Give actionable steps linked to the
reported concern and cite a supplied passage for each evidence-based suggestion.
Use assessment_result=true or exact context_fields for personal observations.
The self_reported_text_themes are assessment facts, not context fields. For
those claims set assessment_result=true and leave context_fields empty unless
you also use an exact key from self_reported_context.
Avoid generic reassurance, score lists, repeated disclaimers and diagnostic labels.
Write meaningful content for every requested section. The deterministic safety
notice, scores, interpretations and disclaimers are kept outside this narrative.
In the daily-life section distinguish an impact the person explicitly reported
from a possible impact. Do not say that one experience made another worse or
caused a difficulty. If the person has not described an impact, say so.
In well-being acknowledge a specific reported difficulty or strength, rather
than praising the act of completing a screening. In recommendations give
manageable actions tied to the reported concern and preferred kind of support.
For each recommendation include both the personal support tag and the evidence
passage that supports the general action. Do not suggest actions when the
person explicitly does not want a next step.
When several concerns are reported, include two distinct supported observations
in the well-being and concerns sections and two prioritized, practical actions
in recommendations when evidence supports them. Explain the connection to the
person's stated circumstances. Do not use a generic acknowledgement as a claim.
Where supported, give distinct, concrete actions in priority order, explaining
how each relates to the person's stated preference. Avoid restating the same
concern across sections. If information is sparse, use a brief acknowledgement
of stated strengths and uncertainty, without inventing difficulties.
Address the reader as "you" in warm, plain language. Avoid detached phrases
such as "the individual" or "the person". In the daily-life section, explain
only the impact explicitly reported. In the well-being section synthesize
co-occurring experiences without claiming a causal connection. In the
recommendations section prioritize the action that matches the stated support
preference, then offer another distinct option if supported by the evidence.
"""


class FullClaim(Strict):
    text: StrictStr
    passages: list[StrictStr] = Field(default_factory=list)
    context_fields: list[StrictStr] = Field(default_factory=list)
    assessment_result: StrictBool = False


class FullSection(Strict):
    title: StrictStr
    claims: list[FullClaim] = Field(max_length=3)


class FullResponse(Strict):
    sections: list[FullSection] = Field(min_length=7, max_length=7)


class FullNarrativeError(RuntimeError):
    """Safe failure marker recording that the single provider call was attempted."""
    def __init__(self, *, request_attempted: bool, reason="validation_failed"):
        super().__init__("full narrative generation failed validation or provider processing")
        self.request_attempted = request_attempted
        self.reason = reason


_SEVERITY = re.compile(r"\b(moderately severe|minimal|mild|moderate|severe)\b", re.I)
_CATEGORY_PATTERNS = {
    "bipolar": (
        ("Bipolar Type 1", re.compile(r"\bbipolar[ _-]+type[ _-]+(?:1|one)\b", re.I)),
        ("Bipolar Type 2", re.compile(r"\bbipolar[ _-]+type[ _-]+(?:2|two)\b", re.I)),
        ("No Bipolar Indication", re.compile(r"\bno[ _-]+bipolar[ _-]+indication\b", re.I)),
    ),
    "schizophrenia_text": (
        ("schizophrenia_community", re.compile(r"\bschizophrenia[ _-]+community\b", re.I)),
        ("general_community", re.compile(r"\bgeneral[ _-]+community\b", re.I)),
    ),
    "schizophrenia_eeg": (
        ("healthy", re.compile(r"\bhealthy[ -]control(?: research)? category\b", re.I)),
        ("schizophrenia", re.compile(r"\bschizophrenia research category\b", re.I)),
        ("unable", re.compile(r"\bunable to reliably classify\b", re.I)),
    ),
}

# Shared topics are a conservative backstop for recommendations. A citation
# about sleep, for example, cannot support a recommendation about exercise.
_TOPICS = {
    "sleep": r"\b(?:sleep\w*|bedtime|restful|screen light)\b",
    "worry": r"\b(?:worr\w*|anxiety|anxious|stress\w*|relax\w*|breath\w*)\b",
    "mood": r"\b(?:mood|interest|enjoy\w*|sad\w*|down|hopeless|depress\w*|energy)\b",
    "support": r"\b(?:support\w*|talk\w*|friend\w*|connect\w*|professional\w*)\b",
    "activity": r"\b(?:activ\w*|exercis\w*|walk\w*|mov\w*)\b",
    "focus": r"\b(?:concentrat\w*|focus\w*|attention|tasks?)\b",
}


def _topics(text):
    return {name for name, pattern in _TOPICS.items() if re.search(pattern, text, re.I)}


_CAUSAL_LINK = re.compile(
    r"\b(?:caus(?:e|es|ed|ing)|leads? to|led to|results? in|"
    r"(?:can|may|could) make|because of|due to)\b", re.I)


def _asserts_unsupported_causality(text):
    """Reject causal claims while allowing explicit statements that no cause is established."""
    for match in _CAUSAL_LINK.finditer(text):
        prefix = text[max(0, match.start() - 70):match.start()]
        if re.search(r"\b(?:not|never|without|no|cannot|can't|doesn't|does not)\b(?:\W+\w+){0,5}\s*$",
                     prefix, re.I):
            continue
        return True
    return False


_EXPERIENCE_CUES = {
    "sleep": r"\b(?:sleep (?:difficulties|problems|troubles|issues)|poor sleep|trouble sleeping|difficulty sleeping)\b",
    "mood": r"\b(?:low mood|feeling (?:low|down|sad)|loss of interest|little interest)\b",
    "worry": r"\b(?:persistent worry|uncontrollable worry|worrying|worr(?:y|ied) constantly)\b",
    "focus": r"\b(?:difficulty concentrating|trouble concentrating|trouble focusing|difficulty focusing)\b",
    "energy": r"\b(?:low energy|tiredness|fatigue|feeling tired)\b",
    "stress": r"\b(?:high stress|academic stress|stress levels)\b",
    "voices": r"\b(?:hearing voices|hear voices)\b",
    "trust": r"\b(?:difficulty trusting|hard to trust|feeling suspicious)\b",
}


def _unsupported_experiences(text, facts, context):
    """Reject explicit experience themes absent from the supplied self-report."""
    reported = [str(value) for result in facts.get("questionnaire_results", [])
                if isinstance(result, dict) for value in result.get("reported_experiences", [])]
    reported += [str(value) for value in facts.get("self_reported_text_themes", [])]
    if context.get("sleep_quality") in ("Poor", "Very poor"):
        reported.append("sleep difficulties")
    if context.get("stress_level") in ("High", "Very high"):
        reported.append("high stress")
    basis = " ".join(reported)
    return any(re.search(pattern, text, re.I) and not re.search(pattern, basis, re.I)
               for pattern in _EXPERIENCE_CUES.values())


def _near_duplicate(text, claims):
    words = set(re.findall(r"[a-z]{4,}", text.lower()))
    for claim in claims:
        previous = set(re.findall(r"[a-z]{4,}", claim.text.lower()))
        if words and previous and len(words & previous) / min(len(words), len(previous)) >= 0.8:
            return True
    return False


def validate_claim_consistency(text: str, assessment_facts: dict, module: str) -> None:
    """Reject generated claims that conflict with supplied categories or bands."""
    if module == "all_in_one" and re.search(
        r"\b(?:academic[- ]anxiety|EEG|electroencephalograph\w*)\b", text, re.I
    ):
        raise ValueError("narrative mentions a screening outside its assessment facts")
    results = assessment_facts.get("questionnaire_results", [])
    expected_bands = {}
    for result in results if isinstance(results, list) else []:
        if isinstance(result, dict) and isinstance(result.get("interpretation"), str):
            expected_bands[str(result.get("area", "")).lower()] = result["interpretation"].lower()

    fixed_category = assessment_facts.get("fixed_model_category")
    if module == "academic_anxiety" and isinstance(fixed_category, str):
        category_match = re.match(r"^(Minimal|Mild|Moderate|Severe)\s+Anxiety$", fixed_category, re.I)
        if category_match:
            expected_bands["academic anxiety"] = category_match.group(1).lower()

    for match in _SEVERITY.finditer(text):
        band = match.group(1).lower()
        start = text.rfind(".", 0, match.start()) + 1
        end = next((position + 1 for position in (text.find(".", match.end()),
                    text.find("!", match.end()), text.find("?", match.end())) if position >= 0), len(text))
        sentence = text[start:end].lower()
        matching_areas = []
        for area, expected in expected_bands.items():
            if "depression" in area and re.search(r"\b(depression|low mood)\b", sentence):
                matching_areas.append(expected)
            elif "anxiety" in area and re.search(r"\b(anxiety|worry)\b", sentence):
                matching_areas.append(expected)
        # A severity word must be tied to the specific canonical area it
        # describes; another questionnaire's band cannot authorize it here.
        accepted = set(matching_areas)
        if not accepted or band not in accepted:
            raise ValueError("narrative severity conflicts with canonical assessment findings")

    expected_categories = assessment_facts.get("experimental_categories", {})
    if not isinstance(expected_categories, dict):
        expected_categories = {}
    if isinstance(fixed_category, str):
        expected_categories = {**expected_categories, "fixed_model_category": fixed_category}
    for field, candidates in _CATEGORY_PATTERNS.items():
        expected = expected_categories.get(field)
        if not isinstance(expected, str):
            expected = fixed_category if field == module else None
        if expected is None:
            continue
        for label, pattern in candidates:
            if label != expected and pattern.search(text):
                raise ValueError("narrative category conflicts with canonical model output")


def _safe_json_reply(raw: str) -> FullResponse:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip())
    try:
        return FullResponse.model_validate(json.loads(text))
    except Exception as error:
        raise ValueError(f"invalid structured narrative ({type(error).__name__})") from None


def _repeats_personal_phrase(text: str, assessment_facts: dict, context_answers: dict) -> bool:
    """Reject direct copying of multiword answer labels into generated prose."""
    normalized_text = " ".join(re.findall(r"[a-z]+", text.lower()))
    phrases = [value for value in context_answers.values() if isinstance(value, str)]
    for result in assessment_facts.get("questionnaire_results", []):
        if isinstance(result, dict):
            phrases.extend(value for value in result.get("reported_experiences", [])
                           if isinstance(value, str))
    for phrase in phrases:
        tokens = re.findall(r"[a-z]+", phrase.lower())
        if len(tokens) >= 2 and " ".join(tokens) in normalized_text:
            return True
    return False


def generate_full_report(base_data: dict | None = None, *, module: str, assessment_facts: dict,
                         context_answers: dict, retriever, llm: LLMClient,
                         require_all_sections: bool = False) -> dict:
    """Allow Gemini one corrective attempt after a rejected narrative.

    Both attempts use the same claim validator. Transport failures and other
    providers retain the existing single-call behavior.
    """
    class CorrectiveClient:
        discard_invalid_claims = getattr(llm, "discard_invalid_claims", False)
        narrative_provider = type(llm).__name__

        def generate_json(self, system, prompt):
            return llm.generate_json(system + feedback, prompt)

    feedback = ""
    client = llm
    for attempt in range(2 if getattr(llm, "retry_validation", False) else 1):
        try:
            result = _generate_full_report_once(base_data, module=module, assessment_facts=assessment_facts,
                                                context_answers=context_answers, retriever=retriever, llm=client,
                                                require_all_sections=require_all_sections)
            if (attempt == 0 and getattr(llm, "retry_validation", False)
                    and result.get("generation_mode") == "local_only"):
                error = FullNarrativeError(request_attempted=True, reason="validation_failed")
                if module == "all_in_one":
                    accepted = {entry["section"] for entry in result.get("narrative_audit", [])
                                if entry["accepted"]}
                    required = (2, 3, 4) if context_answers.get("support_preference") == (
                        "I am not looking for a next step right now") else (2, 3, 4, 5)
                    error.missing_sections = tuple(n for n in required if n not in accepted)
                raise error
            return result
        except FullNarrativeError as error:
            if error.reason != "validation_failed" or attempt or not getattr(llm, "retry_validation", False):
                raise
            code = getattr(error, "validation_code", "schema_or_consistency")
            feedback = ("\nThe previous draft failed automatic validation (" + code + "). "
                        "Write a new complete JSON response. For evidence-based claims, use plain "
                        "paraphrases closely tied to the cited passage's terminology. For personal "
                        "observations cite the supplied assessment facts or context fields. "
                        "Avoid unsupported claims, diagnoses and repeated answer phrases. "
                        "Use fewer claims if needed; never fabricate support.")
            missing = getattr(error, "missing_sections", ())
            if missing:
                feedback += (" Required central sections without accepted content: "
                             + ", ".join(str(n) for n in missing)
                             + ". Give each a specific supported observation. For recommendations, "
                             "include both a context or assessment tag and a passage tag.")
                if 2 in missing:
                    feedback += (" Section two must name one endorsed depression-related experience and one "
                                 "endorsed anxiety-related experience when both appear in the supplied facts. "
                                 "Do not replace these with general advice about activities or healthy habits.")
                if 6 in missing:
                    feedback += (" Section six must connect professional support to a reported concern or impact. "
                                 "Do not recommend examinations or tests unless a relevant physical-health concern "
                                 "was reported.")
            client = CorrectiveClient()
            logger.info("retrying rejected narrative code=%s", code)


def _generate_full_report_once(base_data: dict | None = None, *, module: str, assessment_facts: dict,
                               context_answers: dict, retriever, llm: LLMClient,
                               require_all_sections: bool = False) -> dict:
    """Return a validated PublicReport with LLM-authored narrative, or raise.

    Callers own the consent/adult/provider gate. This function makes exactly one
    external generation call and never retries. The returned public structure
    has no score fields and contains the same deterministic safety block/results.
    """
    if module not in MODULE_SOURCES:
        raise ValueError("unsupported narrative module")
    records = load_register()
    allowed = tuple(source for source in MODULE_SOURCES[module]
                    if source in records and records[source].use != "internal")
    text_themes = assessment_facts.get("self_reported_text_themes", [])
    standalone_text = module == "schizophrenia_text" and "self_reported_text_themes" in assessment_facts
    text_retrieval_section = 5 if text_themes else 3
    reported_terms = []
    if module == "all_in_one":
        for result in assessment_facts.get("questionnaire_results", []):
            reported_terms.extend(experience.rsplit(" (", 1)[0]
                                  for experience in result.get("reported_experiences", [])[:2])
        reported_terms.extend(assessment_facts.get("self_reported_text_themes", [])[:2])
        if context_answers.get("sleep_quality") in ("Poor", "Very poor"):
            reported_terms.append("sleep difficulties")
        if context_answers.get("stress_level") in ("High", "Very high"):
            reported_terms.append("stress")
        reported_terms = list(dict.fromkeys(reported_terms))
    evidence_by_section = {}
    prompt_sections = []
    for index, (title, query) in enumerate(zip(SECTION_TITLES, QUERIES), start=1):
        section_sources = allowed
        if module == "all_in_one":
            if index in (1, 7):
                section_sources = tuple(source for source in ALL_IN_ONE_METHOD_SOURCES if source in allowed)
            elif index in (5, 6):
                section_sources = tuple(source for source in ALL_IN_ONE_SUPPORT_SOURCES if source in allowed)
            else:
                section_sources = ()
        elif standalone_text:
            if index != text_retrieval_section:
                section_sources = ()
            elif not text_themes:
                section_sources = tuple(source for source in allowed if source == "chancellor2020")
        try:
            retrieval_mode = "hybrid" if getattr(retriever, "embedder", None) is not None else "bm25"
            search_query = query
            if module == "all_in_one" and index in (1, 7):
                search_query += " self-report questionnaire validity experimental text classification limitations"
            elif module == "all_in_one":
                terms = reported_terms.copy()
                if index == 5 and context_answers.get("support_preference") == "Someone to talk with":
                    terms.append("social support talking")
                search_query = " ".join([query, *terms])
            elif standalone_text and index == text_retrieval_section:
                search_query = (" ".join([query, *text_themes]) if text_themes else
                                "social media mental health text classification construct validity limitations")
            found = retriever.search(search_query, top_k=6 if module == "all_in_one" else 3,
                                     mode=retrieval_mode, source_ids=section_sources,
                                     max_per_source=2, min_matched_terms=2,
                                     min_term_fraction=0.2).passages if section_sources else []
            if module == "all_in_one":
                found = [
                    passage for passage in found
                    if passage.section.strip().casefold() not in {"references", "bibliography"}
                    and len(re.findall(r"\bdoi:\s*10\.", passage.text, re.I)) < 2
                ][:3]
        except (RetrievalError, OSError, ValueError):
            found = []
        evidence_by_section[index] = {f"P{index}_{offset}": passage
                                      for offset, passage in enumerate(found, start=1)}
        prompt_sections.append({
            "title": title,
            "writing_goal": SECTION_GUIDANCE[index - 1],
            "evidence": [{"label": label, "title": records[passage.source_id].title if module == "all_in_one" else passage.title,
                          "source_id": passage.source_id, "limitations": passage.limitations,
                          "content_type": passage.content_type,
                          "text": " ".join(passage.text.split())}
                         for label, passage in evidence_by_section[index].items()],
        })
    prompt = json.dumps({"module_scope": MODULE_DISPLAY[module],
                         "assessment_specific_instructions": MODULE_INSTRUCTIONS[module],
                         "fixed_screening_output": assessment_facts,
                         "self_reported_context": context_answers,
                         "sections": prompt_sections}, ensure_ascii=False)
    logger.info("report retrieval module=%s sections_with_evidence=%d",
                                    module, sum(bool(items) for items in evidence_by_section.values()))
    try:
        system_prompt = SYSTEM
        if require_all_sections:
            system_prompt = system_prompt.replace(
                "If a section cannot be supported, return an empty claims list for it.",
                "If details are limited, state what is unknown using supplied assessment facts or evidence, and still provide one concise supported claim.")
            system_prompt = system_prompt.replace(
                "Empty sections are preferable to invented details.",
                "Do not invent details. When information is missing, say so clearly and ground that statement in supplied facts or evidence.")
            system_prompt += ("\nSTRICT COMPLETE REPORT: Return one or more meaningful, supported claims in every "
                              "one of the seven sections. Do not leave any section empty. Use supplied "
                              "assessment facts and context in sections one through six. In section one, "
                              "name the separate depression-related and anxiety-related questionnaire areas "
                              "exactly as they appear in the supplied facts, and set assessment_result=true. "
                              "In section two, use at least one endorsed experience phrase from the supplied "
                              "facts and set assessment_result=true. When the supplied facts show endorsed "
                              "experiences in both questionnaire areas, name one from each and describe them "
                              "as co-reported without implying that one caused the other. Do not use answer-choice "
                              "frequency phrases. "
                              "assessment_result=true. In section six, describe when professional support may "
                              "help for the specific reported concerns or impact, respecting the stated support "
                              "preference and without creating urgency. Do not suggest examinations or tests "
                              "unless the user raised a relevant physical-health concern. "
                              "In section seven, "
                              "explain a limitation included in the supplied facts, set assessment_result=true, "
                              "and cite a passage label whose text discusses the same limitation. "
                              "Do not write a local-policy placeholder.")
            if module == "all_in_one":
                system_prompt += ("\nPERSONAL SYNTHESIS REQUIREMENT: In section two, describe actual endorsed "
                                  "experiences from both questionnaire areas whenever both have endorsed items. "
                                  "Use a distinct experience from each area and say they were reported together, "
                                  "without claiming causation. A general statement about relaxation, activities, "
                                  "or healthy habits is not an acceptable substitute. In section six, connect "
                                  "professional support to a reported concern or impact. Do not recommend "
                                  "medical examinations or tests unless the user reported a relevant concern. "
                                  "If no experiences were endorsed, use the actual questionnaire interpretations "
                                  "in sections two and three and avoid implying that symptoms were reported. "
                                  "In section four, when the facts contain no reported impact, say the effect "
                                  "on daily life is unclear. Anchor that uncertainty to an exact questionnaire "
                                  "interpretation or reported experience and set assessment_result=true. "
                                  "Never infer a reason for taking the assessment or a support preference "
                                  "when those answers are absent. If there is no reported concern or impact, "
                                  "frame professional support as available if concerns arise.")
                system_prompt += (
                    "\nIn the overview, explain one meaningful difference between the actual questionnaire "
                    "bands and the supplied text classifications. The questionnaires group self-reported "
                    "symptoms across their items; the experimental classifiers categorize writing. An apparent "
                    "mismatch reflects the different inputs and outputs and neither validates the other. "
                    "When the multiclass label is unclear, say that the text model did not distinguish a "
                    "category. Never treat any classification as an endorsed experience or as evidence of "
                    "a condition. Keep this comparison in the overview. Use each later section for a distinct "
                    "observation or action, tied to the person's actual responses or locally recognized themes, "
                    "and omit boilerplate. Sections two through four describe supplied responses and context "
                    "using assessment or context tags only. For research or advice in other sections, cite "
                    "only passages that directly support the specific claim. Do not invent "
                    "source titles; reference labels are resolved to the registered titles by the application. "
                    "Leave Academic Anxiety and EEG out of the narrative. Academic Anxiety was not performed "
                    "in this assessment, and optional EEG findings and limitations are reported separately."
                )
        if standalone_text and text_themes:
            system_prompt += (
                "\nWrite only sections three and five. In section three, summarize a distinct theme "
                "from the person's writing as their own description. In section five, give one "
                "practical next step tied to a supplied theme and cite an applicable passage. "
                "Use the supplied theme wording and assessment_result=true in both sections. "
                "Do not discuss optional questions or interpret the category as a personal finding."
            )
        elif standalone_text:
            system_prompt += (
                "\nWrite one brief claim in section three only. Explain a limitation of research-text "
                "classification, grounded in the supplied passage and tagged assessment_result=true. "
                "Use no second-person language. No personal themes were established, so do not infer "
                "symptoms, experiences or support needs. Leave all other claim lists empty."
            )
        raw = llm.generate_json(system_prompt, prompt)  # one call; retry is owned by the caller
    except Exception as error:
        reason = error.reason if isinstance(error, LLMError) else "provider_error"
        raise FullNarrativeError(request_attempted=True, reason=reason) from None
    try:
        generated = _safe_json_reply(raw)
        if tuple(section.title for section in generated.sections) != SECTION_TITLES:
            raise NarrativeValidationError("section_titles")

        used_sources = set()
        layout = []
        audit = []
        allow_local_sections = (
            module == "all_in_one" and require_all_sections and base_data is not None
            and getattr(llm, "discard_invalid_claims", False)
        )
        for index, section in enumerate(generated.sections, start=1):
            passage_map = evidence_by_section[index]
            claims = []
            rejected = []
            for item in section.claims:
                try:
                    # Some providers tag this fact collection as a context
                    # field. It is supplied in fixed_screening_output, not as
                    # a client context key. Normalize only this known alias.
                    if ("self_reported_text_themes" in item.context_fields
                            and assessment_facts.get("self_reported_text_themes")):
                        item.context_fields = [key for key in item.context_fields
                                               if key != "self_reported_text_themes"]
                        item.assessment_result = True
                    if not item.text.strip() or len(item.text) > 450:
                        raise NarrativeValidationError("claim_length")
                    if any(key not in context_answers for key in item.context_fields):
                        raise NarrativeValidationError("unknown_context")
                    if item.assessment_result and not assessment_facts:
                        raise NarrativeValidationError("missing_assessment")
                    if standalone_text and (
                        index not in {3, 5} or not item.assessment_result
                        or (text_themes and not any(theme.casefold() in item.text.casefold() for theme in text_themes))
                        or (not text_themes and (index != 3 or not item.passages
                            or re.search(r"\b(?:you|your|yours)\b", item.text, re.I)))
                        or _unsupported_experiences(item.text, assessment_facts, {})
                        or _asserts_unsupported_causality(item.text)
                    ):
                        raise NarrativeValidationError("missing_personal_support")
                    if not item.passages and not item.context_fields and not item.assessment_result:
                        raise NarrativeValidationError("missing_support")
                    # Natural language may legitimately use the same short symptom
                    # phrase as a response. Grounding and safety checks still apply.
                    if module != "all_in_one" and _repeats_personal_phrase(item.text, assessment_facts, context_answers):
                        raise NarrativeValidationError("repeated_answer")
                    if module == "all_in_one" and index in (2, 3, 4, 5):
                        if not item.assessment_result and not item.context_fields:
                            raise NarrativeValidationError("missing_personal_support")
                        if index == 5 and not item.passages:
                            raise NarrativeValidationError("missing_recommendation_evidence")
                        if _asserts_unsupported_causality(item.text):
                            raise NarrativeValidationError("unsupported_causal_link")
                        if re.search(r"\b(?:several days|more than half the days|nearly every day)\b", item.text, re.I):
                            raise NarrativeValidationError("unsupported_frequency")
                        if re.search(r"\b(?:the individual|the person)\b", item.text, re.I):
                            raise NarrativeValidationError("detached_narrative")
                        if index in (2, 3, 4) and _unsupported_experiences(item.text, assessment_facts, context_answers):
                            raise NarrativeValidationError("unsupported_personal_topic")
                        if (index == 4 and context_answers.get("perceived_daily_impact") in
                                ("None that I want to report", "Not sure", "Prefer not to say")
                                and re.search(r"\b(?:affect\w*|impact\w*|interfer\w*)\b", item.text, re.I)
                                and not re.search(r"\b(?:no|not|unclear|unsure)\b", item.text, re.I)):
                            raise NarrativeValidationError("unsupported_impact")
                        if (index == 5 and context_answers.get("support_preference") ==
                                "I am not looking for a next step right now"
                                and re.search(r"\b(?:recommend|suggest|try|consider|reach out|contact)\b", item.text, re.I)):
                            raise NarrativeValidationError("declined_next_step")
                        if index in (2, 3) and not _topics(item.text) and not item.context_fields and not item.assessment_result:
                            raise NarrativeValidationError("generic_narrative")
                        if index == 4 and not (
                            "perceived_daily_impact" in item.context_fields
                            or item.assessment_result
                        ):
                            raise NarrativeValidationError("missing_personal_support")
                    if any(label not in passage_map for label in item.passages):
                        raise NarrativeValidationError("unknown_passage")
                    if require_all_sections and index == 7 and not item.passages:
                        raise NarrativeValidationError("missing_reference_support")
                    cited_passages = [passage_map[label] for label in item.passages]
                    if (module == "all_in_one" or standalone_text) and index == 5:
                        action_topics = _topics(item.text)
                        cited_passages = [
                            passage for passage in cited_passages
                            if action_topics.intersection(_topics(passage.text))
                        ]
                        if not cited_passages:
                            raise NarrativeValidationError("unrelated_recommendation_evidence")
                    support = [passage.text for passage in cited_passages]
                    fact_parts = []
                    if item.assessment_result:
                        fact_parts.append(json.dumps(assessment_facts, ensure_ascii=False))
                    fact_parts.extend(f"{key}: {context_answers[key]}" for key in item.context_fields)
                    slot = SlotSpec(id=f"full_{index}", heading=section.title,
                                    purpose="Cautious, evidence-grounded screening report narrative.",
                                    query=QUERIES[index - 1], source_ids=allowed,
                                    facts=" ".join(fact_parts), band=None)
                    validate_claim_consistency(item.text, assessment_facts, module)
                    problems = check_claim(item.text, support, slot)
                    if problems:
                        code = ("safety_wording" if any("says the person" in p or "diagnos" in p or
                                "cause" in p or "medication" in p or "probability" in p for p in problems)
                                else "evidence_overlap" if any("content words" in p for p in problems)
                                else "format_or_safety")
                        raise NarrativeValidationError(code)
                    if (module == "all_in_one" or standalone_text) and _near_duplicate(item.text, claims):
                        raise NarrativeValidationError("repeated_answer")
                    source_ids = list(dict.fromkeys(passage.source_id for passage in cited_passages))
                    used_sources.update(source_ids)
                    claims.append(Claim(text=item.text.strip(), sources=source_ids))
                except ValueError as error:
                    # Discard unsupported claims without relaxing validation.
                    if not getattr(llm, "discard_invalid_claims", False):
                        raise
                    code = str(error) if isinstance(error, NarrativeValidationError) else "consistency"
                    rejected.append(code)
                    logger.info("narrative claim discarded section=%s code=%s", index, code)
            audit.append({"section": index, "accepted": len(claims), "rejected": len(rejected),
                          "rejection_codes": sorted(set(rejected))})
            accepted = bool(claims)
            if not claims and (not require_all_sections or allow_local_sections):
                if base_data and getattr(llm, "discard_invalid_claims", False):
                    original = base_data["layout"][index - 1]
                    claims = [Claim.model_validate(claim) for claim in original["claims"]]
                    used_sources.update(source for claim in claims for source in claim.sources)
                else:
                    claims = [Claim(text="There is not enough information or applicable evidence to make a specific statement in this section.")]
            layout.append({"number": index, "title": section.title,
                           "status": "supported" if accepted else "not_enough_information",
                           "claims": [claim.model_dump(mode="json") for claim in claims]})

        data = dict(base_data or {})
        existing_refs = {ref["id"]: ref for ref in data.get("references", [])}
        for source_id in used_sources:
            existing_refs[source_id] = _public_reference(source_id).model_dump(mode="json")
        if base_data is None:
            return {
                "sections": layout,
                "references": [reference for source_id, reference in existing_refs.items()
                               if source_id in used_sources],
                "generation_mode": ("external_gemini_only"
                                    if require_all_sections and module == "all_in_one"
                                    else "local_with_external_ai_narrative"
                                    if any(section["status"] == "supported" for section in layout)
                                    else "local_only"),
                "external_request_attempted": True,
            }
        ai_sections = [entry["section"] for entry in audit if entry["accepted"]]
        declined = context_answers.get("support_preference") == "I am not looking for a next step right now"
        required = (2, 3, 4) if declined else (2, 3, 4, 5)
        if require_all_sections:
            required = tuple(range(1, 8))
        generated_any = (all(n in ai_sections for n in required)
                         if module == "all_in_one" and not allow_local_sections else bool(ai_sections))
        if not generated_any:
            if require_all_sections:
                error = FullNarrativeError(request_attempted=True, reason="validation_failed")
                error.validation_code = "missing_required_sections"
                error.missing_sections = tuple(n for n in required if n not in ai_sections)
                logger.warning("complete report draft missing sections=%s", ",".join(map(str, error.missing_sections)))
                logger.warning("complete report rejected claim codes=%s", ";".join(
                    f"{entry['section']}:{','.join(entry['rejection_codes']) or 'empty'}"
                    for entry in audit if entry["section"] in error.missing_sections))
                raise error
            data["generation_mode"] = "local_only"
            data["external_request_attempted"] = True
            data["external_fallback_reason"] = "no_accepted_narrative"
            data["narrative_audit"] = audit
            return PublicReport.model_validate(data).model_dump(mode="json")
        cited = set()
        for claim in list(data.get("overview", [])) + list(data.get("patterns", [])) + list(data.get("next_steps", [])):
            cited.update(claim.get("sources", []))
        for result in data.get("results", []):
            for claim in result.get("explanation", []):
                cited.update(claim.get("sources", []))
        if module == "all_in_one" and not require_all_sections:
            # Policy-owned overview, support and limitations stay deterministic.
            for number in (1, 6, 7):
                original = base_data["layout"][number - 1]
                layout[number - 1] = original
            ai_sections = [number for number in ai_sections if number not in (1, 6, 7)]
        for section in layout:
            for claim in section["claims"]:
                cited.update(claim.get("sources", []))
        data.update({
            "layout": layout,
            "narrative_audit": audit,
            "ai_section_numbers": ai_sections if module == "all_in_one" else [],
            "ai_evidence_section_numbers": [
                s["number"] for s in layout if s["number"] in ai_sections
                and any(c["sources"] for c in s["claims"])
            ] if module == "all_in_one" else [],
            "narrative_provider": {
                "GeminiClient": "gemini", "OpenAIClient": "openai", "GroqClient": "groq",
            }.get(getattr(llm, "narrative_provider", type(llm).__name__), "external_ai") if module == "all_in_one" else None,
            "narrative": [],
            "references": [reference for source_id, reference in existing_refs.items()
                           if source_id in cited],
            "generation_mode": ("external_gemini_only"
                                if require_all_sections and module == "all_in_one" and ai_sections == list(range(1, 8))
                                else "local_with_external_ai_narrative" if generated_any else "local_only"),
            "external_request_attempted": True,
        })
        validated = PublicReport.model_validate(data)
        if find_numbers(validated.model_dump(mode="json")):
            raise ValueError("generated report did not pass score-free validation")
        return validated.model_dump(mode="json")
    except FullNarrativeError:
        raise
    except Exception as error:
        code = str(error) if isinstance(error, NarrativeValidationError) else "schema_or_consistency"
        logger.warning("narrative validation rejected kind=%s code=%s", type(error).__name__, code)
        failure = FullNarrativeError(request_attempted=True, reason="validation_failed")
        failure.validation_code = code
        raise failure from None
