# Mindful: friend handover guide

Welcome! This repository contains a React website and Python API for a student mental-health screening prototype. It is not a medical device, diagnosis, or clinically validated service. Use synthetic answers while learning and testing.

## What is in the app

- **Depression**: PHQ-9 and GAD-7 scoring are separate. The PHQ-9 question 9 safety flag is handled independently of the total.
- **Academic Anxiety**: an experimental academic-pressure model. It is not GAD-7 and does not appear in All-in-One.
- **Bipolar**: an experimental classifier based on a small dataset. Its category cannot confirm or rule out a condition.
- **Schizophrenia**: experimental research-text classification and a separate EEG image workflow. Neither is a diagnosis.
- **All-in-One**: combines text classification, PHQ-9, GAD-7, bipolar answers, and optional report context as separate outputs. It excludes EEG and academic Anxiety.
- **Reports**: local RAG retrieval and report validation. Eligible adult All-in-One reports require an accepted Gemini report; the API errors if Gemini is unavailable rather than substituting a local narrative. Individual assessments retain deterministic local reports and can optionally add external narrative after explicit consent, self-reported adult age, provider configuration, and output validation.

## First run

Follow [SETUP_AND_RUN.md](SETUP_AND_RUN.md). The private handover archive contains model artifacts and ten RAG documents that are not tracked in Git. Extract it at the repository root so `local_models/` and `mh_report_rag/knowledge/documents/` paths remain intact. Never copy another person's `.env` or API key.

The app uses two Python environments: `.venv` for the main API/RAG and `.eegvenv` inside the EEG package. The browser code uses npm and `package-lock.json`. The first Python install includes large PyTorch/Transformers packages and may take time and disk space.

## How pieces connect

React route selection is in `frontend/src/App.jsx`. Page components are in `frontend/src/pages/`; they call FastAPI. The main API is `api.py`, which registers assessment routes. Assessment services are under `modules/`; the RAG engine is in `mh_report_rag/mh_report/`. The separate EEG API is `local_models/eeg_deploy_package/eeg_api.py`.

Local model files are loaded by their module. The All-in-One text classifier has five research-text categories; those scores are not clinical probabilities. Web assessment responses are processed in memory; the application does not intentionally store submitted responses or generated reports.

## Safe maintenance habits

- Keep questionnaire wording and scoring thresholds in their existing scoring modules; do not change them as a UI task.
- Preserve explicit consent, the self-reported age gate, deterministic PHQ-9 safety behavior, request schemas, and response field names.
- Do not send assessment data to a provider without explicit opt-in and review of applicable data-handling terms.
- Never log text, questionnaire answers, API keys, or returned report content.
- Keep model artifact names and paths unchanged. Do not load a new pickle/joblib artifact without verifying its provenance and compatibility.
- EEG documentation states the model did not perform better than chance on unseen participants; output is demonstration-only. Sample/validation datasets mentioned in the README are not included.
- For frontend work, read [UI_UX_CHANGE_GUIDE.md](UI_UX_CHANGE_GUIDE.md). Run tests and build before sharing changes.

## When something fails

Check the explicit Python executable and working directory, confirm model and RAG resources were extracted at expected paths, and use the documented dependency environment. If Gemini is quota-limited or unavailable, All-in-One should error; it must not produce a local substitute. Individual reports may remain local with the actual mode disclosed. Never “fix” a failure by weakening validation or removing a safety gate.

Use [HANDOVER_CHECKLIST.md](HANDOVER_CHECKLIST.md) before a demonstration or code change.
