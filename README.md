# Mindful

Mindful is an experimental mental-health screening-support prototype. It combines validated questionnaire scoring with separate experimental text, academic-anxiety, bipolar, and EEG model outputs. It is not a diagnostic tool and is not clinically validated.

## Requirements and setup

- Windows with Python 3.13 (64-bit) and Node.js/npm.
- The main backend uses a root `.venv`; EEG uses its own environment because its pinned scientific packages are separate.
- Model weights and the complete RAG source corpus are not tracked by Git. They are included in the private `Mindful_Handover.zip` deliverable; preserve their repository-relative paths when extracting it.

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.venv\Scripts\python.exe -m pip install -r mh_report_rag\requirements.txt

cd frontend
npm ci
cd ..

cd local_models\eeg_deploy_package
py -3.13 -m venv .eegvenv
.\.eegvenv\Scripts\python.exe -m pip install -r requirements.txt
cd ..\..

cd mh_report_rag
..\.venv\Scripts\python.exe -m mh_report.knowledge build
cd ..
```

Create a local `.env` by copying `.env.example`; then set your own Gemini API key. `.env` is ignored by Git. The backend reads supported values from `.env` without logging them. Process environment variables take precedence. Never place a real key in the example file, source code, frontend, or a shared archive.

The All-in-One report requires an accepted Gemini-generated report for eligible adults who explicitly opt in. It does not substitute a local narrative if Gemini is unavailable, quota-limited, or its output fails validation. The Gemini API quota was reported exhausted at handover time; no new live request was made during release preparation. Individual assessment pages retain deterministic local report behavior and can optionally add accepted external narrative when consent, self-reported adult age, and provider configuration gates pass. A failed individual external request leaves the local report available and is disclosed as an attempted request.

## Start the application

```powershell
.\start_project.bat
```

The launcher starts the main API (`127.0.0.1:8000`), the optional EEG API (`127.0.0.1:8001`), Vite (`localhost:5173`), and opens the browser. Start only the main API and frontend manually if you do not need EEG:

```powershell
.\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000
```

In another terminal, start React:

```powershell
cd frontend
npm run dev
```

## Assessment routes and boundaries

- `/depression` — PHQ-9 and GAD-7 scored separately; PHQ-9 question 9 safety handling is independent of total score.
- `/anxiety` — experimental academic-pressure assessment. It is not GAD-7 and is not part of All-in-One.
- `/bipolar` — experimental small-dataset model estimate.
- `/schizophrenia` — experimental text classification and a separate EEG workflow.
- `/all-in-one` — PHQ-9, GAD-7, bipolar answers, text classifiers, and optional report context. It does not include academic Anxiety or EEG.

The API routes and browser request shapes are implemented in `api.py` and `modules/*/api.py`. Questionnaire scoring, model behavior, and safety rules are separate from report generation. The combined report does not add questionnaire scores together. Experimental text-classifier values are not clinical probabilities.

## RAG and reports

The Stage 4 report engine is in `mh_report_rag/mh_report/`; the app adapter is `modules/reporting.py`. Local BM25 retrieval uses the registered notes and source documents in `mh_report_rag/knowledge/`. The recovered corpus currently reports 30 registered sources and 1,205 passages with no missing or failed registered sources. The source recovery report documents provenance and remaining source verification limits.

The UI shows a report after a successful response. Markdown download and browser Print / Save as PDF use the same returned report content. PDF export uses browser printing, not a separate PDF-generation service. The web assessment workflow does not intentionally save responses or reports to a database or file.

## Privacy, consent, and limitations

External report use is gated by explicit consent, an eligible self-reported adult age group, and provider configuration. Age is self-reported, not independently verified; direct API clients can spoof consent and age values. The app must not be described as verified adult-only processing. PHQ-9 safety handling is deterministic and not delegated to Gemini. Model labels cannot diagnose or rule out a condition. Avoid using identifying or highly sensitive information in this student prototype.

The app uses synthetic test fixtures, not clinical validation. The restored corpus includes ten source documents in addition to project notes and other registered sources; the recovery report identifies licensing and binary-verification caveats. Human clinical review has not been established. The EEG model documentation reports that its evaluation did not perform better than chance on unseen participants; its output is demonstration-only.

See [SETUP_AND_RUN.md](SETUP_AND_RUN.md), [PROJECT_STRUCTURE.md](PROJECT_STRUCTURE.md), [UI_UX_CHANGE_GUIDE.md](UI_UX_CHANGE_GUIDE.md), and [HANDOVER_CHECKLIST.md](HANDOVER_CHECKLIST.md) for setup and development details.
