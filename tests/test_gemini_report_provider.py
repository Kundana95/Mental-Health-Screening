"""Gemini transport contract checks. All network calls are mocked."""
import io
import json
import unittest
import urllib.error
from unittest.mock import patch

from verify_external_report import check_gemini_model, list_gemini_models
from mh_report.generation.llm import GeminiClient, LLMError


def body(data):
    return io.BytesIO(json.dumps(data).encode("utf-8"))


class TestGeminiReportProvider(unittest.TestCase):
    def test_full_report_uses_schema_and_ignores_thought_parts(self):
        prompt = json.dumps({"fixed_screening_output": {}, "sections": []})
        reply = {"candidates": [{"finishReason": "STOP", "content": {"parts": [
            {"thought": True, "text": "private reasoning"}, {"text": '{"sections": []}'}]}}]}
        with patch("urllib.request.urlopen", return_value=body(reply)) as send:
            result = GeminiClient(model="test-model", api_key="synthetic-key").generate_json("system", prompt)
        request = send.call_args.args[0]
        config = json.loads(request.data)["generationConfig"]
        self.assertEqual(result, '{"sections": []}')
        self.assertIn("responseJsonSchema", config)
        self.assertNotIn("thinkingConfig", config)
        self.assertEqual(config["responseMimeType"], "application/json")
        self.assertNotIn("synthetic-key", request.full_url)
        self.assertEqual(request.get_header("X-goog-api-key"), "synthetic-key")

    def test_low_thinking_is_sent_only_when_requested(self):
        client = GeminiClient(model="gemini-3.5-flash", api_key="synthetic-key")
        client.thinking_level = "low"
        reply = {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}
        with patch("urllib.request.urlopen", return_value=body(reply)) as send:
            client.generate_json("system", "{}")
        config = json.loads(send.call_args.args[0].data)["generationConfig"]
        self.assertEqual(config["thinkingConfig"], {"thinkingLevel": "low"})
        send.assert_called_once()

    def test_safe_failure_reasons(self):
        error = urllib.error.HTTPError("https://example.invalid", 403, "synthetic-key", {}, None)
        with patch("urllib.request.urlopen", side_effect=error):
            with self.assertRaises(LLMError) as caught:
                GeminiClient(api_key="synthetic-key").generate_json("s", "p")
        self.assertEqual(caught.exception.reason, "provider_auth_error")
        self.assertNotIn("synthetic-key", str(caught.exception))

    def test_model_access_check_uses_header(self):
        with patch("urllib.request.urlopen", return_value=body({"supportedGenerationMethods": ["generateContent"]})) as send:
            self.assertTrue(check_gemini_model("test-model", "synthetic-key")["model_accessible"])
        request = send.call_args.args[0]
        self.assertNotIn("synthetic-key", request.full_url)
        self.assertEqual(request.get_header("X-goog-api-key"), "synthetic-key")
        self.assertEqual(request.get_method(), "GET")
        self.assertIsNone(request.data)

    def test_model_access_error_reports_google_status_without_key(self):
        error_body = body({"error": {"status": "INVALID_ARGUMENT",
            "message": "Invalid key synthetic-key", "details": [{"reason": "API_KEY_INVALID"}]}})
        error = urllib.error.HTTPError("https://example.invalid", 400, "bad request", {}, error_body)
        with patch("urllib.request.urlopen", side_effect=error):
            result = check_gemini_model("test-model", "synthetic-key")
        self.assertFalse(result["model_accessible"])
        self.assertEqual(result["http_status"], 400)
        self.assertEqual(result["google_status"], "INVALID_ARGUMENT")
        self.assertEqual(result["google_reasons"], ["API_KEY_INVALID"])
        self.assertNotIn("synthetic-key", json.dumps(result))

    def test_invalid_model_never_sends_a_request(self):
        with patch("urllib.request.urlopen") as send:
            self.assertEqual(check_gemini_model("models/test-model", "synthetic-key")["error"], "invalid_model_name")
        send.assert_not_called()

    def test_lists_paginated_models_and_checks_exact_resource(self):
        def response(data):
            result = body(data)
            result.getcode = lambda: 200
            result.headers = {"Content-Type": "application/json"}
            return result

        target = {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]}
        replies = [response({"models": [{"name": "models/embed", "supportedGenerationMethods": ["embedContent"]}],
                             "nextPageToken": "next"}), response({"models": [target]}), response(target)]
        with patch("urllib.request.urlopen", side_effect=replies) as send:
            result = list_gemini_models("synthetic-key")
        self.assertTrue(result["model_accessible"])
        self.assertEqual(result["generate_content_models"], [target["name"]])
        self.assertIn("pageToken=next", send.call_args_list[1].args[0].full_url)
        self.assertTrue(send.call_args_list[2].args[0].full_url.endswith("/models/gemini-3.8-flash"))
        self.assertTrue(all(call.args[0].data is None for call in send.call_args_list))

    def test_non_json_error_is_bounded_and_redacted(self):
        error = urllib.error.HTTPError("https://example.invalid", 400, "bad", {
            "Content-Type": "text/html", "Authorization": "synthetic-key", "Server": "proxy"},
            io.BytesIO(b"Bad request synthetic-key ?key=synthetic-key"))
        with patch("urllib.request.urlopen", side_effect=error):
            result = list_gemini_models("synthetic-key")
        self.assertEqual(result["error"], "non_json_response")
        self.assertEqual(result["http_status"], 400)
        self.assertEqual(result["content_type"], "text/html")
        self.assertNotIn("synthetic-key", json.dumps(result))
        self.assertNotIn("Authorization", result["headers"])

    def test_missing_requested_model_does_not_request_it(self):
        result = body({"models": []})
        result.getcode = lambda: 200
        result.headers = {}
        with patch("urllib.request.urlopen", return_value=result) as send:
            checked = list_gemini_models("synthetic-key")
        self.assertEqual(checked["error"], "model_not_listed")
        self.assertFalse(checked["model_accessible"])
        send.assert_called_once()

    def test_formatted_key_is_rejected_without_network(self):
        for key in ('"synthetic-key"', "synthetic-key\n", "synthetic key"):
            with self.subTest(key=key), patch("urllib.request.urlopen") as send:
                result = list_gemini_models(key)
                self.assertEqual(result["error"], "invalid_key_format")
                send.assert_not_called()
