# UI and UX change guide

The frontend is React + Vite in `frontend/`. The Python API, assessment rules, and model code are separate.

## Main UI files

| Area | Files |
| --- | --- |
| Route selection | `frontend/src/App.jsx` |
| Dashboard/cards | `frontend/src/pages/HomePage.jsx`, `frontend/src/components/ScreeningCard.jsx`, `frontend/src/data/screenings.js` |
| Assessment screens | `frontend/src/pages/DepressionAssessment.jsx`, `AnxietyAssessment.jsx`, `BipolarAssessment.jsx`, `SchizophreniaAssessment.jsx`, `UnifiedAssessment.jsx` |
| Shared navigation/footer | `frontend/src/components/Navbar.jsx`, `Footer.jsx`, `SiteLink.jsx` |
| Consent and context | `ExternalAIConsent.jsx`, `IndividualContextForm.jsx`, `frontend/src/lib/individualContext.js` |
| Report display/export | `AssessmentReport.jsx`, `IndividualReport.jsx`, `ReportDownload.jsx`, `frontend/src/lib/printReport.js`, `frontend/src/lib/report.js` |
| Styles | `frontend/src/styles.css` |
| API helpers | `frontend/src/lib/*.js`; Vite proxy in `frontend/vite.config.js` |

Routes are `/`, `/depression`, `/anxiety`, `/bipolar`, `/schizophrenia`, and `/all-in-one`. Keep back-to-home links and browser history working. Depression uses PHQ-9 and GAD-7. `/anxiety` is academic-pressure screening, not GAD-7. EEG uses a separate API and the Schizophrenia page.

## API connections (do not casually rename)

- Depression: `POST /api/depression/submit`
- Academic Anxiety: `POST /api/anxiety/analyze`
- Bipolar: `POST /api/bipolar/analyze`
- Schizophrenia text: `POST /api/schizophrenia/analyze`
- EEG: separate service `POST /api/schizophrenia/eeg/analyze` on port 8001
- All-in-One text: `POST /api/unified/analyze`
- All-in-One full assessment/report: `POST /api/unified/submit`
- Provider readiness: `GET /api/report/config`

Preserve backend field names/types in the matching Pydantic schema. For request changes, update frontend and backend tests together. Do not make scoring or consent decisions exclusively in the browser.

## Reports and print

The backend returns validated report data. React renders that response; Markdown and Print / Save as PDF use `ReportDownload.jsx` and `printReport.js`. Preserve the print content root and generation-mode disclosure. Do not create a second narrative or fabricate report fields in the UI.

## Safe customization boundaries

Layout and theme changes generally belong in `styles.css`, reusable components, or page layout. Preserve keyboard focus, responsive behavior, readable contrast, result language, safety notices, and accessible labels.

Use caution with `modules/depression/phq9.py`, `gad7.py`, `modules/assessment_result.py`, `modules/assessment_context.py`, `modules/reporting.py`, `modules/unified/`, classifier modules, and model artifacts. These define scoring, validation, safety, consent, report contracts, or model paths. Visual changes should not edit them. PHQ-9 question 9 safety handling stays deterministic. Experimental model labels/confidence are not diagnoses or clinical probabilities.

## Checks after UI work

```powershell
cd frontend
npm test
npm run build
```

Then run relevant backend tests and check direct routes, consent, loading/errors, report rendering, and Print preview in a browser. Automated tests/builds alone do not confirm browser behavior.
