"""Adapter between Mindful's canonical assessment results and Stage 4 reports."""

from functools import lru_cache
import logging
import os
import re
from pathlib import Path
import sys


_ENGINE_DIRECTORY = Path(__file__).resolve().parents[1] / "mh_report_rag"
if str(_ENGINE_DIRECTORY) not in sys.path:
    sys.path.insert(0, str(_ENGINE_DIRECTORY))

# Initialize the engine's generation package before importing public.py. This is
# the package's existing import order and avoids a circular import via render.py.
import mh_report.generation  # noqa: E402,F401
from mh_report.generation import make_client  # noqa: E402
from mh_report.generation.llm import GeminiClient, LLMError  # noqa: E402
from mh_report.knowledge.retrieval import Retriever  # noqa: E402
from mh_report.public import find_numbers  # noqa: E402
from mh_report.public import PublicReport  # noqa: E402
from mh_report.service import generate_public_report as _generate_public_report  # noqa: E402

logger = logging.getLogger(__name__)


class ReportGenerationError(RuntimeError):
    """A required external report could not be produced safely."""

    def __init__(self, reason: str, validation_code: str | None = None):
        super().__init__(reason)
        self.reason = reason
        self.validation_code = validation_code


def get_llm_provider():
    """Return the configured provider name without exposing credentials."""
    provider = os.environ.get("LLM_PROVIDER", "none").strip().lower()
    return provider if provider in {"none", "gemini", "groq", "openai"} else "none"


def get_llm_configuration():
    """Expose provider name and key readiness, never the key itself."""
    provider = get_llm_provider()
    key_name = {"gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY",
                "openai": "OPENAI_API_KEY"}.get(provider)
    return {"provider": provider, "enabled": bool(key_name and os.environ.get(key_name, "").strip())}


@lru_cache(maxsize=1)
def _get_retriever():
    """Reuse local retrieval; hybrid requires an existing local index and BGE cache."""
    from mh_report.knowledge.build import build as build_knowledge
    from mh_report.knowledge.register import KNOWLEDGE_DIR

    passages = KNOWLEDGE_DIR / "build" / "chunks.jsonl"
    if not passages.exists():
        # The package intentionally excludes generated indexes from Git.
        # Build only from its registered local notes/documents; no network access.
        build_knowledge()
    if os.environ.get("MINDFUL_RETRIEVAL_MODE", "bm25").lower() == "hybrid":
        try:
            from mh_report.knowledge.index import load_embedder
            return Retriever(embedder=load_embedder(download=False))
        except Exception as error:
            logger.warning("local hybrid retrieval unavailable kind=%s; using BM25", type(error).__name__)
    return Retriever(embedder=None)


