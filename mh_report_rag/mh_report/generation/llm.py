"""The replaceable LLM boundary. Anything with these three members will do."""
import json
import logging
import os
import time
import random
import urllib.error
import urllib.parse
import urllib.request
from typing import Protocol

logger = logging.getLogger(__name__)

# Check the current model list before relying on this name; override it with
# the GEMINI_MODEL environment variable or the --model option.
DEFAULT_MODEL = "gemini-3.5-flash"
DEFAULT_BASE = "https://generativelanguage.googleapis.com/v1beta"


class LLMError(RuntimeError):
    """The model could not be used. The report falls back to the template."""

    def __init__(self, message, *, reason="provider_error", provider_status=None, provider_message=None):
        super().__init__(message)
        self.reason = reason
        self.provider_status = provider_status
        self.provider_message = provider_message


class LLMClient(Protocol):
    name: str
    external: bool      # True if text leaves this computer to reach the model

    def generate_json(self, system: str, prompt: str) -> str:
        """Return the model's reply as text, expected to be JSON."""


OPENAI_DEFAULT_MODEL = "gpt-5.4-mini-2026-03-17"


def _full_report_schema():
    """Strict JSON schema for the seven-section narrative contract."""
    strings = {"type": "array", "items": {"type": "string"}}
    claim = {
        "type": "object", "additionalProperties": False,
        "properties": {"text": {"type": "string"}, "passages": strings,
                       "context_fields": strings, "assessment_result": {"type": "boolean"}},
        "required": ["text", "passages", "context_fields", "assessment_result"],
    }
    section = {
        "type": "object", "additionalProperties": False,
        "properties": {"title": {"type": "string"}, "claims": {"type": "array", "items": claim}},
        "required": ["title", "claims"],
    }
    return {"type": "object", "additionalProperties": False,
            "properties": {"sections": {"type": "array", "items": section}},
            "required": ["sections"]}


class OpenAIClient:
    """Stateless OpenAI Responses API adapter. No key or prompt is logged."""
    external = True

    def __init__(self, api_key: str | None = None, timeout: float = 90.0):
        self.name = OPENAI_DEFAULT_MODEL
        self._key = api_key or os.environ.get("OPENAI_API_KEY")
        self.timeout = timeout

    def generate_json(self, system: str, prompt: str) -> str:
        if not self._key:
            raise LLMError("OPENAI_API_KEY is not set", reason="not_configured")
        body = {
            "model": self.name, "store": False, "instructions": system, "input": prompt,
            "max_output_tokens": 12000,
            "text": {"format": {"type": "json_schema", "name": "screening_narrative",
                                "strict": True, "schema": _full_report_schema()}},
        }
        request = urllib.request.Request(
            "https://api.openai.com/v1/responses", data=json.dumps(body).encode("utf-8"),
            method="POST", headers={"Content-Type": "application/json",
                                    "Authorization": f"Bearer {self._key}"})
        started = time.monotonic()
        logger.info("external report request initiated provider=openai model=%s", self.name)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            logger.warning("external report HTTP failure provider=openai status=%s latency_ms=%d",
                           error.code, (time.monotonic() - started) * 1000)
            raise LLMError(f"OpenAI returned HTTP {error.code}", reason="provider_http_error") from None
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise LLMError(f"OpenAI request failed ({type(error).__name__})", reason="provider_unavailable") from None

        if not isinstance(payload, dict) or payload.get("status") != "completed":
            raise LLMError("OpenAI did not complete the response", reason="provider_incomplete")
        parts = []
        for item in payload.get("output", []):
            if not isinstance(item, dict) or item.get("type") != "message":
                continue
            for content in item.get("content", []):
                if not isinstance(content, dict):
                    continue
                if content.get("type") == "refusal":
                    raise LLMError("OpenAI declined the request", reason="provider_refusal")
                if content.get("type") == "output_text" and isinstance(content.get("text"), str):
                    parts.append(content["text"])
        if not "".join(parts).strip():
            raise LLMError("OpenAI returned empty text", reason="provider_empty")
        usage = payload.get("usage") or {}
        counts = {key: usage.get(key) if type(usage.get(key)) is int else None
                  for key in ("input_tokens", "output_tokens")}
        logger.info("external report response received provider=openai model=%s latency_ms=%d usage=%s",
                    self.name, (time.monotonic() - started) * 1000, counts)
        return "".join(parts)


