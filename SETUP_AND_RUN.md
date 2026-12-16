# Fresh Windows setup and run instructions

Use PowerShell from the extracted repository root. Install Python 3.13 (64-bit), Node.js/npm, and Git first. Commands use repository-relative paths, not the original developer's profile.

## 1. Restore runtime resources

Extract `Mindful_Handover.zip` into the repository root, preserving the archive folder paths. It contains source code, private model artifacts, ten RAG source documents, generated BM25 resources, and guides. Do not copy another developer's `.env` or key. The recipient needs their own Gemini key if they want eligible All-in-One reports.

## 2. Main backend and RAG environment

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.venv\Scripts\python.exe -m pip install -r mh_report_rag\requirements.txt
```

Build/check local evidence passages:

```powershell
cd mh_report_rag
..\.venv\Scripts\python.exe -m mh_report.knowledge status
..\.venv\Scripts\python.exe -m mh_report.knowledge build
cd ..
```

Expected corpus status: 30 registered sources, 1,205 passages, no missing/failed registered sources. If that differs, inspect `mh_report_rag/knowledge/RECOVERY_REPORT.md` and confirm the ten files under `knowledge/documents/`. BM25 is local; no external retrieval service is needed.

## 3. Configure Gemini locally (optional)

```powershell
Copy-Item .env.example .env
notepad .env
```

Set `GEMINI_API_KEY` to the recipient's own key. Keep it only in `.env`; Git ignores that file. The main API loads supported settings from `.env` at startup; process environment variables take precedence. Do not print the key or put it in frontend files. The template selects `gemini-3.5-flash`. At handover, quota was exhausted, so live generation may fail until access/quota is available. All-in-One returns an error when required Gemini generation fails; it does not substitute a local narrative. Individual modules retain deterministic local reports.

## 4. Frontend dependencies

```powershell
cd frontend
npm ci
cd ..
```

`package-lock.json` pins the frontend dependency graph. Do not share `node_modules/`.

## 5. EEG environment

The EEG API uses a separate environment to keep its pinned scientific packages isolated:

```powershell
cd local_models\eeg_deploy_package
py -3.13 -m venv .eegvenv
.\.eegvenv\Scripts\python.exe -m pip install --upgrade pip
.\.eegvenv\Scripts\python.exe -m pip install -r requirements.txt
cd ..\..
```

The model is `local_models/eeg_deploy_package/eeg_image_model_v2.joblib`. The EEG README references sample images and a validation CSV that were not present in the project; do not substitute participant data. EEG output is not validated for medical decisions.

## 6. Start the app

```powershell
.\start_project.bat
```

The launcher starts the main API at `127.0.0.1:8000`, separate EEG API at `127.0.0.1:8001`, Vite at `localhost:5173`, and opens a browser. To run only the main app, use two terminals.

Terminal 1 at repository root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000
```

Terminal 2:

```powershell
cd frontend
npm run dev
```

Open the URL Vite prints. Restart the backend after changing `.env`. Adult All-in-One report generation requires available Gemini quota plus explicit consent and eligible self-reported age.

## 7. Tests

```powershell
# Repository root
.\.venv\Scripts\python.exe -m pytest tests

cd mh_report_rag
..\.venv\Scripts\python.exe -m pytest
cd ..

cd local_models\eeg_deploy_package
.\.eegvenv\Scripts\python.exe -m unittest discover -s tests
cd ..\..

cd frontend
npm test
npm run build
```

EEG tests cover API/context behavior; the referenced validation dataset is absent. Synthetic or mocked tests do not establish clinical validity. Do not make live Gemini calls during routine tests; requests can consume quota.