def build_screening_report(
    *,
    report_mode,
    phq9_responses,
    gad7_responses,
    context_answers,
    canonical_results,
    bipolar_category=None,
    experimental_outputs=None,
    external_llm_consent=False,
    report_context=None,
    submitted_text=None,
):
    """Return Stage 4's public report after checking it against app results.

    Every web submission is marked real. The existing engine applies its strict
    known-adult and explicit-consent gate before any external call; deterministic
    safety remains independent of generated text.
    """
    strict_llm = report_mode == "all_in_one"
    if strict_llm:
        age_group = context_answers.get("age_group")
        eligible_adult = age_group in {"18–24", "25–34", "35–44", "45 and above"}
        if eligible_adult and external_llm_consent is not True:
            raise ReportGenerationError("consent_required")

    payload = {
        "report_mode": report_mode,
        "data_origin": "real",
        "external_llm_consent": external_llm_consent,
        "assessment_id": "mindful_assessment",
        "age_group": context_answers["age_group"],
        "phq9_responses": phq9_responses,
        "gad7_responses": gad7_responses,
        "context_answers": {**context_answers, **(report_context or {})},
        "canonical": canonical_results,
    }
    if bipolar_category is not None:
        payload["bipolar_category"] = bipolar_category

    retriever = _get_retriever()
    report = _generate_public_report(
        payload,
        retriever,
        llm=None,
        retrieval_mode="bm25",
    )
    public_data = report.model_dump(mode="json")
    if strict_llm and public_data["status"] == "not_available":
        # Keep the report engine's under-18 support-only response. No external
        # request or interpreted report is produced for an ineligible age.
        return public_data
    if report_mode == "all_in_one" and public_data["status"] == "complete":
        from modules.combined_narrative import compose_combined_local
        from modules.report_themes import broader_reported_themes
        public_data = compose_combined_local(
            public_data, phq=phq9_responses, gad=gad7_responses,
            context={**context_answers, **(report_context or {})},
            themes=broader_reported_themes(submitted_text),
        )
        public_data["combined_narrative"] = True
    age_group = context_answers.get("age_group")
    known_adult = age_group in {"18–24", "25–34", "35–44", "45 and above"}
    logger.info("external report gate mode=%s consent=%s eligible_age=%s provider=%s configured=%s",
                report_mode, bool(external_llm_consent), known_adult,
                get_llm_configuration()["provider"], get_llm_configuration()["enabled"])
    if external_llm_consent and known_adult and public_data["status"] == "complete":
        config = get_llm_configuration()
        if not config["enabled"] or (strict_llm and config["provider"] != "gemini"):
            public_data["external_fallback_reason"] = "not_configured"
            return _all_in_one_ai_unavailable(public_data) if strict_llm else public_data
        try:
            llm = make_client()
        except LLMError as error:
            logger.warning("external narrative provider unavailable (error_type=%s)", type(error).__name__)
            public_data["external_fallback_reason"] = "setup_failed"
            llm = None
        if strict_llm and isinstance(llm, GeminiClient):
            llm.timeout = min(llm.timeout, 90)
            llm.max_attempts = 1
            llm.retry_validation = False
        if llm is not None and llm.external:
            try:
                from mh_report.generation.full_report import FullNarrativeError, generate_full_report
                from mh_report.instruments import GAD7, PHQ9, RESPONSES

                questionnaire_facts = []
                for title, instrument, answers, key in (
                    ("depression-related", PHQ9, phq9_responses, "phq9"),
                    ("anxiety-related", GAD7, gad7_responses, "gad7"),
                ):
                    result = canonical_results.get(key)
                    if not result:
                        continue
                    reported = [
                        f"{instrument.symptoms[index]} ({RESPONSES[value].lower()})"
                        for index, value in enumerate(answers)
                        if value > 0 and not (instrument is PHQ9 and index == 8)
                    ]
                    questionnaire_facts.append({
                        "area": title, "interpretation": result["severity"],
                        "reported_experiences": reported,
                    })
                context_for_llm = {
                    key: value for key, value in {**context_answers, **(report_context or {})}.items()
                    if key in {
                        "current_status", "sleep_duration", "sleep_quality", "stress_level",
                        "physical_activity", "emotional_support", "assessment_reason",
                        "perceived_daily_impact", "support_preference",
                    } and value and value != "Prefer not to say"
                }
                facts = {
                    "questionnaire_results": questionnaire_facts,
                    "experimental_categories": experimental_outputs or {},
                    "limitations": list(public_data["limitations"]),
                }
                if strict_llm:
                    facts["self_reported_text_themes"] = broader_reported_themes(submitted_text)
                    # Send only the text classifications, with no raw text, scores or EEG data.
                    facts["experimental_categories"] = {
                        key: value for key, value in (experimental_outputs or {}).items()
                        if key in {"multi_category_text", "schizophrenia_text"}
                    }
                try:
                    generated = generate_full_report(
                        public_data, module=report_mode, assessment_facts=facts,
                        context_answers=context_for_llm, retriever=retriever, llm=llm,
                        require_all_sections=strict_llm,
                    )
                    if strict_llm and (
                        generated.get("narrative_provider") != "gemini"
                        or generated.get("generation_mode") not in {
                            "external_gemini_only", "local_with_external_ai_narrative",
                        }
                        or not generated.get("ai_section_numbers")
                    ):
                        raise FullNarrativeError(
                            request_attempted=generated.get("external_request_attempted", False),
                            reason=generated.get("external_fallback_reason") or "validation_failed",
                        )
                    public_data = generated
                    logger.info("external report finished mode=%s fallback=%s",
                                public_data.get("generation_mode"), public_data.get("external_fallback_reason"))
                    for entry in public_data.get("narrative_audit", []):
                        logger.info("narrative section=%s accepted=%s rejected=%s codes=%s",
                                    entry["section"], entry["accepted"], entry["rejected"],
                                    ",".join(entry["rejection_codes"]))
                except FullNarrativeError as error:
                    logger.warning("external narrative fell back reason=%s validation_code=%s",
                                   error.reason, getattr(error, "validation_code", None))
                    public_data["external_request_attempted"] = error.request_attempted
                    public_data["external_fallback_reason"] = error.reason
            except Exception as error:
                logger.warning("external narrative setup failed (error_type=%s)", type(error).__name__)
                public_data["external_fallback_reason"] = "setup_failed"

    if strict_llm and public_data["generation_mode"] == "local_only":
        return _all_in_one_ai_unavailable(public_data)

    if strict_llm:
        # Keep the chosen validated or local layout and the deterministic safety block.
        public_data["overview"] = []
        public_data["patterns"] = []
        public_data["next_steps"] = []
        public_data["narrative"] = []
        public_data["experimental"] = []
        for result in public_data.get("results", []):
            result["explanation"] = []
        used_sources = {
            source for section in public_data.get("layout", [])
            for claim in section.get("claims", [])
            for source in claim.get("sources", [])
        }
        public_data["references"] = [
            reference for reference in public_data.get("references", [])
            if reference.get("id") in used_sources
        ]

    if find_numbers(public_data):
        raise RuntimeError("The public report did not pass score-free validation.")
    return public_data


