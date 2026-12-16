"""Synthetic route tests: EEG inference is mocked, never run on participant data."""
import json
from io import BytesIO
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from starlette.datastructures import UploadFile

from eeg_api import analyze_eeg


class TestEegContextApi(unittest.TestCase):
    def setUp(self):
        self.image = lambda: UploadFile(file=BytesIO(b"synthetic image bytes"), filename="synthetic.png")

    def test_context_is_used_only_in_the_eeg_report(self):
        context = {
            "reason": "I was curious about how the text or EEG tool works",
            "impact": "Daily routines",
        }
        with patch("eeg_api.predict_eeg", return_value={"result": "healthy", "limitations": []}) as predict:
            response = analyze_eeg(
                files=[self.image()], sensitivity_uv_per_mm=7, paper_speed_mm_per_s=25,
                page_seconds=10, montage="bipolar", context=json.dumps(context),
                age_group="", external_llm_consent="false",
            )
        self.assertEqual(response["result"], "healthy")
        predict.assert_called_once()
        self.assertNotIn("context", predict.call_args.kwargs)
        report = response["report"]
        text = " ".join(section["text"] for section in report["sections"])
        self.assertIn("everyday routines", text)
        self.assertIn("does not confirm, change or explain", text)

    def test_consent_and_age_reach_the_shared_report_builder(self):
        with patch("eeg_api.predict_eeg", return_value={"result": "healthy", "limitations": []}), \
                patch("eeg_api.build_individual_model_report",
                      return_value={"module": "schizophrenia_eeg"}) as report_builder, \
                patch("eeg_api.render_individual_model_report", return_value="# report"):
            response = analyze_eeg(
                files=[self.image()], sensitivity_uv_per_mm=7, paper_speed_mm_per_s=25,
                page_seconds=10, montage="bipolar", context="{}", age_group="18–24",
                external_llm_consent="true",
            )
        self.assertEqual(response["report"]["module"], "schizophrenia_eeg")
        self.assertEqual(report_builder.call_args.kwargs["age_group"], "18–24")
        self.assertTrue(report_builder.call_args.kwargs["external_llm_consent"])

    def test_invalid_context_is_rejected_before_eeg_inference(self):
        with patch("eeg_api.predict_eeg") as predict:
            with self.assertRaises(HTTPException) as captured:
                analyze_eeg(
                    files=[self.image()], sensitivity_uv_per_mm=7, paper_speed_mm_per_s=25,
                    page_seconds=10, montage="bipolar", context='{"impact":"not offered"}',
                    age_group="", external_llm_consent="false",
                )
        self.assertEqual(getattr(captured.exception, "status_code", None), 422)
        predict.assert_not_called()


if __name__ == "__main__":
    unittest.main()
