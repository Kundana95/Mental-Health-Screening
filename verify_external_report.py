"""Verify the All-in-One report with synthetic data. Live calls require --live.

The command prints status only, never assessment text, prompts, keys or reports.
"""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import base64
from pathlib import Path
from unittest.mock import patch
from contextlib import nullcontext

# The report engine is vendored under mh_report_rag in this project.
sys.path.insert(0, str(Path(__file__).resolve().parent / "mh_report_rag"))


def _safe_google_error(error, key):
    """Extract only Google's diagnostic fields, redacting credentials."""
    def clean(value):
        if not isinstance(value, str):
            return None
        value = value.replace(key, "[REDACTED]") if key else value
        value = re.sub(r"AIza[\w-]{15,}|AQ\.[\w.-]{15,}", "[REDACTED]", value)
        value = re.sub(r"(?i)([?&](?:key|api_key)=)[^\s&]+", r"\1[REDACTED]", value)
        return " ".join(value.split())[:500]

    try:
        payload = json.loads(error.read(16384).decode("utf-8"))
        detail = payload.get("error", {}) if isinstance(payload, dict) else {}
        if not isinstance(detail, dict):
            detail = {}
        reasons = [clean(item.get("reason")) for item in detail.get("details", [])
                   if isinstance(item, dict) and isinstance(item.get("reason"), str)]
        return {"http_status": error.code, "google_status": clean(detail.get("status")),
                "google_message": clean(detail.get("message")), "google_reasons": reasons[:5]}
    except (ValueError, UnicodeError, OSError, TypeError):
        return {"http_status": error.code, "google_status": None,
                "google_message": "Google returned no readable JSON error.", "google_reasons": []}


MODELS_URL = "https://generativelanguage.googleapis.com/v1beta/models"


def _redact(value, key, limit=2000):
    """Bound diagnostic text and remove the configured key and common key forms."""
    if not isinstance(value, str):
        return ""
    if key:
        for secret in (key, urllib.parse.quote(key, safe=""), base64.b64encode(key.encode()).decode()):
            value = value.replace(secret, "[REDACTED]")
    value = re.sub(r"AIza[\w-]{12,}|AQ\.[\w.-]{12,}", "[REDACTED]", value)
    value = re.sub(r"(?i)([?&](?:key|api_key|api-key)=)[^\s&\"'<>]+", r"\1[REDACTED]", value)
    value = re.sub(r"(?i)((?:x-goog-api-key|authorization)\s*[:=]\s*)[^\r\n,;<>]+", r"\1[REDACTED]", value)
    return "".join(c if c in "\n\t" or c.isprintable() else " " for c in value)[:limit]


def _models_request(url, key):
    """Read a bounded metadata response. Only selected response headers are exposed."""
    request = urllib.request.Request(url, method="GET", headers={"Accept": "application/json"})
    # Do not forward the credential if a proxy or server redirects the request.
    request.add_unredirected_header("x-goog-api-key", key)
    try:
        try:
            response = urllib.request.urlopen(request, timeout=30)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            status = response.getcode()
            final_url = response.geturl() if hasattr(response, "geturl") else url
            final_host = urllib.parse.urlsplit(final_url).hostname
            headers = response.headers or {}
            safe_headers = {name: _redact(headers.get(name, ""), key, 300)
                            for name in ("Content-Type", "Date", "Server", "Retry-After", "X-Request-Id", "X-Goog-Request-Id")
                            if headers.get(name)}
            raw = response.read(4_000_001)
    except (urllib.error.URLError, OSError, ValueError) as error:
        return None, {"error": "network_error", "error_type": type(error).__name__}
    info = {"http_status": status, "content_type": safe_headers.get("Content-Type"), "headers": safe_headers,
            "redirected": final_url != url, "response_host": _redact(final_host or "", key, 200),
            "https_proxy_configured": bool(urllib.request.getproxies().get("https"))}
    if len(raw) > 4_000_000:
        return None, {**info, "error": "response_too_large"}
    text = raw.decode("utf-8", errors="replace")
    try:
        data = json.loads(text)
    except ValueError:
        return None, {**info, "error": "non_json_response", "response_text": _redact(text, key)}
    if not isinstance(data, dict):
        return None, {**info, "error": "unexpected_json_shape", "response_text": _redact(text, key)}
    if not 200 <= status < 300:
        detail = data.get("error", {})
        if not isinstance(detail, dict):
            detail = {}
        details = detail.get("details") or []
        if not isinstance(details, list):
            details = []
        reasons = [_redact(item.get("reason"), key, 200) for item in details
                   if isinstance(item, dict) and isinstance(item.get("reason"), str)]
        return None, {**info, "error": "google_api_error", "google_status": _redact(detail.get("status"), key, 200),
                      "google_message": _redact(detail.get("message"), key, 500), "google_reasons": reasons[:5]}
    return data, info


