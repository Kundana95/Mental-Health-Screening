"""Opt-in external LLM for real data: off by default, strict, adults only, minimal prompt."""
import re

import pytest
from pydantic import ValidationError

from mh_report.adapter import UnifiedInput
from test_generation import FakeLLM, retriever  # noqa: F401 (fixture)
from test_public import payload, run, visible_text

CONTEXT = {"sleep_quality": "Poor", "stress_level": "High", "alcohol_frequency": "3 or more times a week",
           "tobacco_use": "Daily", "current_status": "Student"}


def test_default_is_no_consent_so_nothing_changes_for_existing_callers():
    assert UnifiedInput.model_validate(payload()).external_llm_consent is False


@pytest.mark.parametrize("bad", ["yes", "true", 1, 0, "on", None])
def test_consent_must_be_a_real_boolean(bad):
    with pytest.raises(ValidationError):
        UnifiedInput.model_validate(payload(external_llm_consent=bad))


def test_real_data_without_consent_never_reaches_external_llm(retriever):  # noqa: F811
    llm = FakeLLM(external=True)
    r = run(retriever, llm, data_origin="real")
    assert llm.prompts == [] and r.narrative == [] and r.status == "complete"


def test_real_data_with_consent_uses_external_llm_for_adults(retriever):  # noqa: F811
    llm = FakeLLM(external=True)
    r = run(retriever, llm, data_origin="real", external_llm_consent=True)
    assert llm.prompts and r.narrative
    assert [s.number for s in r.layout] == list(range(1, 8))


@pytest.mark.parametrize("age_group", ["Under 18", "Prefer not to say"])
def test_consent_is_ignored_for_minors_and_unknown_age(retriever, age_group):  # noqa: F811
    llm = FakeLLM(external=True)
    r = run(retriever, llm, data_origin="real", external_llm_consent=True, age_group=age_group)
    assert llm.prompts == []
    if age_group == "Under 18":
        assert r.status == "not_available" and not r.results


def test_consent_does_not_apply_to_a_local_or_absent_llm(retriever):  # noqa: F811
    r = run(retriever, None, data_origin="real", external_llm_consent=True)
    assert r.narrative == [] and r.status == "complete"


def test_synthetic_data_is_unchanged_by_the_flag(retriever):  # noqa: F811
    a, b = FakeLLM(external=True), FakeLLM(external=True)
    run(retriever, a)
    run(retriever, b, external_llm_consent=True)
    assert a.prompts and b.prompts


def test_what_is_sent_with_consent_is_minimal(retriever):  # noqa: F811
    llm = FakeLLM(external=True)
    run(retriever, llm, data_origin="real", external_llm_consent=True,
        context_answers=CONTEXT, assessment_id="ID-SECRET-9001")
    prompt = " ".join(llm.prompts)
    for secret in ("ID-SECRET-9001", "18–24", "Poor", "alcohol", "tobacco", "Student"):
        assert secret.lower() not in prompt.lower(), secret
    for slot, facts in re.findall(r"### SLOT (\S+)\n.*?Facts[^:]*: ([^\n]*)", prompt, re.S):
        assert not re.search(r"\d", re.sub(r"(?:PHQ|GAD)-\d", "", facts)), (slot, facts)


def test_item_nine_safety_does_not_depend_on_consent_or_llm(retriever):  # noqa: F811
    urgent = [0] * 8 + [1]
    for kwargs in ({}, {"external_llm_consent": True}):
        llm = FakeLLM(external=True)
        r = run(retriever, llm, data_origin="real", phq9_responses=urgent, **kwargs)
        assert r.safety.urgent
        assert "suicid" not in " ".join(llm.prompts).lower().split("passages")[0]


def test_consented_output_is_still_score_free(retriever):  # noqa: F811
    from mh_report.public import find_numbers
    r = run(retriever, FakeLLM(external=True), data_origin="real", external_llm_consent=True)
    assert find_numbers(r.model_dump()) == []


# ---------- Groq client and provider choice, against a local server ----------

import http.server
import json
import threading

from mh_report.generation.llm import GroqClient, LLMError, make_client


@pytest.fixture
def groq_server(monkeypatch):
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    seen, answer = {}, {"status": 200, "body": {
        "choices": [{"finish_reason": "stop", "message": {"content": "{\"sections\": []}"}}]}}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            seen.update(path=self.path, headers={k.lower(): v for k, v in self.headers.items()},
                        body=json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(answer["status"])
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(answer["body"]).encode())

        def log_message(self, *args):
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/openai/v1", seen, answer
    httpd.shutdown()


def test_groq_request_shape_and_key_handling(groq_server):
    url, seen, _ = groq_server
    client = GroqClient(model="m", api_key="KEY-12345", base_url=url)
    assert client.external and client.generate_json("SYS", "PROMPT") == '{"sections": []}'
    assert seen["path"] == "/openai/v1/chat/completions" and "KEY-12345" not in seen["path"]
    assert seen["headers"]["authorization"] == "Bearer KEY-12345"
    assert seen["body"]["messages"][0] == {"role": "system", "content": "SYS"}
    assert seen["body"]["response_format"] == {"type": "json_object"}


@pytest.mark.parametrize("status,body", [
    (401, {"error": "KEY-12345 invalid"}), (429, {}), (200, {"choices": []}),
    (200, {"choices": [{"finish_reason": "length", "message": {"content": "x"}}]}),
    (200, {"choices": [{"finish_reason": "stop", "message": {"content": " "}}]}),
])
def test_groq_errors_never_leak_the_key(groq_server, status, body):
    url, _, answer = groq_server
    answer.update(status=status, body=body)
    with pytest.raises(LLMError) as error:
        GroqClient(model="m", api_key="KEY-12345", base_url=url).generate_json("s", "p")
    assert "KEY-12345" not in str(error.value)


def test_missing_groq_key_is_an_llm_error(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(LLMError, match="GROQ_API_KEY"):
        GroqClient().generate_json("s", "p")


def test_make_client_chooses_by_name_and_refuses_unknown(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert make_client() is None and make_client("none") is None
    assert make_client("groq").name and make_client("gemini").external
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    assert isinstance(make_client(), GroqClient)
    with pytest.raises(LLMError):
        make_client("openai-typo")


def test_groq_down_falls_back_to_the_deterministic_report(retriever):  # noqa: F811
    client = GroqClient(api_key="k", base_url="http://127.0.0.1:9", timeout=2)
    r = run(retriever, client, external_llm_consent=True)
    assert r.status == "complete" and [s.number for s in r.layout] == list(range(1, 8))