class GeminiClient:
    """Gemini over its REST API, using only the standard library.

    The key comes from the GEMINI_API_KEY environment variable and is sent in a
    header, never in the URL, and never included in an error message.
    """
    external = True
    retry_validation = True
    discard_invalid_claims = True

    def __init__(self, model: str | None = None, api_key: str | None = None,
                 base_url: str = DEFAULT_BASE, timeout: float = 180.0, max_attempts: int = 3):
        self.model = model or os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL
        self.name = self.model
        self._key = api_key or os.environ.get("GEMINI_API_KEY")
        self.base_url, self.timeout = base_url.rstrip("/"), timeout
        self.max_attempts = max_attempts
        self.thinking_level: str | None = None

    def generate_json(self, system: str, prompt: str) -> str:
        if not self._key:
            raise LLMError("GEMINI_API_KEY is not set", reason="not_configured")
        url = f"{self.base_url}/models/{urllib.parse.quote(self.model)}:generateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"maxOutputTokens": 6000,
                                 "responseMimeType": "application/json"},
        }
        if self.thinking_level is not None:
            body["generationConfig"]["thinkingConfig"] = {"thinkingLevel": self.thinking_level}
        # The older slot generator has a different response contract.
        try:
            facts = json.loads(prompt)
        except (ValueError, TypeError):
            facts = None
        if isinstance(facts, dict) and "fixed_screening_output" in facts and "sections" in facts:
            body["generationConfig"]["responseJsonSchema"] = _full_report_schema()
        else:
            body["generationConfig"]["temperature"] = 0
        request = urllib.request.Request(
            url, data=json.dumps(body).encode("utf-8"), method="POST",
            headers={"Content-Type": "application/json"})
        request.add_unredirected_header("x-goog-api-key", self._key)
        started = time.monotonic()
        logger.info("external report request initiated provider=gemini model=%s", self.name)
        # Retry only explicit temporary provider failures. A timeout may have
        # already been processed, so it is not retried automatically.
        for attempt in range(self.max_attempts):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as error:
                raw_error = error.read(8192).decode("utf-8", "replace")
                try:
                    error_json = json.loads(raw_error)
                    error_detail = error_json.get("error", {}) if isinstance(error_json, dict) else {}
                    provider_status = error_detail.get("status") if isinstance(error_detail, dict) else None
                    provider_message = error_detail.get("message") if isinstance(error_detail, dict) else None
                except (ValueError, TypeError):
                    provider_status, provider_message = None, None
                if isinstance(provider_message, str):
                    provider_message = provider_message.replace(self._key, "[REDACTED]")[:400]
                logger.warning("external report HTTP failure provider=gemini status=%s google_status=%s message=%s attempt=%s",
                               error.code, provider_status, provider_message, attempt + 1)
                # A 429 is an exhausted/rate-limited quota response. Retrying it
                # immediately can consume additional quota without improving
                # the outcome; only retry transient server failures.
                if error.code in (500, 502, 503, 504) and attempt + 1 < self.max_attempts:
                    retry_after = error.headers.get("Retry-After") if error.headers else None
                    try:
                        delay = min(30.0, max(0.0, float(retry_after))) if retry_after else (2 ** attempt) * 2
                    except ValueError:
                        delay = (2 ** attempt) * 2
                    time.sleep(delay + random.uniform(0, 0.5))
                    continue
                reason = "provider_auth_error" if error.code in (401, 403) else (
                    "provider_quota_error" if error.code == 429 else
                    "model_unavailable" if error.code == 404 else "provider_http_error")
                raise LLMError(f"Gemini returned HTTP {error.code}", reason=reason,
                               provider_status=provider_status, provider_message=provider_message) from None
            except (urllib.error.URLError, OSError, ValueError) as error:
                logger.warning("external report transport failure provider=gemini error_type=%s attempt=%s",
                               type(error).__name__, attempt + 1)
                raise LLMError(f"Gemini request failed ({type(error).__name__})", reason="provider_unavailable") from None

        if not isinstance(payload, dict):
            raise LLMError("Gemini returned an invalid response", reason="provider_error")
        candidates = payload.get("candidates") or []
        if not candidates:
            reason = "provider_refusal" if (payload.get("promptFeedback") or {}).get("blockReason") else "provider_empty"
            raise LLMError("Gemini returned no answer", reason=reason)
        first = candidates[0]
        if first.get("finishReason") not in (None, "STOP"):
            raise LLMError("Gemini stopped before completing the response", reason="provider_incomplete")
        text = "".join(p["text"] for p in (first.get("content") or {}).get("parts", [])
                       if isinstance(p, dict) and isinstance(p.get("text"), str) and not p.get("thought"))
        if not text.strip():
            raise LLMError("Gemini returned empty text", reason="provider_empty")
        logger.info("external report response received provider=gemini model=%s latency_ms=%d",
                    self.name, (time.monotonic() - started) * 1000)
        return text


