"""Regression coverage for safe partial Gemini narratives and synthetic context."""
import json
from types import SimpleNamespace
from unittest.mock import patch

from modules.reporting import _add_reported_experiences
from mh_report.generation.full_report import SECTION_TITLES, generate_full_report
from mh_report.generation.llm import GeminiClient


def test_explicit_text_themes_are_separate_from_model_labels():
    report = {"layout": [{"claims": []} for _ in SECTION_TITLES]}
    _add_reported_experiences(report, ["hearing voices", "sleep difficulties"])
    assert "hearing voices" in report["layout"][2]["claims"][0]["text"]
    assert "sleep" in report["layout"][4]["claims"][0]["text"]
    assert report["layout"][2]["claims"][0]["sources"] == []


def test_invalid_gemini_claim_is_discarded_while_valid_claim_is_used():
    class Client:
        discard_invalid_claims = True

        def generate_json(self, system, prompt):
            sections = [{"title": title, "claims": []} for title in SECTION_TITLES]
            sections[0]["claims"] = [
                {"text": "You have bipolar disorder.", "assessment_result": True},
                {"text": "The screening has limitations.", "assessment_result": True},
            ]
            return json.dumps({"sections": sections})

    retriever = SimpleNamespace(search=lambda *a, **kw: SimpleNamespace(passages=[]))
    with patch("mh_report.generation.full_report.check_claim", side_effect=lambda text, *_:
               ["unsafe"] if "you have" in text.lower() else []):
        report = generate_full_report(module="all_in_one", assessment_facts={"available": True},
                                      context_answers={}, retriever=retriever, llm=Client())
    assert report["generation_mode"] == "local_with_external_ai_narrative"
    assert len(report["sections"][0]["claims"]) == 1
    assert "bipolar disorder" not in str(report["sections"][0]["claims"])


def test_gemini_retries_only_transient_http_errors():
    import urllib.error
    import io
    failure = urllib.error.HTTPError("https://example.invalid", 503, "unavailable", {}, None)
    reply = io.BytesIO(b'{"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":"{}"}]}}]}')
    with patch("urllib.request.urlopen", side_effect=[failure, reply]) as send, patch("time.sleep"):
        assert GeminiClient(api_key="synthetic-key").generate_json("system", "prompt") == "{}"
    assert send.call_count == 2


def test_gemini_quota_error_is_not_retried():
    import urllib.error
    from unittest.mock import call

    failure = urllib.error.HTTPError("https://example.invalid", 429, "quota", {}, None)
    with patch("urllib.request.urlopen", side_effect=failure) as send, patch("time.sleep") as sleep:
        try:
            GeminiClient(api_key="synthetic-key").generate_json("system", "prompt")
        except Exception as error:
            assert getattr(error, "reason", None) == "provider_quota_error"
        else:
            raise AssertionError("Expected Gemini quota error")
    assert send.call_count == 1
    sleep.assert_not_called()