def list_gemini_models(key, requested="gemini-3.8-flash"):
    """List every generateContent model, then check the exact returned resource name."""
    key = key or ""
    if not key.strip():
        return {"model_accessible": False, "error": "missing_api_key", "assessment_sent": False}
    # Reject common copy/paste and environment formatting problems locally.
    # Do not assume a specific Google key prefix or reveal the value.
    if any(c.isspace() or not c.isascii() or not c.isprintable() for c in key) or key[0] in "\"'" or key[-1] in "\"'":
        return {"model_accessible": False, "error": "invalid_key_format", "assessment_sent": False}
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", requested):
        return {"model_accessible": False, "error": "invalid_model_name", "assessment_sent": False}
    models, seen_tokens = set(), set()
    token = None
    for _ in range(100):
        params = {"pageSize": "1000"}
        if token:
            params["pageToken"] = token
        data, info = _models_request(MODELS_URL + "?" + urllib.parse.urlencode(params), key)
        if data is None:
            return {**info, "model_accessible": False, "stage": "list_models", "assessment_sent": False}
        entries = data.get("models", [])
        if not isinstance(entries, list):
            return {**info, "error": "invalid_models_list", "model_accessible": False, "assessment_sent": False}
        for item in entries:
            if isinstance(item, dict) and "generateContent" in (item.get("supportedGenerationMethods") or []):
                name = item.get("name")
                if isinstance(name, str) and re.fullmatch(r"models/[a-zA-Z0-9][a-zA-Z0-9._-]*", name):
                    models.add(name)
        token = data.get("nextPageToken")
        if not token:
            break
        if not isinstance(token, str) or token in seen_tokens:
            return {"error": "invalid_pagination", "model_accessible": False, "assessment_sent": False}
        seen_tokens.add(token)
    else:
        return {"error": "pagination_limit", "model_accessible": False, "assessment_sent": False}
    names = sorted(models)
    exact = next((name for name in names if name == "models/" + requested), None)
    result = {"generate_content_models": names, "requested_model": requested, "listed": bool(exact),
              "model_accessible": False, "assessment_sent": False}
    if not exact:
        return {**result, "error": "model_not_listed"}
    data, info = _models_request("https://generativelanguage.googleapis.com/v1beta/" + exact, key)
    if data is None:
        return {**result, **info, "stage": "get_model"}
    return {**result, "returned_model": data.get("name") if data.get("name") == exact else None,
            "model_accessible": data.get("name") == exact and "generateContent" in (data.get("supportedGenerationMethods") or []),
            "http_status": info["http_status"]}


def explain_model_check(result):
    """Describe only what the returned metadata establishes."""
    if result.get("model_accessible"):
        return "The model is listed and its metadata supports generateContent. Generation was not tested."
    error = result.get("error")
    if error == "missing_api_key":
        return "No key was available in this process; no request was made."
    if error == "invalid_key_format":
        return "The key contains whitespace, non-ASCII characters or surrounding quotes. Re-enter the key without quotes; no request was made."
    if error == "invalid_model_name":
        return "The configured model name is malformed; no request was made."
    if error == "model_not_listed":
        return "The requested model is absent from this key's generateContent model list."
    reasons = result.get("google_reasons") or []
    if "API_KEY_INVALID" in reasons or "API_KEY_SERVICE_BLOCKED" in reasons:
        return "Google reported a key or API restriction problem; check the key and project restrictions."
    if error == "non_json_response":
        return "An HTML or other non-JSON response does not identify the key or model as invalid. Check key formatting, proxy/gateway settings and the network path."
    if error == "network_error":
        return "The connection failed before a usable HTTP response was received."
    return "The response does not establish the cause. Inspect the HTTP status and Google error fields."