def _all_in_one_ai_unavailable(report):
    reason = report.get("external_fallback_reason")
    message = "AI report unavailable. Your screening results and safety guidance are shown in this report."
    if reason == "provider_quota_error":
        message = "AI report unavailable. Gemini reported a quota or rate limit. Your screening results and safety guidance are shown in this report."
    report["external_fallback_reason"] = {
        "provider_quota_error": "provider_http_error",
        "provider_auth_error": "provider_http_error",
        "model_unavailable": "provider_http_error",
    }.get(reason, reason or "setup_failed")
    report["layout"][0]["claims"].insert(0, {"text": message, "sources": []})
    return PublicReport.model_validate(report).model_dump(mode="json")


def _add_reported_experiences(report, themes):
    """Keep explicitly reported experiences visible even when AI abstains."""
    descriptions = {
        "feeling suspicious": "feeling suspicious",
        "hearing voices": "hearing voices",
        "difficulty trusting others": "finding it difficult to trust others",
        "confusing thoughts": "finding thoughts confusing",
        "pulling away from others": "pulling away from others",
        "sleep difficulties": "having trouble sleeping",
        "effects on studies": "studies being affected",
    }
    phrases = [descriptions[theme] for theme in themes if theme in descriptions]
    if not phrases:
        return
    # Separate the person's description from experimental classifier labels.
    report["layout"][2]["claims"].append({
        "text": "In your own description, you mentioned " + ", ".join(phrases) + ".",
        "sources": [],
    })
    if "effects on studies" in themes:
        report["layout"][3]["claims"].append({
            "text": "You described an effect on your studies. You could note what has been difficult to discuss with a trusted support person.",
            "sources": [],
        })
    if "sleep difficulties" in themes:
        report["layout"][4]["claims"].append({
            "text": "Since you mentioned sleep difficulties, consider noting your sleep pattern and discussing persistent changes with a health professional.",
            "sources": [],
        })
    if "hearing voices" in themes or "feeling suspicious" in themes:
        report["layout"][5]["claims"].append({
            "text": "If these experiences feel distressing or make daily life difficult, a qualified mental health professional can help you explore what support might be useful.",
            "sources": [],
        })


def render_screening_report_markdown(public_data, supplemental_summary=None):
    """Render a score-free, source-list-free copy suitable for a user download.

    Citations and provenance remain in the report engine's internal object; the
    downloadable user report contains the verified prose, not academic source
    lists or retrieval metadata.
    """
    report = PublicReport.model_validate(public_data)
    return _render_user_markdown(report.model_dump(mode="json"), supplemental_summary or [])


