"""HTTP endpoint for the separate experimental All-in-One assessment."""

import logging
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr, field_validator

from modules.unified.assessment import InvalidCombinedAssessmentError, run_combined_assessment
from modules.reporting import ReportGenerationError, render_screening_report_markdown, screening_report_for_display
from modules.assessment_context import validate_all_in_one_context

from modules.unified.classifier import (
    InvalidUnifiedTextError,
    LABELS,
    LIMITATIONS,
    MAX_TEXT_LENGTH,
    UnifiedModelUnavailableError,
    get_classifier,
    validate_text,
)


router = APIRouter(prefix="/api/unified")
logger = logging.getLogger(__name__)


class UnifiedAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: StrictStr = Field(min_length=1, max_length=MAX_TEXT_LENGTH)

    @field_validator("text")
    @classmethod
    def nonblank_text(cls, text):
        validate_text(text)
        return text


class UnifiedAnalysisResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_id: str
    label: Literal["anxiety", "bipolar", "depression", "ordinary", "schizophrenia"]
    title: str
    scores: dict[str, float]
    unclear: bool
    short_text_warning: bool
    decided_by: str
    crisis_flag: bool
    limitations: list[str]


class UnifiedFullAssessmentRequest(BaseModel):
    """Complete responses for the compatible questionnaires and shared text."""

    model_config = ConfigDict(extra="forbid")
    text: StrictStr = Field(min_length=1, max_length=MAX_TEXT_LENGTH)
    phq9_responses: list[StrictInt] = Field(min_length=9, max_length=9)
    gad7_responses: list[StrictInt] = Field(min_length=7, max_length=7)
    context_answers: dict[StrictStr, StrictStr]
    report_context: dict[StrictStr, StrictStr] = Field(default_factory=dict)
    bipolar_answers: dict[StrictStr, object]
    external_llm_consent: StrictBool = False

    @field_validator("text")
    @classmethod
    def nonblank_text(cls, text):
        validate_text(text)
        return text


class QuestionnaireSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    severity: str
    completion_status: Literal["complete"]


class DepressionSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    questionnaire_results: dict[Literal["PHQ-9", "GAD-7"], QuestionnaireSummary]
    safety_flags: dict[Literal["question_9"], bool]
    limitations: list[str]


class UnifiedTextSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_id: str
    label: Literal["anxiety", "bipolar", "depression", "ordinary", "schizophrenia"]
    title: str
    scores: dict[Literal["anxiety", "bipolar", "depression", "ordinary", "schizophrenia"], float]
    unclear: bool
    short_text_warning: bool
    decided_by: str
    crisis_flag: bool
    limitations: list[str]


class CategorySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    category: str
    limitations: list[str]


class UnifiedFullAssessmentResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    assessment_id: Literal["mindful_all_in_one_v1"]
    completion_status: Literal["complete"]
    text_analysis: UnifiedTextSummary
    depression: DepressionSummary
    bipolar: CategorySummary
    schizophrenia_text: CategorySummary
    combined_overview: list[str]
    limitations: list[str]
    report: dict[str, object]
    report_markdown: str


def classifier_dependency():
    try:
        return get_classifier()
    except Exception:
        raise HTTPException(
            status_code=503,
            detail="Unified text classification is temporarily unavailable.",
        ) from None


@router.post("/analyze", response_model=UnifiedAnalysisResponse)
def analyze_unified_text(payload: UnifiedAnalysisRequest):
    classifier = classifier_dependency()
    try:
        result = classifier.analyze(payload.text)
        if set(result.get("scores", {})) != set(LABELS):
            raise ValueError("Invalid score labels.")
        result["limitations"] = list(LIMITATIONS)
        return UnifiedAnalysisResponse(**result)
    except InvalidUnifiedTextError as error:
        raise HTTPException(status_code=422, detail=str(error)) from None
    except UnifiedModelUnavailableError:
        raise HTTPException(
            status_code=503,
            detail="Unified text classification is temporarily unavailable.",
        ) from None
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="The text could not be classified. Please try again.",
        ) from None


@router.post("/submit", response_model=UnifiedFullAssessmentResponse)
def submit_unified_assessment(payload: UnifiedFullAssessmentRequest):
    """Validate all compatible components and return a separate-results report."""
    try:
        report_context = validate_all_in_one_context(payload.report_context)
    except ValueError:
        raise HTTPException(status_code=422, detail="Some optional context answers are invalid.") from None
    payload_data = payload.model_dump()
    payload_data["report_context"] = report_context
    try:
        result = run_combined_assessment(**payload_data)
        # Scores remain server-side for parity and report generation. The browser
        # receives only the validated interpretation and safety flag.
        public_result = dict(result)
        text_names = {
            "anxiety": "anxiety-related text category", "bipolar": "bipolar-related text category",
            "depression": "depression-related text category", "ordinary": "ordinary text category",
            "schizophrenia": "schizophrenia-related text category",
        }
        bipolar_label = result["bipolar"]["category"].replace("Type 1", "Type One").replace("Type 2", "Type Two")
        schizophrenia_label = (
            "schizophrenia-related research-text category"
            if result["schizophrenia_text"]["category"] == "schizophrenia_community"
            else "general research-text category"
        )
        supplemental_summary = [
            f"A separate experimental text categorizer returned the {text_names[result['text_analysis']['label']]}. This is not a finding about a person or a clinical probability.",
            f"A separate experimental bipolar model returned the {bipolar_label} label. It is not clinically validated and cannot confirm or rule out bipolar disorder.",
            f"A separate experimental text classifier returned the {schizophrenia_label}. This is not a clinical finding or diagnosis.",
        ]
        public_result["report_markdown"] = render_screening_report_markdown(
            result["report"], supplemental_summary=supplemental_summary
        )
        public_report = screening_report_for_display(result["report"])
        public_report["supplemental_summary"] = (
            supplemental_summary if public_report["status"] == "complete" else []
        )
        public_result["report"] = public_report
        public_depression = dict(result["depression"])
        public_depression["questionnaire_results"] = {
            questionnaire_id: {
                "severity": questionnaire["severity"],
                "completion_status": questionnaire["completion_status"],
            }
            for questionnaire_id, questionnaire in result["depression"]["questionnaire_results"].items()
        }
        public_result["depression"] = public_depression
        return UnifiedFullAssessmentResponse(**public_result)
    except ReportGenerationError as error:
        logger.warning("required Gemini report unavailable reason=%s validation_code=%s",
                       error.reason, error.validation_code)
        if error.reason == "consent_required":
            raise HTTPException(
                status_code=403,
                detail="Explicit consent is required to generate the All-in-One AI report for an eligible adult.",
            ) from None
        if error.reason == "provider_quota_error":
            raise HTTPException(
                status_code=503,
                detail="Gemini's report-generation quota is currently unavailable. No All-in-One report was generated; please try again after quota is restored.",
            ) from None
        raise HTTPException(
            status_code=503,
            detail="Unable to generate your AI report at this time. Please try again.",
        ) from None
    except InvalidCombinedAssessmentError as error:
        logger.info(
            "unified submission rejected during component validation (error_type=%s)",
            type(error).__name__,
        )
        raise HTTPException(
            status_code=422,
            detail="Some answers are missing or invalid. Review each section and try again.",
        ) from None
    except Exception as error:
        # Never expose participant text, model paths, or stack traces to the client.
        logger.error(
            "unified submission processing failed (error_type=%s)",
            type(error).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="One or more assessment components are temporarily unavailable. Please try again later.",
        ) from None
