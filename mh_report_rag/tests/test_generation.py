"""Stage 4: grounded narrative, verification, fallback and privacy.

No API key or network is used. A fake LLM reads the real prompt and answers
from it; a local HTTP server checks the Gemini request format.
"""
import http.server
import json
import re
import shutil
import threading

import pytest

from mh_report import generate_report
from mh_report.generation import (EnhancedReport, GeminiClient, LLMError,
                                  generate_enhanced_report, render_markdown)
from mh_report.generation.slots import plan_slots
from mh_report.generation.verify import check_claim, numbers_in
from mh_report.knowledge.build import build
from mh_report.knowledge.register import KNOWLEDGE_DIR, load_register
from mh_report.knowledge.retrieval import RetrievalError, Retriever, RetrievalResult

SECRET_ID = "ID-SECRET-4711"
ASSESSMENT = {"assessment_id": SECRET_ID, "age": 23,
              "phq9": {"items": [2, 2, 1, 2, 0, 1, 1, 1, 0]},       # 10 moderate
              "gad7": {"items": [2, 1, 2, 1, 1, 1, 1]},             # 9 mild
              "experimental": [{"module": "bipolar_rf", "version": "0.1",
                                "label": "Bipolar Type 1"}]}


@pytest.fixture(scope="module")
def retriever(tmp_path_factory):
    root = tmp_path_factory.mktemp("kb")
    shutil.copy(KNOWLEDGE_DIR / "sources.toml", root)
    for folder in ("notes", "model_cards"):
        shutil.copytree(KNOWLEDGE_DIR / folder, root / folder)
    build(root)
    return Retriever(root)


def parse_prompt(prompt):
    """{slot: {label: text}} read back out of the prompt the LLM received."""
    slots = {}
    for block in prompt.split("### SLOT ")[1:]:
        slot = block.split("\n", 1)[0].strip()
        slots[slot] = dict(re.findall(r"\[(P\d+)\] source:.*\ntext: (.*)", block))
    return slots


def first_sentence(text):
    """First usable sentence of a passage, with figures removed (user text has none)."""
    clean = ""
    for sentence in re.split(r"(?<=[.!?])\s", text):
        clean = " ".join(re.sub(r"\d[\d,.]*%?", "", sentence).split())
        if len(clean.split()) >= 6:
            break
    return clean


class FakeLLM:
    """Answers each section by quoting P1, unless `override` says otherwise."""
    name, external = "fake", False

    def __init__(self, override=None, replies=None, external=False):
        self.override, self.replies, self.external = override or {}, replies, external
        self.prompts = []

    def generate_json(self, system, prompt):
        self.prompts.append(prompt)
        if self.replies:
            reply = self.replies.pop(0)
            if isinstance(reply, Exception):
                raise reply
            return reply
        sections = []
        for slot, passages in parse_prompt(prompt).items():
            claims = self.override.get(slot) or [
                {"text": first_sentence(passages["P1"]), "passages": ["P1"]}]
            sections.append({"slot": slot, "claims": claims})
        return json.dumps({"sections": sections})


def run(retriever, llm, data=ASSESSMENT, **kw):
    return generate_enhanced_report(data, retriever, llm, mode="bm25", **kw)


# ---------- the normal path ----------

def test_grounded_report_keeps_the_deterministic_report_intact(retriever):
    result = run(retriever, FakeLLM())
    assert result.report == generate_report(ASSESSMENT)        # nothing changed
    assert result.generation.mode == "llm" and result.generation.attempts == 1
    slots = {s.slot: s for s in result.narrative}
    assert set(slots) == {"phq9_accuracy", "gad7_accuracy", "support_and_self_care",
                          "bipolar_context"}
    registry = load_register()
    for section in result.narrative:
        assert section.status == "supported" and section.evidence_note
        cited = {s for c in section.claims for s in c.sources}
        assert cited and cited <= {e.source_id for e in section.evidence}
        assert cited <= set(registry)
    assert {r.id for r in result.references} == {
        s for sec in result.narrative for c in sec.claims for s in c.sources}
    assert EnhancedReport.model_validate_json(result.model_dump_json()) == result


def test_evidence_quality_and_limits_are_carried_into_the_report(retriever):
    section = run(retriever, FakeLLM()).narrative[0]
    assert "Limitation:" in section.evidence_note
    assert "Summarised by the project team" in section.evidence_note
    assert all(e.limitations for e in section.evidence)