def screening_report_for_display(public_data):
    """Remove technical provenance and questionnaire names from browser JSON."""
    report = PublicReport.model_validate(public_data).model_dump(mode="json")
    # Validation diagnostics are for the server only. Section origin remains
    # available to the renderer and print export.
    report.pop("narrative_audit", None)
    if report.get("combined_narrative"):
        report["section_evidence"] = [
            {"section": section["number"], "references": [
                {"title": _display_reference_title(ref["title"], report["mode"]),
                 "url": ref["url"], "year": ref["year"], "limitations": ref["limitations"]}
                for ref in _cited_references(report, {
                    source for claim in section["claims"] for source in claim["sources"]
                })
            ]}
            for section in report["layout"]
            if any(claim["sources"] for claim in section["claims"])
        ]
    for result in report["results"]:
        if result["instrument"] == "PHQ-9":
            result["instrument"] = "depression_related"
            result["heading"] = "Depression-related screening"
        elif result["instrument"] == "GAD-7":
            result["instrument"] = "anxiety_related"
            result["heading"] = "Anxiety-related screening"
        # These detailed result explanations are not rendered; keep their
        # citations out of the public payload.
        result["explanation"] = []
    for section in report.get("narrative", []):
        old_slot = section.get("slot", "")
        section["slot"] = (
            "result_explanation" if old_slot.endswith("_accuracy") else
            "general_recommendations" if old_slot == "support_and_self_care" else
            "professional_context"
        )
        section["heading"] = "Evidence-informed explanation"
        section["evidence"] = []
        section["evidence_note"] = ""
        section["claims"] = [
            claim for claim in section.get("claims", [])
            if not re.search(r"\b(?:PHQ|GAD)[- ]?\d\b", claim.get("text", ""), re.I)
        ]
        if not section["claims"]:
            section["status"] = "insufficient"

    # The UI and Markdown use all seven layout sections, plus these fixed
    # summary claims. References attached only to non-rendered fields are
    # removed so the final bibliography cannot contain orphans.
    visible_claims = (
        report.get("overview", []) + report.get("patterns", []) +
        report.get("next_steps", []) +
        [claim for section in report.get("narrative", [])
         if section.get("status") == "supported" for claim in section.get("claims", [])] +
        [claim for section in report.get("layout", []) for claim in section.get("claims", [])]
    )
    if report.get("combined_narrative"):
        visible_claims = [claim for section in report["layout"] for claim in section["claims"]]
    visible_source_ids = {source for claim in visible_claims for source in claim.get("sources", [])}
    report["references"] = _cited_references(report, visible_source_ids)
    for node in (report.get("overview", []), report.get("patterns", []),
                 report.get("next_steps", []), report.get("layout", []),
                 report.get("narrative", [])):
        _strip_claim_sources(node)
    for note in report.get("experimental", []):
        note["module"] = "experimental_output"
        note["title"] = "Experimental model output"
    report["references"] = [
        {key: value for key, value in reference.items() if key not in {"id", "authors"}}
        | {"title": _display_reference_title(reference["title"], report["mode"])}
        for reference in report["references"]
    ]
    _sanitize_claim_texts(report)
    return report


def _strip_claim_sources(node):
    if isinstance(node, list):
        for item in node:
            _strip_claim_sources(item)
    elif isinstance(node, dict):
        if "text" in node and "sources" in node:
            node["sources"] = []
        for value in node.values():
            _strip_claim_sources(value)


def _display_reference_title(title, mode):
    if mode == "all_in_one":
        return title
    title = re.sub(r"\bPHQ[- ]?9\b", "depression screening measure", title, flags=re.I)
    title = re.sub(r"\bGAD[- ]?7\b", "anxiety screening measure", title, flags=re.I)
    title = re.sub(r"Patient Health Questionnaire[- ]?9", "depression screening measure", title, flags=re.I)
    title = re.sub(r"Generalized Anxiety Disorder[- ]?7", "anxiety screening measure", title, flags=re.I)
    return title


def _cited_references(report, source_ids):
    references = [ref for ref in report["references"] if ref["id"] in source_ids]
    if report["mode"] != "all_in_one":
        return references
    unique = {}
    for ref in references:
        unique.setdefault(ref["url"].rstrip("/") or ref["title"].casefold(), ref)
    return list(unique.values())


def _humanize_claim_sources(node, references):
    if isinstance(node, list):
        for item in node:
            _humanize_claim_sources(item, references)
    elif isinstance(node, dict):
        if "text" in node and "sources" in node:
            by_id = {reference["id"]: reference["title"] for reference in references}
            node["sources"] = list(dict.fromkeys(
                _display_reference_title(by_id[source], "all_in_one")
                if source in by_id else "Evidence source"
                for source in node["sources"]))
        for value in node.values():
            _humanize_claim_sources(value, references)


