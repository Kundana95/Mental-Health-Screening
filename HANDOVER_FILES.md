# Mindful handover file inventory

This inventory describes the private release bundle and what belongs in Git. It is based on the actual project tree checked on 2026-12-16. The actual `.env`, API keys, environment folders, generated outputs, and internal A5 answer key are excluded from both the handover ZIP and Git.

## GitHub-safe source

Commit application source and documentation, Python requirements, frontend source plus `package-lock.json`, tests, design-reference PNGs, `.env.example`, the startup script, and the EEG Python source/config/tests. Git ignores trained model files, restored RAG source documents and generated passages, real `.env` files, environments, dependency directories, generated build/cache files, and the handover ZIP. These ignored runtime resources are carried in `Mindful_Handover.zip` instead. Check `git status --ignored` and the staged diff before releases; ignore rules do not untrack files already committed.

## Separate handover ZIP resources

The ZIP preserves these repository-relative paths:

| Resource | Purpose | Classification |
| --- | --- | --- |
| `local_models/mentalbert_v6/` | Individual schizophrenia-text model and tokenizer | Required for ML inference; private transfer, not GitHub |
| `local_models/mh_classifier_final_v1/` | All-in-One five-category MentalBERT bundle and adapter | Required for ML inference; private transfer, not GitHub |
| `local_models/bipolar_random_forest_model.joblib` | Bipolar experimental model | Required for ML inference; private transfer |
| `local_models/best_anxiety_model.joblib`, `local_models/anxiety_features.pkl` | Academic-anxiety model and feature order | Required for individual Anxiety route; private transfer |
| `local_models/eeg_deploy_package/eeg_image_model_v2.joblib` | EEG image model | Required for EEG inference; private transfer |
| `mh_report_rag/knowledge/documents/` | Ten restored evidence-source documents | Required for source-backed RAG build; private transfer with attribution/license |
| `mh_report_rag/knowledge/build/` | BM25 passages and manifest | RAG runtime resource; included and rebuildable from documents/notes |
| Application source, requirements, lockfile, guides, and `.env.example` | Setup and continued development | Included in ZIP and appropriate for Git after review |

The A5 human-label workbooks, query sheets, and rubric are included in the private ZIP for the collaborator's evaluation work. They will be excluded from the GitHub commit because they are evaluation-only and workbook cells contain retrieved evidence excerpts; the internal rank/answer key is excluded from both.

### Exact runtime artifact sizes

All paths below are relative to the project root and are included in the private ZIP. Byte sizes are from the inspected files on 2026-12-16.

| Exact path | Size (bytes) | Required for |
| --- | ---: | --- |
| `local_models/mentalbert_v6/model.safetensors` | 437,958,648 | Individual schizophrenia text inference |
| `local_models/mentalbert_v6/config.json` | 962 | Individual schizophrenia model configuration |
| `local_models/mentalbert_v6/tokenizer.json` | 711,494 | Individual schizophrenia text tokenization |
| `local_models/mentalbert_v6/tokenizer_config.json` | 458 | Individual model tokenizer configuration |
| `local_models/mh_classifier_final_v1/mentalbert/model.safetensors` | 437,967,876 | All-in-One five-category text inference |
| `local_models/mh_classifier_final_v1/mentalbert/config.json` | 1,017 | All-in-One model configuration |
| `local_models/mh_classifier_final_v1/mentalbert/tokenizer.json` | 711,494 | All-in-One text tokenization |
| `local_models/mh_classifier_final_v1/mentalbert/tokenizer_config.json` | 351 | All-in-One tokenizer configuration |
| `local_models/mh_classifier_final_v1/mh_predict.py` | 12,221 | All-in-One local predictor adapter |
| `local_models/mh_classifier_final_v1/info.json` | 217 | All-in-One bundle metadata |
| `local_models/bipolar_random_forest_model.joblib` | 887,133 | Bipolar inference |
| `local_models/best_anxiety_model.joblib` | 2,857 | Academic Anxiety inference |
| `local_models/anxiety_features.pkl` | 677 | Academic Anxiety feature names/order |
| `local_models/eeg_deploy_package/eeg_image_model_v2.joblib` | 2,577 | EEG inference |
| `mh_report_rag/knowledge/build/chunks.jsonl` | 1,555,003 | Current local BM25 retrieval passages |
| `mh_report_rag/knowledge/build/manifest.json` | 4,289 | Source/passage build manifest |

The ten original RAG documents included in the ZIP are `chancellor2020.pdf` (1,031,564 B), `levis2019.pdf` (370,536 B), `los2026.pdf` (2,471,544 B), `nimh_bipolar.pdf` (356,512 B), `nimh_caring.html` (64,167 B), `nimh_depression.pdf` (3,413,565 B), `nimh_gad.html` (67,061 B), `nimh_schizophrenia.pdf` (2,056,798 B), `who_dwm2020.pdf` (3,383,689 B), and `who_mhgap2023.pdf` (1,103,723 B), all under `mh_report_rag/knowledge/documents/`. Their licenses and recovery/provenance limits are in `mh_report_rag/knowledge/RECOVERY_REPORT.md`; private transfer does not itself grant permission for other redistribution.

The two MentalBERT `.safetensors` weights are each about 438 MB and exceed GitHub's 100 MB individual-file limit. Do not add model artifacts to Git. The ZIP excludes legacy Word2Vec/SVM artifacts: active classifier modules inspected do not load them. EEG README references to test images and a validation CSV are not present; its existing package tests are focused API/context tests and do not include participant data.

## Never share

- `.env`, API keys, credentials, certificates/private keys, or another developer's provider key. The recipient must configure their own key locally.
- `mh_report_rag/knowledge/eval/answer_key_internal/` and `A5_labelling_sheet.key.csv`; the internal key is excluded.
- Virtual environments (`.venv*`, `.eegvenv`), `node_modules`, caches, build output, logs, and `output/` report previews/exports.
- Real assessment responses, identifying data, private datasets, or personal reports. No such data is required by the tests or runtime setup.

`Mindful_Handover.zip` contains `.env.example` with a blank key field, never `.env`. The All-in-One adult report is strict Gemini-only; individual modules preserve deterministic local report output and can add accepted external narrative only behind their gates. Gemini live verification was deliberately not run during this release preparation because quota was exhausted.