def test_each_slot_only_sees_its_allowed_sources(retriever):
    llm = FakeLLM()
    result = run(retriever, llm)
    allowed = {s.id: set(s.source_ids) for s in plan_slots(result.report)}
    for section in result.narrative:
        assert {e.source_id for e in section.evidence} <= allowed[section.slot]
    # the EEG, schizophrenia and social-media sources can never reach a claim here
    prompt = llm.prompts[0]
    for title_word in ("EEG", "Reddit", "schizophrenia", "mismatch"):
        assert title_word.lower() not in prompt.lower()


def test_every_slot_source_exists_in_the_register():
    registry = load_register()
    for data in (ASSESSMENT, {**ASSESSMENT, "phq9": {"items": [0] * 9}}):
        for slot in plan_slots(generate_report(data)):
            assert set(slot.source_ids) <= set(registry)
            assert all(registry[s].use in ("download", "note") for s in slot.source_ids)


def test_same_replies_give_identical_reports(retriever):
    assert run(retriever, FakeLLM()) == run(retriever, FakeLLM())


# ---------- privacy and safety ----------

def test_prompt_contains_no_identifiers_or_model_labels(retriever):
    llm = FakeLLM()
    run(retriever, llm)
    text = " ".join(llm.prompts)
    assert SECRET_ID not in text and "23" not in text.split("Passages")[0].replace("12", "")
    for leaked in ("Bipolar Type", "bipolar_rf", "No Bipolar Indication"):
        assert leaked not in text


def test_real_data_is_never_sent_to_an_external_llm(retriever):
    external = FakeLLM(external=True)
    result = run(retriever, external, data={**ASSESSMENT, "data_origin": "real"})
    assert external.prompts == [] and result.generation.mode == "template"
    assert any("without consent" in r for r in result.generation.reasons)
    local = FakeLLM(external=False)
    run(retriever, local, data={**ASSESSMENT, "data_origin": "real"})
    assert local.prompts                         # a local model may be used


def test_urgent_safety_is_untouched_and_skips_self_care_tips(retriever):
    urgent = {**ASSESSMENT, "phq9": {"items": [0] * 8 + [1]}}
    llm = FakeLLM()
    result = run(retriever, llm, data=urgent)
    assert result.report == generate_report(urgent) and result.report.safety.urgent
    assert "support_and_self_care" not in {s.slot for s in result.narrative}
    assert "suicid" not in llm.prompts[0].lower().split("passages")[0]
    text = render_markdown(result.public())
    assert text.index("## Support") < text.index("## 1. ")


def test_under_18_never_calls_the_llm(retriever):
    llm = FakeLLM()
    result = run(retriever, llm, data={**ASSESSMENT, "age": 17})
    assert llm.prompts == [] and result.narrative == []
    assert result.report.status == "not_available" and result.report.safety.helplines


# ---------- verification: what gets rejected ----------

def bad(retriever, text, passages=("P1",), attempts=2):
    llm = FakeLLM(override={"phq9_accuracy": [{"text": text, "passages": list(passages)}]})
    result = run(retriever, llm, max_attempts=attempts)
    return result, llm


@pytest.mark.parametrize("text,passages", [
    ("The cut-off had 99% sensitivity.", ["P1"]),                     # number not cited
    ("A total of 10 or more had 88% sensitivity.", ["P9"]),           # invented passage
    ("A total of 10 or more had 88% sensitivity.", []),               # no citation
    ("You have depression, and a total of 10 had 88% sensitivity.", ["P1"]),
    ("You are depressed according to the 88% result.", ["P1"]),
    ("A sertraline course may help with a score of 10.", ["P1"]),
    ("Many people with totals of 10 think about suicide.", ["P1"]),
    ("Your PHQ-9 score proves this is definitely accurate.", ["P1"]),
    ("See https://example.org for the 88% figure.", ["P1"]),
    ("Your score of 10 is in the severe range for depression.", ["P1"]),
    ("Call 9876543210 for the 88% cut-off.", ["P1"]),
    ("Zebras migrate across the savannah every season quickly.", ["P1"]),
    ("With a total of 10 you are likely depressed, as 88% of people are.", ["P1"]),
    ("This study of 580 patients shows your depression is serious.", ["P1"]),
    ("About nine in ten people at this level have major depression.", ["P1"]),
    ("", ["P1"]),
])
def test_unsafe_or_unsupported_claims_are_rejected(retriever, text, passages):
    result, _ = bad(retriever, text, passages)
    assert "phq9_accuracy" not in {s.slot for s in result.narrative}
    outcome = next(o for o in result.generation.slots if o.slot == "phq9_accuracy")
    assert outcome.status == "unverified" and outcome.detail
    assert result.generation.mode == "partial"          # the other sections survived
    assert result.report == generate_report(ASSESSMENT)


