"""HTTP interface for the experimental anxiety screening model."""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from modules.anxiety.classifier import (
    AnxietyModelUnavailableError,
    InvalidAnxietyResponsesError,
    LIMITATIONS,
    get_classifier,
    validate_responses,
)
from modules.individual_reporting import build_individual_model_report, render_individual_model_report
from modules.assessment_context import validate_individual_context


router = APIRouter(prefix="/api/anxiety")


class AnxietyAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    responses: list[StrictInt] = Field(min_length=7, max_length=7)
    context: dict[str, str] = Field(default_factory=dict)
    age_group: Literal["Under 18", "18–24", "25–34", "35–44", "45 and above", "Prefer not to say"] | None = None
    external_llm_consent: StrictBool = False


class AnxietyAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: Literal[
        "Minimal Anxiety",
        "Mild Anxiety",
        "Moderate Anxiety",
        "Severe Anxiety",
    ]
    limitations: list[str]
    report: dict[str, object]
    report_markdown: str


def classifier_dependency():
    try:
        return get_classifier()
    except AnxietyModelUnavailableError:
        raise HTTPException(
            status_code=503,
            detail="Anxiety screening is temporarily unavailable.",
        ) from None
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Anxiety screening is temporarily unavailable.",
        ) from None


@router.post("/analyze", response_model=AnxietyAnalysisResponse)
def analyze_anxiety(payload: AnxietyAnalysisRequest):
    """Validate and classify seven responses in memory."""
    try:
        responses = validate_responses(payload.responses)
        context = validate_individual_context("academic_anxiety", payload.context)
    except InvalidAnxietyResponsesError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None

    classifier = classifier_dependency()
    try:
        result = classifier.analyze(responses)
        choices = ("Not at all", "Several days", "More than half the days", "Nearly every day")
        report = build_individual_model_report(
            "academic_anxiety", result["category"],
            answer_choices=[choices[value] for value in responses],
            context=context,
            age_group=payload.age_group,
            external_llm_consent=payload.external_llm_consent,
        )
        return AnxietyAnalysisResponse(
            **result,
            report=report,
            report_markdown=render_individual_model_report(report),
        )
    except InvalidAnxietyResponsesError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="The anxiety screening could not be analyzed. Please try again.",
        ) from None