def check_gemini_model(model, key):
    """Check access without sending assessment information or printing credentials."""
    if not key or not key.strip():
        return {"model_accessible": False, "error": "missing_api_key"}
    model = model.strip()
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", model):
        return {"model_accessible": False, "error": "invalid_model_name"}
    url = "https://generativelanguage.googleapis.com/v1beta/models/" + urllib.parse.quote(model, safe="")
    request = urllib.request.Request(url, method="GET", headers={"x-goog-api-key": key.strip(), "Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
        return {"model_accessible": "generateContent" in data.get("supportedGenerationMethods", [])}
    except urllib.error.HTTPError as error:
        return {"model_accessible": False, **_safe_google_error(error, key.strip())}
    except (urllib.error.URLError, OSError, ValueError, AttributeError):
        return {"model_accessible": False, "error": "model_check_failed"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Allow one external request using synthetic data")
    parser.add_argument("--local", action="store_true", help="Run the synthetic All-in-One API locally without external calls")
    parser.add_argument("--check-model", action="store_true", help="Check Gemini model access only; never send assessment data")
    parser.add_argument("--synthetic-report-file", type=Path, help="Write only the synthetic public report for local export verification")
    args = parser.parse_args()
    if sum((args.live, args.local, args.check_model)) > 1:
        parser.error("Choose one of --local, --live or --check-model")
    if args.check_model:
        from mh_report.generation.llm import DEFAULT_MODEL
        model = os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL
        access = list_gemini_models(os.environ.get("GEMINI_API_KEY", ""), model)
        print(json.dumps({**access, "diagnosis": explain_model_check(access)}, ensure_ascii=True))
        return 0 if access["model_accessible"] else 1
    provider = os.environ.get("LLM_PROVIDER", "none").strip().lower()
    key_names = {"openai": "OPENAI_API_KEY", "gemini": "GEMINI_API_KEY", "groq": "GROQ_API_KEY"}
    key_name = key_names.get(provider)
    key_present = bool(key_name and os.environ.get(key_name, "").strip())
    print(json.dumps({"provider": provider if provider in {"openai", "none", "gemini", "groq"} else "unknown",
                      "key_present": key_present, "live_requested": args.live}))
    if not args.live and not args.local:
        print("No provider request made. Use --live to run the synthetic verification.")
        return 0
    if args.live and not key_present:
        print("Set LLM_PROVIDER and the corresponding API key in this process first. No request made.")
        return 2

    if args.live and provider == "gemini":
        from mh_report.generation.llm import DEFAULT_MODEL
        model = os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL
        access = list_gemini_models(os.environ["GEMINI_API_KEY"], model)
        print(json.dumps(access, ensure_ascii=True))
        if not access["model_accessible"]:
            print("Model access check failed. No assessment request made.")
            return 3
        os.environ["GEMINI_MODEL"] = access["returned_model"].removeprefix("models/")

    from fastapi.testclient import TestClient
    from api import app
    from modules.assessment_result import CONTEXT_OPTIONS
    from modules.bipolar.classifier import CATEGORICAL_CHOICES, NUMERIC_RANGES
    from mh_report.generation.llm import DEFAULT_MODEL, GROQ_DEFAULT_MODEL, OPENAI_DEFAULT_MODEL

    context = {key: choices[0] for key, choices in CONTEXT_OPTIONS.items()}
    context["age_group"] = "18–24"
    bipolar = {key: choices[0] for key, choices in CATEGORICAL_CHOICES.items()}
    bipolar.update({key: bounds[0] for key, bounds in NUMERIC_RANGES.items()})
    payload = {"text": "I have difficulty sleeping. I find it hard to trust people and I have been withdrawing from others. My thoughts feel confusing and this affects my studies.",
               "phq9_responses": [1, 1, 1, 0, 0, 0, 0, 0, 0], "gad7_responses": [1, 1, 1, 0, 0, 0, 0],
               "context_answers": context, "bipolar_answers": bipolar, "report_context": {},
               "external_llm_consent": args.live}
    payload["phq9_responses"] = [1, 1, 1] + [0] * 6
    payload["gad7_responses"] = [1, 1, 1] + [0] * 4
    evidence = {"provider_calls": 0, "sections_with_evidence": 0, "passage_count": 0}
    capture = nullcontext()
    if args.live and provider == "gemini":
        from mh_report.generation.llm import GeminiClient
        original_generate = GeminiClient.generate_json

        def observe_generate(client, system, prompt):
            facts = json.loads(prompt)
            passages = [section.get("evidence", []) for section in facts.get("sections", [])]
            evidence.update(provider_calls=evidence["provider_calls"] + 1,
                            sections_with_evidence=sum(bool(items) for items in passages),
                            passage_count=sum(len(items) for items in passages))
            return original_generate(client, system, prompt)

        capture = patch.object(GeminiClient, "generate_json", observe_generate)
    start = time.monotonic()
    with capture:
        response = TestClient(app).post("/api/unified/submit", json=payload)
    report = response.json().get("report", {}) if response.status_code == 200 else {}
    if args.synthetic_report_file and report:
        args.synthetic_report_file.write_text(json.dumps(report, ensure_ascii=False), encoding="utf-8")
    success = (report.get("generation_mode") == "external_gemini_only"
               and report.get("narrative_provider") == "gemini"
               and report.get("ai_section_numbers") == list(range(1, 8)))
    model = {"openai": OPENAI_DEFAULT_MODEL, "gemini": os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL,
             "groq": os.environ.get("GROQ_MODEL") or GROQ_DEFAULT_MODEL}.get(provider)
    print(json.dumps({"provider": provider, "model": model, "http_status": response.status_code,
                      "gemini_prompt_evidence": evidence if args.live and provider == "gemini" else None,
                      "elapsed_ms": round((time.monotonic() - start) * 1000),
                      "request_attempted": report.get("external_request_attempted", False),
                      "generation_mode": report.get("generation_mode"),
                      "fallback_reason": report.get("external_fallback_reason"),
                      "accepted_sections": sum(s.get("status") == "supported" for s in report.get("layout", []))}))
    if args.live and provider == "gemini":
        success = success and evidence["provider_calls"] >= 1 and evidence["passage_count"] > 0
    return 0 if success or (args.local and response.status_code == 200) else 1


if __name__ == "__main__":
    sys.exit(main())