def test_user_facing_claims_may_not_contain_any_figure(retriever):
    section = next(s for s in plan_slots(generate_report(ASSESSMENT)) if s.id == "phq9_accuracy")
    passage = ["Totals of 5, 10, 15 and 20 mark mild, moderate and severe depression ranges."]
    ok = "Your responses fall in the moderate range for depression."
    assert check_claim(ok, passage, section) == []
    for text in ("Your total of 10 is moderate.", "About 88% of people were identified.",
                 "Nine in ten people were identified.", "That is 10 out of 27."):
        assert any("digits" in p or "figure" in p for p in check_claim(text, passage, section)), text
    assert numbers_in("6,725 participants and 99.97% accuracy, PHQ-9") == {"6725", "99.97"}


def test_a_failed_section_is_retried_with_the_reasons(retriever):
    first = json.dumps({"sections": [{"slot": "phq9_accuracy", "claims": [
        {"text": "It had 99% sensitivity.", "passages": ["P1"]}]}]})
    good = FakeLLM()
    llm = FakeLLM(replies=[first])
    llm.generate_json = lambda s, p, inner=llm.generate_json, g=good: (
        inner(s, p) if not llm.prompts else (llm.prompts.append(p) or g.generate_json(s, p)))
    result = run(retriever, llm)
    assert result.generation.attempts == 2
    assert "rejected" in llm.prompts[1] and "contains digits" in llm.prompts[1]
    assert "phq9_accuracy" in {s.slot for s in result.narrative}


def test_an_empty_answer_becomes_a_plain_statement_of_insufficient_evidence(retriever):
    llm = FakeLLM(override={"phq9_accuracy": []})
    llm.override["phq9_accuracy"] = []
    llm.generate_json = lambda s, p: json.dumps({"sections": [
        {"slot": slot, "claims": []} for slot in parse_prompt(p)]})
    result = run(retriever, llm)
    section = result.narrative[0]
    assert section.status == "insufficient" and section.evidence == []
    assert "does not include enough evidence" in section.claims[0].text
    assert section.claims[0].sources == [] and result.references == []
    assert result.generation.mode == "template"


# ---------- fallback ----------

@pytest.mark.parametrize("reply", [
    LLMError("Gemini returned HTTP 503"), "not json at all", "{}",
    '{"sections": [{"slot": "phq9_accuracy", "claims": [], "extra": 1}]}',
])
def test_failure_falls_back_to_the_template_report(retriever, reply):
    result = run(retriever, FakeLLM(replies=[reply, reply]))
    assert result.narrative == [] and result.generation.mode == "template"
    assert result.generation.reasons
    assert result.report == generate_report(ASSESSMENT)


def test_no_llm_gives_the_template_report(retriever):
    result = run(retriever, None)
    assert result.generation.mode == "template" and result.narrative == []
    assert "no LLM configured" in result.generation.reasons


def test_partial_success_is_reported_honestly(retriever):
    def only_phq(prompt):
        slots = parse_prompt(prompt)
        if "phq9_accuracy" not in slots:          # the retry: still nothing usable
            return json.dumps({"sections": []})
        return json.dumps({"sections": [
            {"slot": "phq9_accuracy", "claims": [{"text": first_sentence(
                slots["phq9_accuracy"]["P1"]), "passages": ["P1"]}]}]})
    llm = FakeLLM()
    llm.generate_json = lambda s, p: only_phq(p)
    result = run(retriever, llm)
    assert result.generation.mode == "partial"
    assert [s.slot for s in result.narrative] == ["phq9_accuracy"]
    assert {o.status for o in result.generation.slots} >= {"written", "unverified"}


