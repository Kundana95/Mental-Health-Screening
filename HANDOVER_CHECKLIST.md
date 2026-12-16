# Handover and development checklist

## Restore and configure

- [ ] Clone/download the source repository on supported Windows.
- [ ] Receive `Mindful_Handover.zip` privately and inspect it before extracting.
- [ ] Extract at the repository root; preserve `local_models/` and `mh_report_rag/knowledge/documents/` paths.
- [ ] Confirm `.env`, `.venv*`, `.eegvenv`, `node_modules`, `output/`, and the internal A5 answer key are absent from the archive.
- [ ] Create the Python 3.13 main `.venv` and separate EEG `.eegvenv`; install each requirements file only in its environment.
- [ ] Run `npm ci` in `frontend/`.
- [ ] Copy `.env.example` only if configuring a private provider key; never commit or share `.env`.
- [ ] Run RAG `status` and `build`; confirm 30 registered sources and 1,205 passages.

## Verify before demo

- [ ] Run backend, RAG, EEG, and frontend tests listed in `SETUP_AND_RUN.md`.
- [ ] Run the production frontend build.
- [ ] Start `start_project.bat`; check dashboard, assessment routes, and browser console.
- [ ] Test PHQ-9 question 9 safety behavior with synthetic answers.
- [ ] Verify All-in-One consent and self-reported age gates. If Gemini generation fails, All-in-One must error and never substitute local narrative.
- [ ] Check individual report generation-mode labels and local behavior when provider is unavailable.
- [ ] Verify results, Markdown download, and browser Print preview using synthetic data.
- [ ] Do not use a real person's responses for a public demo.

## Change the UI safely

- [ ] Read `UI_UX_CHANGE_GUIDE.md` before editing a page or report component.
- [ ] Prefer reusable frontend components/CSS for layout and color work.
- [ ] Preserve route/API contracts, questionnaire wording, keyboard focus, mobile layout, consent copy, and safety notices.
- [ ] Do not change scoring/model behavior as part of a visual task.
- [ ] Add/update focused tests for behavior changes; do not weaken assertions.
- [ ] Run frontend tests/build and relevant backend tests.
- [ ] Review `git diff --check`, status, staged diff, and staged file sizes.

## Privacy and Git workflow

- [ ] Never stage `.env`, keys, model weights, datasets, personal assessment data/reports, environments, `node_modules`, build output, logs, or the internal A5 answer key.
- [ ] Preserve private model/RAG resource paths for private transfer.
- [ ] Ensure `.env.example` has no real credential.
- [ ] Review current remote and branch before pushing; never force-push.
- [ ] Do not claim clinical validity based on engineering tests or model output.