def _sanitize_claim_texts(node):
    if isinstance(node, list):
        for item in node:
            _sanitize_claim_texts(item)
    elif isinstance(node, dict):
        if isinstance(node.get("text"), str):
            node["text"] = _user_safe_text(node["text"])
        for value in node.values():
            _sanitize_claim_texts(value)


def _user_safe_text(text):
    text = re.sub(r"\bPHQ[- ]?9\b", "depression screening", text, flags=re.I)
    text = re.sub(r"\bGAD[- ]?7\b", "anxiety screening", text, flags=re.I)
    return text.replace("whatever your total score is", "regardless of this result")


def _render_user_markdown(report, supplemental_summary=None):
    """Render all seven public report sections with references kept separate."""
    lines = ["# Mindful screening report", "", "## Support", report["safety"]["message"], ""]
    lines.extend(f"- {item['name']}: {item['number']}" for item in report["safety"]["helplines"])
    lines.append("")
    if report.get("generation_mode") == "external_gemini_only":
        lines.extend(["*All seven narrative sections were generated by Google Gemini after your consent and checked automatically against retrieved evidence and permitted assessment facts. Deterministic safety guidance and screening classifications remain separate. No person reviewed the generated narrative.*", ""])
    elif report.get("generation_mode") == "local_with_external_ai_narrative":
        if report.get("ai_section_numbers") == list(range(1, 8)) and report.get("narrative_provider") == "gemini":
            lines.extend(["*All seven narrative sections were generated by Google Gemini after your consent and checked automatically against retrieved evidence and permitted assessment facts. Deterministic safety guidance and screening classifications remain separate. No person reviewed the generated narrative.*", ""])
        else:
            lines.extend(["*This report includes narrative drafted by an external AI service after consent and checked automatically against retrieved evidence and permitted assessment facts. Other sections may use local guidance. It has not been reviewed by a person.*", ""])
    elif report.get("generation_mode") == "local_with_external_ai_notes":
        lines.extend(["*This report was generated locally and includes supplementary narrative notes drafted by an external AI service after consent. The notes were checked automatically, not by a person.*", ""])
    elif report.get("external_request_attempted"):
        lines.extend(["*This report was generated locally. A request containing the limited summary was attempted after consent; the provider may have received it, but no AI-written notes were included.*", ""])
    else:
        lines.extend(["*This report was generated locally. No external AI service was contacted.*", ""])
    fallback_messages = {
        "not_configured": "External generation was requested but the provider is not configured.",
        "provider_quota_error": "Gemini's report-generation quota is currently unavailable. No All-in-One report was generated; please try again after quota is restored.",
        "provider_http_error": "The provider rejected the request. Check API access, billing and rate limits.",
        "provider_unavailable": "The provider could not be reached. Check the server network connection.",
        "provider_incomplete": "The provider did not complete the response.",
        "provider_refusal": "The provider declined the request.",
        "provider_empty": "The provider returned no usable narrative.",
        "provider_error": "The provider request failed.",
        "validation_failed": "The generated narrative did not pass safety and evidence checks.",
        "setup_failed": "External report initialization failed.",
        "no_accepted_narrative": "The provider returned no narrative that could be included.",
    }
    if report.get("external_fallback_reason") in fallback_messages:
        lines.extend([f"*{fallback_messages[report['external_fallback_reason']]}*", ""])
    def claim_text(claim):
        return _user_safe_text(claim["text"])

    if report["status"] == "not_available":
        lines.extend(claim_text(claim) for claim in report["overview"])
        lines.extend(("", f"*{report['disclaimer']}*"))
        return "\n".join(lines) + "\n"

    if report.get("combined_narrative") or report.get("generation_mode") == "external_gemini_only" or (report.get("generation_mode") == "local_with_external_ai_narrative"
            and report.get("ai_section_numbers")):
        cited = {source for section in report["layout"] for claim in section["claims"] for source in claim["sources"]}
        for section in report["layout"]:
            provider = "Gemini" if report.get("narrative_provider") == "gemini" else "External AI"
            origin = (f"{provider}-generated narrative" if report.get("generation_mode") == "external_gemini_only"
                      else f"{provider}-assisted narrative") if section["number"] in report["ai_section_numbers"] else "Local guidance"
            if section["number"] in report.get("ai_evidence_section_numbers", []):
                origin += " · Evidence linked"
            lines.extend((f"## {section['title']}", "", f"*{origin}*", ""))
            lines.extend(f"- {claim_text(claim)}" for claim in section["claims"])
            if report.get("combined_narrative") and section["number"] != 7:
                source_ids = {source for claim in section["claims"] for source in claim.get("sources", [])}
                evidence = _cited_references(report, source_ids)
                if evidence:
                    lines.append("Sources: " + ", ".join(
                        _display_reference_title(ref["title"], report["mode"])
                        for ref in evidence))
            if section["number"] == 7:
                lines.extend(f"- {item}" for item in report["limitations"])
                references = _cited_references(report, cited) if report["mode"] == "all_in_one" else report["references"]
                for ref in references:
                    title = _display_reference_title(ref["title"], report["mode"])
                    lines.append(f"- [{title}]({ref['url']})")
            lines.append("")
        lines.extend((f"*{report['disclaimer']}*", ""))
        return "\n".join(lines)

    result_claims = []
    for result in report["results"]:
        heading = "Depression-related screening" if result["instrument"] == "PHQ-9" else "Anxiety-related screening"
        result_claims.append({"text": f"{heading}: your responses suggest a {result['band']} range. This is a screening result, not a diagnosis."})
    narrative = [section for section in report.get("narrative", [])
                 if section.get("status") == "supported"]
    result_explanation = [claim for section in narrative
                          if section.get("slot") == "result_explanation"
                          for claim in section.get("claims", [])]
    recommendations = [claim for section in narrative
                       if section.get("slot") == "general_recommendations"
                       for claim in section.get("claims", [])]
    grouped = [
        report["overview"] + report["layout"][0]["claims"],
        result_claims + [{"text": text} for text in (supplemental_summary or [])] +
        report["layout"][1]["claims"] + result_explanation,
        report["patterns"] + report["layout"][2]["claims"],
        report["layout"][3]["claims"],
        report["layout"][4]["claims"] + recommendations,
        report["layout"][5]["claims"] + report["next_steps"],
        report["layout"][6]["claims"] +
        [{"text": note["statement"]} for note in report["experimental"]] +
        [{"text": item} for item in report["limitations"]],
    ]
    seen = set()
    for index, claims in enumerate(grouped):
        unique = []
        for claim in claims:
            key = " ".join(claim["text"].lower().split())
            if key not in seen:
                seen.add(key)
                unique.append(claim)
        grouped[index] = unique
    titles = [
        "Mental Health Assessment Overview",
        "Emotional and Psychological Well-being",
        "Areas of Concern",
        "How These Experiences May Affect Daily Life",
        "Personalized Recommendations",
        "When to Seek Professional Support",
        "Evidence and References",
    ]
    visible_sources = {source for claims in grouped for claim in claims for source in claim.get("sources", [])}
    visible_references = [item for item in report.get("references", []) if item["id"] in visible_sources]
    for index, claims in enumerate(grouped):
        lines.extend((f"## {titles[index]}", ""))
        lines.extend(f"- {claim_text(claim)}" for claim in claims)
        if index == len(grouped) - 1 and visible_references:
            lines.append("")
            for reference in visible_references:
                title = _display_reference_title(reference["title"], report["mode"])
                lines.append(f"- [{title}]({reference['url']})")
        lines.append("")
    lines.extend(("", f"*{report['disclaimer']}*"))
    return "\n".join(lines) + "\n"


def canonical_results_from_assessment(assessment_result):
    """Shape the main app's already-calculated results for Stage 4 parity checks."""
    questionnaires = assessment_result["questionnaire_results"]
    return {
        "phq9": {
            "total_score": questionnaires["PHQ-9"]["total_score"],
            "severity": questionnaires["PHQ-9"]["severity"],
        },
        "gad7": {
            "total_score": questionnaires["GAD-7"]["total_score"],
            "severity": questionnaires["GAD-7"]["severity"],
        },
        "question_9": assessment_result["safety_flags"]["PHQ-9"]["question_9"],
    }