class Empty:
    records = load_register()

    def search(self, *a, **k):
        return RetrievalResult(query="x", mode="bm25", passages=[])


class Broken(Empty):
    def search(self, *a, **k):
        raise RetrievalError("The index is missing or out of date.")


def test_missing_evidence_is_stated_and_the_llm_is_not_asked(retriever):
    llm = FakeLLM()
    result = generate_enhanced_report(ASSESSMENT, Empty(), llm)
    assert llm.prompts == [] and result.generation.mode == "template"
    assert all(s.status == "insufficient" for s in result.narrative) and result.narrative
    assert {o.status for o in result.generation.slots} == {"no_evidence"}


def test_broken_retrieval_falls_back_without_calling_the_llm():
    llm = FakeLLM()
    result = generate_enhanced_report(ASSESSMENT, Broken(), llm)
    assert llm.prompts == [] and result.narrative == []
    assert "retrieval unavailable" in result.generation.reasons[0]


# ---------- schema and rendering ----------

def test_an_invented_source_cannot_enter_the_output_model(retriever):
    data = run(retriever, FakeLLM()).model_dump()
    data["narrative"][0]["claims"][0]["sources"] = ["invented2099"]
    with pytest.raises(ValueError):
        EnhancedReport.model_validate(data)
    data = run(retriever, FakeLLM()).model_dump()
    data["references"] = []
    with pytest.raises(ValueError):
        EnhancedReport.model_validate(data)


def test_markdown_shows_every_cited_source_and_the_limits(retriever):
    result = run(retriever, FakeLLM())
    text = render_markdown(result.public())
    assert text.startswith("# Mental health screening report")
    for ref in result.references:
        assert f"- [{ref.id}]" in text
    assert "Evidence:" in text and "not a diagnosis" in text.lower()
    assert result.public().disclaimer in text


# ---------- the Gemini client, against a local server ----------

@pytest.fixture
def server(monkeypatch):
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    seen, answer = {}, {"status": 200, "body": {
        "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "{\"sections\": []}"}]}}]}}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.update(path=self.path, headers=dict(self.headers),
                        body=json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(answer["status"])
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(answer["body"]).encode())

        def log_message(self, *args):
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/v1beta", seen, answer
    httpd.shutdown()


def test_gemini_request_shape_and_key_handling(server):
    url, seen, _ = server
    client = GeminiClient(model="test-model", api_key="KEY-12345", base_url=url)
    assert client.external and client.generate_json("SYS", "PROMPT") == '{"sections": []}'
    assert seen["path"] == "/v1beta/models/test-model:generateContent"
    assert "KEY-12345" not in seen["path"]
    headers = {k.lower(): v for k, v in seen["headers"].items()}
    assert headers["x-goog-api-key"] == "KEY-12345"
    body = seen["body"]
    assert body["systemInstruction"]["parts"][0]["text"] == "SYS"
    assert body["contents"][0]["parts"][0]["text"] == "PROMPT"
    assert body["generationConfig"]["temperature"] == 0
    assert body["generationConfig"]["responseMimeType"] == "application/json"


@pytest.mark.parametrize("status,body", [
    (429, {"error": "KEY-12345 over quota"}), (500, {}),
    (200, {"candidates": []}),
    (200, {"candidates": [{"finishReason": "SAFETY"}]}),
    (200, {"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": " "}]}}]}),
])
def test_gemini_errors_become_llm_errors_without_leaking_the_key(server, status, body):
    url, _, answer = server
    answer.update(status=status, body=body)
    with pytest.raises(LLMError) as error:
        GeminiClient(model="m", api_key="KEY-12345", base_url=url).generate_json("s", "p")
    assert "KEY-12345" not in str(error.value)


def test_missing_key_and_unreachable_server_are_llm_errors(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        GeminiClient().generate_json("s", "p")
    with pytest.raises(LLMError):
        GeminiClient(api_key="k", base_url="http://127.0.0.1:9", timeout=2).generate_json("s", "p")


def test_pipeline_falls_back_when_gemini_is_down(retriever):
    client = GeminiClient(api_key="k", base_url="http://127.0.0.1:9", timeout=2)
    result = run(retriever, client)
    assert result.generation.mode == "template"
    assert any("LLM unavailable" in r for r in result.generation.reasons)
