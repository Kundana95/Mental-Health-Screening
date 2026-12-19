"""Local API adapter for the existing Mindful assessment scoring logic."""

import logging

from modules.env_config import load_project_env

# Load private project-local settings before modules inspect os.environ.
load_project_env()

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, StrictStr
from starlette.middleware.trustedhost import TrustedHostMiddleware

from modules.assessment_result import (
    build_unified_assessment_result,
    validate_unified_assessment_submission,
)
from modules.schizophrenia.api import router as schizophrenia_router
from modules.bipolar.api import router as bipolar_router
from modules.anxiety.api import router as anxiety_router
from modules.unified.api import router as unified_router
from modules.unified.classifier import MIN_TEXT_WORDS_MESSAGE
from modules.reporting import (
    build_screening_report,
    canonical_results_from_assessment,
    get_llm_configuration,
    render_screening_report_markdown,
    screening_report_for_display,
)


class DepressionAssessmentRequest(BaseModel):
    """Answers accepted by the unified depression assessment endpoint."""

    model_config = ConfigDict(extra="forbid")

    phq9_responses: list[StrictInt | None]
    gad7_responses: list[StrictInt | None]
    context_answers: dict[StrictStr, StrictStr | None]
    external_llm_consent: StrictBool = False


MAX_REQUEST_BODY_BYTES = 16 * 1024
MAX_UNIFIED_REQUEST_BODY_BYTES = 32 * 1024
logger = logging.getLogger(__name__)

app = FastAPI(
    title="Mindful Assessment API",
    version="1.0.0",
    debug=False,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["localhost", "127.0.0.1", "testserver"],
)


@app.middleware("http")
async def limit_request_body(request: Request, call_next):
    """Keep the local assessment endpoint's JSON request body small."""
    body_limit = (
        MAX_UNIFIED_REQUEST_BODY_BYTES
        if request.url.path in ("/api/unified/analyze", "/api/unified/submit")
        else MAX_REQUEST_BODY_BYTES
    )
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            declared_size = int(content_length)
        except ValueError:
            return JSONResponse(
                status_code=400,
                content={"detail": "Invalid request."},
            )
        if declared_size < 0 or declared_size > body_limit:
            return JSONResponse(
                status_code=413,
                content={"detail": "Request body is too large."},
            )

    body = await request.body()
    if len(body) > body_limit:
        return JSONResponse(
            status_code=413,
            content={"detail": "Request body is too large."},
        )
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def safe_validation_error(request: Request, error: RequestValidationError):
    """Avoid echoing submitted values from framework validation errors."""
    if request.url.path in {"/api/unified/analyze", "/api/unified/submit"} and any(
        issue["type"] == "unified_minimum_words" for issue in error.errors()
    ):
        return JSONResponse(status_code=422, content={"detail": MIN_TEXT_WORDS_MESSAGE})
    if request.url.path == "/api/schizophrenia/analyze":
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid text submission. Provide non-empty text of at most 4000 characters."},
        )
    if request.url.path == "/api/bipolar/analyze":
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid bipolar screening submission. Please review all responses."},
        )
    if request.url.path == "/api/anxiety/analyze":
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid anxiety screening submission. Provide exactly seven integer responses from 0 to 3."},
        )
    if request.url.path == "/api/unified/analyze":
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid text submission. Provide non-empty text of at most 4000 characters."},
        )
    if request.url.path == "/api/unified/submit":
        allowed_fields = {
            "text", "phq9_responses", "gad7_responses", "context_answers",
            "bipolar_answers",
        }
        fields = sorted({
            next(
                (str(part) for part in issue.get("loc", ()) if part in allowed_fields),
                "unknown_field",
            )
            for issue in error.errors()
        })
        logger.warning(
            "unified submission request validation failed (fields=%s)",
            fields,
        )
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid unified assessment submission. Review the required fields and try again."},
        )
    return JSONResponse(
        status_code=422,
        content={"detail": "Invalid assessment submission. Please review your answers."},
    )


@app.post("/api/depression/submit")
def submit_depression_assessment(payload: DepressionAssessmentRequest):
    """Validate the answers and return a score-free individual screening report."""
    try:
        validate_unified_assessment_submission(
            payload.phq9_responses,
            payload.gad7_responses,
            payload.context_answers,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception:
        raise HTTPException(
            status_code=500,
            detail="The assessment could not be processed. Please try again.",
        ) from None

    try:
        # Keep the complete structured result available inside the server while
        # returning only what the current React UI needs.
        assessment_result = build_unified_assessment_result(
            payload.phq9_responses,
            payload.gad7_responses,
            payload.context_answers,
        )
        canonical = canonical_results_from_assessment(assessment_result)
        gad7_summary = (
            "Anxiety-related screening: "
            f"your responses fell in the {assessment_result['questionnaire_results']['GAD-7']['severity']} range. "
            "This is a screening result, not a diagnosis."
        )
        report = build_screening_report(
            report_mode="individual_depression",
            phq9_responses=payload.phq9_responses,
            gad7_responses=payload.gad7_responses,
            context_answers=payload.context_answers,
            canonical_results=canonical,
            external_llm_consent=payload.external_llm_consent,
        )
        supplemental_summary = [gad7_summary] if report["status"] == "complete" else []
        report_markdown = render_screening_report_markdown(
            report, supplemental_summary=supplemental_summary
        )
        report = screening_report_for_display(report)
        report["supplemental_summary"] = supplemental_summary
    except Exception as error:
        # Do not let an unexpected exception include request data in the HTTP
        # response or escape to default traceback logging.
        logger.error(
            "depression report generation failed (error_type=%s)",
            type(error).__name__,
        )
        raise HTTPException(
            status_code=503,
            detail="The screening report is temporarily unavailable. Please try again later.",
        ) from None

    return {
        "status": "received",
        "message": "Your responses were received.",
        "report": report,
        "report_markdown": report_markdown,
    }


@app.get("/api/report/config")
def report_configuration():
    """Expose only the active provider name so consent wording is accurate."""
    return get_llm_configuration()


app.include_router(schizophrenia_router)
app.include_router(bipolar_router)
app.include_router(anxiety_router)
app.include_router(unified_router)
