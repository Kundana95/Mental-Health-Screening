"""HTTP interface for the experimental bipolar screening prototype."""

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr

from modules.bipolar.classifier import (
    BipolarModelUnavailableError,
    InvalidBipolarAnswersError,
    LIMITATIONS,
    get_classifier,
    validate_answers,
)
from modules.individual_reporting import build_individual_model_report, render_individual_model_report
from modules.assessment_context import validate_individual_context


router = APIRouter(prefix="/api/bipolar")


class BipolarAnalysisRequest(BaseModel):
    """Strict request schema preserving the model's original feature names."""

    model_config = ConfigDict(extra="forbid", strict=True)

    sadness: StrictStr = Field(alias="Sadness")
    euphoric: StrictStr = Field(alias="Euphoric")
    exhausted: StrictStr = Field(alias="Exhausted")
    sleep_dissorder: StrictStr = Field(alias="Sleep dissorder")
    mood_swing: StrictStr = Field(alias="Mood Swing")
    aggressive_response: StrictStr = Field(alias="Aggressive Response")
    admit_mistakes: StrictStr = Field(alias="Admit Mistakes")
    overthinking: StrictStr = Field(alias="Overthinking")
    concentration: StrictInt = Field(alias="Concentration")
    optimisim: StrictInt = Field(alias="Optimisim")
    context: dict[StrictStr, StrictStr] = Field(default_factory=dict)
    age_group: Literal["Under 18", "18–24", "25–34", "35–44", "45 and above", "Prefer not to say"] | None = None
    external_llm_consent: StrictBool = False

    def feature_answers(self):
        return self.model_dump(by_alias=True, exclude={"context", "age_group", "external_llm_consent"})


class BipolarAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Literal["Bipolar Type 1", "Bipolar Type 2", "No Bipolar Indication"]
    message: str
    limitations: list[str]
    report: dict[str, object]
    report_markdown: str


def classifier_dependency():
    try:
        return get_classifier()
    except BipolarModelUnavailableError:
        raise HTTPException(
            status_code=503,
            detail="Bipolar screening is temporarily unavailable.",
        ) from None
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Bipolar screening is temporarily unavailable.",
        ) from None


@router.post("/analyze", response_model=BipolarAnalysisResponse)
def analyze_bipolar(payload: BipolarAnalysisRequest):
    """Validate and classify a single in-memory set of model inputs."""
    try:
        answers = validate_answers(payload.feature_answers())
        context = validate_individual_context("bipolar", payload.context)
    except InvalidBipolarAnswersError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None

    classifier = classifier_dependency()
    try:
        result = classifier.analyze(answers)
        category = result["category"]
        report = build_individual_model_report(
            "bipolar", category, context=context, age_group=payload.age_group,
            external_llm_consent=payload.external_llm_consent,
        )
        if category == "No Bipolar Indication":
            message = (
                "The experimental model returned No Bipolar Indication for these inputs. "
                "This result cannot rule out bipolar disorder."
            )
        else:
            message = (
                f"The experimental model returned the {category} category for these inputs. "
                "This is not a diagnosis."
            )
        return BipolarAnalysisResponse(
            category=category,
            message=message,
            limitations=list(LIMITATIONS),
            report=report,
            report_markdown=render_individual_model_report(report),
        )
    except InvalidBipolarAnswersError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="The assessment could not be analyzed. Please try again.",
        ) from None
