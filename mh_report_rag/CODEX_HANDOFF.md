# Handoff to Codex: integrate `mh_report_rag` into the Mini Project

Read this whole file first. Then read `README.md` (sections "Stage 4b" and "Stage 4c").
The engine is finished and tested on its own. Your job is only the integration (Phase C).
**Do not rewrite or "improve" the engine.** If something in it seems wrong, report it
instead of changing it.

## 1. What this is

`mh_report` is a standalone Python package that turns a unified assessment into a
**score-free, evidence-grounded report** (`PublicReport`). It has two modes:

| Mode | Input needed | Output |
| --- | --- | --- |
| `individual_depression` | PHQ-9 answers (GAD-7 answers are accepted and used silently) | One depression-only report. Never names anxiety, GAD-7 or bipolar |
| `all_in_one` | PHQ-9 and GAD-7 answers, optional bipolar category | One combined report in seven sections |

Seven sections (`report.layout`): 1 Mental Health Assessment Overview, 2 Emotional and
Psychological Well-being, 3 Areas of Concern, 4 How These Experiences May Affect Daily
Life, 5 Personalized Recommendations, 6 When to Seek Professional Support,
7 Evidence and References.

## 2. Hard rules (do not break these)

1. **No PHQ-9 or GAD-7 totals, cut-offs, percentages or raw-score text may be shown to
   the user anywhere**: Depression page, All-in-One page, API responses used by the UI,
   previews, exports. Internal totals may stay in the backend for logic and tests, but
   must not be sent to the browser for display.
2. Show **only** `PublicReport`. Never serialise or display the internal `Report` or
   `EnhancedReport` (they contain totals). Do not use `python -m mh_report` output or
   `samples/outputs/` in any user-facing place.
3. Keep the safety panel (`report.safety`) at the very top of every report, always
   shown, independent of any model. PHQ-9 item 9 logic must stay as it is.
4. Individual Depression must stay an individual report. Do not mix in other modules.
5. Screening, not diagnosis. Do not add wording such as "you have depression".
6. The text-classifier scores and the schizophrenia-text result are **not** part of
   this engine. Keep them as the separate fixed cards you have today. The
   Depression_Type model and the text-based schizophrenia model stay out of any
   user-facing interpretation. Show experimental outputs only as "experimental model
   confidence", never as a clinical probability.
7. Under 18: the engine returns a support-only report (`status == "not_available"`).
   Do not replace it with an interpretation.
8. API keys come from environment variables only (`GEMINI_API_KEY`, optional
   `GEMINI_MODEL`). Never commit a key.
9. **Privacy.** Pass `data_origin="real"` for anything a real person typed. With
   `"real"` the engine never calls an external LLM and uses its deterministic report.
   Use `"synthetic"` (and an LLM) only for made-up test data. The LLM is optional; the
   report is complete without it.

## 3. Where to put it

Copy the folder `mh_report_rag/` into the project (for example
`Mini Project/backend/mh_report_rag/`) and make `mh_report` importable by adding that
folder to `sys.path` or installing it (there is no `pyproject.toml`; adding one is fine).
Dependencies: `pip install -r requirements.txt`. For hybrid search also
`pip install -r requirements-index.txt` (large; PyTorch). Then:

    python -m mh_report.knowledge build
    python -m mh_report.knowledge index      # downloads BAAI/bge-small-en-v1.5 once

If the index is missing or heavy for the demo, use `retrieval_mode="bm25"` with
`Retriever(embedder=None)`. The report text does not depend on the retrieval mode.
Create the `Retriever` **once** at application start and reuse it.

Python: tested on 3.13 and 3.14 in the engine's own environment. Run the engine's tests
inside the main app's environment before wiring anything (see section 7).

## 4. The call

```python
from mh_report.service import generate_public_report
from mh_report.knowledge.retrieval import Retriever
from mh_report.knowledge.index import load_embedder     # check the exact import in README

retriever = Retriever(embedder=load_embedder())          # once, at startup
report = generate_public_report(payload, retriever, llm=None, retrieval_mode="hybrid")
data = report.model_dump()                               # safe to return to the frontend
```

`payload` is a dict built from the main app's own fields (see `samples/unified/*.json`):

| Field | From the main app |
| --- | --- |
| `report_mode` | `"individual_depression"` for the Depression page, `"all_in_one"` for All-in-One |
| `data_origin` | `"real"` or `"synthetic"` (required, no default) |
| `assessment_id` | any id; it is never put in a prompt or the report |
| `age_group` | the app's age choice, unchanged (`Under 18`, `18–24`, `25–34`, `35–44`, `45 and above`, `Prefer not to say`; en-dashes) |
| `phq9_responses` | 9 integers 0 to 3 |
| `gad7_responses` | 7 integers 0 to 3 (required for all_in_one) |
| `phq9_difficulty` | optional 0 to 3 ("how difficult have these problems made...") |
| `context_answers` | the app's nine keys, unchanged; the engine selects what it may use |
| `bipolar_category` | the app's `bipolar.category`, all_in_one only |
| `canonical` | optional parity check, see below |

