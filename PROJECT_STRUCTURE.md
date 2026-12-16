# Project structure

This tree shows the application and important runtime resources. Generated caches, environments, dependency folders, and local report output are omitted.

```text
Mini Project/
├── api.py                         Main FastAPI app and route registration
├── app.py                         Legacy Streamlit entry point (kept in tree)
├── start_project.bat              Starts API, EEG API, Vite, and browser
├── .env.example                   Safe provider config template; blank key
├── requirements-api*.txt          API and test dependency sets
├── requirements-ml.txt            Main ML/API dependencies
├── modules/
│   ├── depression/                 PHQ-9 and GAD-7 scoring
│   ├── anxiety/                    Academic-anxiety API/classifier
│   ├── bipolar/                    Bipolar API/classifier
│   ├── schizophrenia/              Text API/classifier and report themes
│   ├── unified/                    All-in-One API, assessment, text classifier
│   ├── assessment_result.py        Canonical questionnaire validation/results
│   ├── assessment_context.py       Optional context and self-reported age choices
│   ├── env_config.py               Safe project-local environment loader
│   ├── individual_reporting.py     Individual reports and optional narrative
│   └── reporting.py                Stage 4 adapter, retrieval, report rendering
├── tests/                          Backend tests and synthetic fixtures
├── frontend/
│   ├── src/App.jsx                 Path-based React router
│   ├── src/pages/                  Home and assessment pages
│   ├── src/components/             Shared navigation, consent, reports, cards
│   ├── src/lib/                    API clients, validation, report helpers
│   ├── src/styles.css              Shared responsive styles
│   ├── tests/                      Node built-in frontend tests
│   ├── package.json                Scripts and dependencies
│   └── package-lock.json           Reproducible npm dependency lock
├── local_models/
│   ├── mentalbert_v6/              Private model/tokenizer for text screening
│   ├── mh_classifier_final_v1/     Private All-in-One classifier bundle
│   ├── bipolar_random_forest_model.joblib
│   ├── best_anxiety_model.joblib
│   ├── anxiety_features.pkl
│   └── eeg_deploy_package/         Separate EEG API, inference, model, requirements
└── mh_report_rag/
    ├── mh_report/                   Stage 4 schema, retrieval, generation, validation
    ├── tests/                       Report and retrieval tests
    ├── knowledge/sources.toml       Registered sources and metadata
    ├── knowledge/documents/         Ten restored original docs (private transfer)
    ├── knowledge/notes/             Project evidence summaries
    ├── knowledge/model_cards/       Experimental module limitations
    └── knowledge/build/             Generated BM25 chunks and manifest
```

## Resource placement

Extract `Mindful_Handover.zip` into the repository root. Keep model bundle names and nested directories unchanged. Source documents belong in `mh_report_rag/knowledge/documents/`; generated BM25 data can be rebuilt from the registered documents and notes. Code and source register are Git-safe; model artifacts and original RAG documents are ignored by Git and need the private archive.

Do not extract or commit `.env`, environments, `node_modules`, generated `frontend/dist`, internal A5 answer keys, or `output/` previews. See [HANDOVER_FILES.md](HANDOVER_FILES.md) for the transfer inventory.