GROQ_DEFAULT_MODEL = "llama-3.3-70b-versatile"     # unverified: check Groq's current model list
GROQ_DEFAULT_BASE = "https://api.groq.com/openai/v1"


class GroqClient:
    """Groq (or any OpenAI-compatible chat endpoint) using only the standard library.

    The key comes from the GROQ_API_KEY environment variable, is sent in the
    Authorization header, and never appears in an error message. Never run against
    the real service in this project's tests: it is checked against a local server.
    """
    external = True

    def __init__(self, model: str | None = None, api_key: str | None = None,
                 base_url: str = GROQ_DEFAULT_BASE, timeout: float = 60.0):
        self.model = model or os.environ.get("GROQ_MODEL") or GROQ_DEFAULT_MODEL
        self.name = self.model
        self._key = api_key or os.environ.get("GROQ_API_KEY")
        self.base_url, self.timeout = base_url.rstrip("/"), timeout

    def generate_json(self, system: str, prompt: str) -> str:
        if not self._key:
            raise LLMError("GROQ_API_KEY is not set")
        body = {"model": self.model, "temperature": 0, "max_tokens": 2048,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system},
                             {"role": "user", "content": prompt}]}
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions", data=json.dumps(body).encode("utf-8"),
            method="POST", headers={"Content-Type": "application/json",
                                    "Authorization": f"Bearer {self._key}"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            raise LLMError(f"Groq returned HTTP {error.code}") from None
        except (urllib.error.URLError, OSError, ValueError) as error:
            raise LLMError(f"Groq request failed ({type(error).__name__})") from None
        choices = payload.get("choices") or []
        if not choices:
            raise LLMError("Groq returned no answer")
        if choices[0].get("finish_reason") not in (None, "stop"):
            raise LLMError(f"Groq stopped early: {choices[0].get('finish_reason')}")
        text = (choices[0].get("message") or {}).get("content") or ""
        if not text.strip():
            raise LLMError("Groq returned empty text")
        return text


def make_client(provider: str | None = None):
    """The LLM chosen by LLM_PROVIDER ("none", "gemini" or "groq"); None means no LLM.
    An unknown name is an error, not a silent fallback."""
    name = (provider if provider is not None else os.environ.get("LLM_PROVIDER", "none")).strip().lower()
    if name in ("", "none"):
        return None
    if name == "gemini":
        return GeminiClient()
    if name == "groq":
        return GroqClient()
    if name == "openai":
        return OpenAIClient()
    raise LLMError(f"unknown LLM provider {name!r}; use none, gemini, groq or openai")