Errors: bad input raises `pydantic.ValidationError` (return HTTP 422). `CanonicalMismatch`
means the app's numbers and the engine's disagree: return a generic error and log it,
do not show a report.

**Parity check.** Pass the app's own results as `canonical` (shape in
`mh_report/adapter.py`: `CanonicalResults`) so the engine can confirm totals, bands and
the item-9 flag match. The app's PHQ-9 and GAD-7 results remain the source of truth.

## 5. What to change in the main app

1. Add a backend function (for example `build_unified_report(...)`) that maps the
   current `/api/unified/submit` data to the payload above and calls
   `generate_public_report`. Add the result to the response under a new key such as
   `report` (the `PublicReport` dict). Do the same for the individual Depression
   endpoint with `report_mode="individual_depression"`.
2. **Remove totals from what the browser displays**: raw PHQ-9/GAD-7 totals, "x out of
   27/21", score percentages, in the Depression page, All-in-One page and the API
   responses those pages read. Show the band word only (minimal, mild, moderate,
   moderately severe, severe) via the report. Keep the totals server-side if the
   existing logic needs them.
3. Frontend: render `report.safety` first, then `report.layout` as seven numbered
   sections (each has `number`, `title`, `claims[].text`, `claims[].sources`). In
   section 7 also show `report.narrative` (optional LLM evidence notes),
   `report.limitations` and `report.references` (`id`, `authors`, `year`, `title`,
   `url`). Source ids in `claims[].sources` match `references[].id`; show them as
   small citation tags. Show `report.disclaimer` at the bottom. If `status` is
   `"not_available"` show only safety, `overview` and the disclaimer. A plain, clean
   layout is enough; UI beautification is a later phase.
4. Keep the classifier-score card and the schizophrenia-text card as they are, outside
   the narrative, labelled "experimental".
5. Do not add a Markdown export that includes totals. The engine's
   `render_markdown(report)` is score-free and may be used for an export button.

## 6. Do not

- Do not change thresholds, bands, scoring, safety wording or the verifier.
- Do not send real user data to Gemini or any external API. Do not add logging of
  answers or report text.
- Do not hardcode keys, and do not commit `knowledge/build/` or any `.env`.
- Do not use the engine's age handling to guess an exact age.
- Do not add the academic Anxiety questionnaire to All-in-One (it is a different
  instrument from GAD-7 and the engine has no evidence set for it).

## 7. Checks to run and report

1. `python -m pytest` inside the engine folder, using the main app's Python. Expect
   254 passed (2 may be skipped without chromadb and sentence-transformers).
2. An end-to-end test in the main app for each mode with the three synthetic samples
   in `samples/unified/`: assert that no digit appears in any user-visible field of
   the response except helpline numbers, reference years and links (reuse
   `mh_report.public.find_numbers(report.model_dump())`, which must return `[]`).
3. A test that an urgent PHQ-9 item 9 answer shows the safety panel first, and that an
   Under 18 payload gives `status == "not_available"` with no results.
4. Search the frontend and the API for the strings "out of 27", "out of 21", `/27`,
   `/21`, `total_score`, `score_percentage` and confirm none reach the user.
5. A parity test with `canonical` set to the app's own totals and bands.
6. Report in your final message: files changed, tests run and results, and what you
   could not verify.

## 8. Known limits (state these honestly, do not hide them)

- The evidence base is 29 short passages (30 registered sources), most of them
  summaries written for this project. 10 original documents are still to be
  downloaded (`python -m mh_report.knowledge status`), and the summaries have not been
  checked against the originals by a person.
- Real Gemini output has never been tested; only a local fake server. The default
  model name is unverified.
- The text verifier is a guard, not proof of correctness. Sections 1 to 6 of the
  report are deterministic (no LLM) on purpose.
- The experimental bipolar and text models are research prototypes, not validated.
- Retrieval quality was measured only on an AI-written query set (optimistic).
- No clinician has reviewed the wording.

## 9. Update after Phase A4 (evidence quality)

The integration contract is unchanged. What differs: notes and the register changed,
so after copying the new package run `python -m mh_report.knowledge build` (and
`index` if you use hybrid search) before testing. Citations on one fixed sentence
changed (the "talk with a doctor" step now cites `nimh_caring`), and references of
sources that are not fully checked carry an extra sentence in `limitations`. Expect
281 tests. Read `knowledge/EVIDENCE_AUDIT_REPORT.md` for what is still unverified.
