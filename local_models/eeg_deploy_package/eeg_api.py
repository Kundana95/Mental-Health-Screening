
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.responses import JSONResponse
from pathlib import Path
from typing import List, Literal
from contextlib import asynccontextmanager
import math
import sys
import json

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from modules.env_config import load_project_env

load_project_env()

from modules.individual_reporting import build_individual_model_report, render_individual_model_report
from modules.assessment_context import validate_individual_context, validate_report_age_group

from eeg_inference import load, predict_eeg


MAX_FILE_SIZE = 5 * 1024 * 1024
MAX_FILES = 5
MAX_REQUEST_SIZE = 26 * 1024 * 1024


@asynccontextmanager
async def lifespan(app: FastAPI):
    load()
    print("EEG Model V2 loaded successfully!")
    yield


app = FastAPI(
    title="Mindful EEG Research API",
    lifespan=lifespan
)


@app.middleware("http")
async def limit_upload_size(request: Request, call_next):
    if request.method == "POST":
        try:
            size = int(request.headers.get("content-length", "-1"))
        except ValueError:
            size = -1

        if size < 0:
            return JSONResponse(
                status_code=411,
                content={"detail": "Valid content length required."}
            )

        if size > MAX_REQUEST_SIZE:
            return JSONResponse(
                status_code=413,
                content={"detail": "Upload is too large."}
            )

    return await call_next(request)


@app.get("/health")
def health():
    return {
        "status": "running",
        "model": "EEG Model V2"
    }


@app.post("/api/schizophrenia/eeg/analyze")
def analyze_eeg(
    files: List[UploadFile] = File(...),
    sensitivity_uv_per_mm: float = Form(...),
    paper_speed_mm_per_s: float = Form(...),
    page_seconds: float = Form(...),
    montage: Literal["bipolar", "referential"] = Form(...),
    context: str = Form("{}"),
    age_group: str = Form(""),
    external_llm_consent: str = Form("false")
):

    if not 1 <= len(files) <= MAX_FILES:
        raise HTTPException(
            status_code=400,
            detail="Upload between 1 and 5 EEG images."
        )

    settings = [
        sensitivity_uv_per_mm,
        paper_speed_mm_per_s,
        page_seconds
    ]

    if any(not math.isfinite(v) or v <= 0 for v in settings):
        raise HTTPException(
            status_code=400,
            detail="Enter valid positive EEG calibration values."
        )

    try:
        parsed_context = json.loads(context)
        parsed_context = validate_individual_context("schizophrenia_eeg", parsed_context)
        age_group = validate_report_age_group(age_group)
        if external_llm_consent not in ("true", "false"):
            raise ValueError("Consent must be true or false.")
    except (TypeError, ValueError, json.JSONDecodeError):
        raise HTTPException(status_code=422, detail="Some optional context answers are invalid.") from None

    images = []

    try:
        for index, file in enumerate(files, start=1):

            extension = Path(file.filename or "").suffix.lower()

            if extension not in [".jpg", ".jpeg", ".png"]:
                raise HTTPException(
                    status_code=400,
                    detail="Only JPG, JPEG and PNG images are supported."
                )

            data = file.file.read(MAX_FILE_SIZE + 1)

            if len(data) > MAX_FILE_SIZE:
                raise HTTPException(
                    status_code=413,
                    detail="Each image must be at most 5 MB."
                )

            if not data:
                raise HTTPException(
                    status_code=400,
                    detail="An uploaded image is empty."
                )

            images.append((f"page_{index}{extension}", data))

        result = predict_eeg(
            images,
            sensitivity_uv_per_mm=sensitivity_uv_per_mm,
            paper_speed_mm_per_s=paper_speed_mm_per_s,
            page_seconds=page_seconds,
            montage=montage
        )

        report = build_individual_model_report(
            "schizophrenia_eeg", result["result"], context=parsed_context,
            age_group=age_group, external_llm_consent=external_llm_consent == "true",
        )
        result["report"] = report
        result["report_markdown"] = render_individual_model_report(report)

        return result

    except HTTPException:
        raise

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="EEG image analysis failed."
        ) from None

    finally:
        for file in files:
            file.file.close()
