"""Separate HTTP contract for experimental Reddit text classification."""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr

from modules.schizophrenia.classifier import (
    MAX_TEXT_LENGTH,
    InvalidTextError,
    ModelsUnavailableError,
    get_classifier,
)
from modules.individual_reporting import build_individual_model_report, render_individual_model_report
from modules.assessment_context import validate_individual_context

router = APIRouter(prefix="/api/schizophrenia")
MIN_TEXT_WORDS = 15


class TextAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: StrictStr = Field(max_length=MAX_TEXT_LENGTH)
    context: dict[str, StrictStr] = Field(default_factory=dict)
    age_group: Literal["Under 18", "18–24", "25–34", "35–44", "45 and above", "Prefer not to say"] | None = None
    external_llm_consent: StrictBool = False


class TextAnalysisResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Literal["general_community", "schizophrenia_community"]
    model_id: str
    limitations: list[str]
    report: dict[str, object]
    report_markdown: str


def classifier_dependency():
    try:
        return get_classifier()
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Text classification is temporarily unavailable.",
        ) from None


@router.post("/analyze", response_model=TextAnalysisResult)
def analyze_text(payload: TextAnalysisRequest):
    # Resolve models after body validation so malformed requests always get 422.
    word_count = sum(any(character.isalnum() for character in word) for word in payload.text.split())
    if word_count < MIN_TEXT_WORDS:
        raise HTTPException(status_code=422, detail=f"Please enter at least {MIN_TEXT_WORDS} words for text screening.")
    try:
        context = validate_individual_context("schizophrenia_text", payload.context)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    classifier = classifier_dependency()
    try:
        # Construct inside the error boundary, keeping malformed model output private.
        result = classifier.analyze(payload.text)
        report = build_individual_model_report(
            "schizophrenia_text", result["category"], context=context,
            submitted_text=payload.text,
            age_group=payload.age_group, external_llm_consent=payload.external_llm_consent,
        )
        return TextAnalysisResult(
            **result,
            report=report,
            report_markdown=render_individual_model_report(report),
        )
    except InvalidTextError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except ModelsUnavailableError:
        raise HTTPException(
            status_code=503, detail="Text classification is temporarily unavailable."
        ) from None
    except Exception:
        raise HTTPException(
            status_code=500, detail="The text could not be analyzed. Please try again."
        ) from None
