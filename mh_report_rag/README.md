# mh_report: report engine used by Mindful

This Stage 4 package is integrated into the Mindful application. The root app calls it through `modules/reporting.py`; it is not a separate service. This README preserves the package's CLI and development notes, some of which describe earlier standalone stages. For current app setup and behavior, read the root `README.md`, `SETUP_AND_RUN.md`, and `HANDOVER_FILES.md`.

Experimental student research prototype. Use synthetic data only for development. It is not a diagnostic system and is not clinically validated.

## Run it

    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python -m mh_report samples/inputs/moderate_mixed.json
    python -m pytest

The standalone deterministic sample command needs no provider key. External generation needs a provider key and explicit authorization. The root application applies its own consent and self-reported age gates before external processing.

## How it works

    Assessment JSON
      -> schemas.py      reject bad input
      -> safety.py       PHQ-9 item 9 > 0 means urgent
      -> instruments.py  add up scores, pick the band
      -> policy.py       decide which ML outputs may be shown
      -> report.py       write the report from templates
      -> Report JSON

| File | What it does |
| --- | --- |
| `schemas.py` | Shape of the input and the output |
| `instruments.py` | PHQ-9 and GAD-7 wording, bands, cut-offs |
| `safety.py` | Fixed urgent-support text and helplines |
| `policy.py` | Allow-list for ML model outputs |
| `sources.py` | References cited by the report |
| `report.py` | `generate_report()`, the one function to call |

## Design decisions worth explaining in a review

- **No ML for PHQ-9 and GAD-7.** The band is a fixed function of the total.
- **Allow-list, not block-list.** A new or unlisted model is hidden by default.
  Only `bipolar_rf` is shown, and its "Type 1 / Type 2" label never is.
- **Safety is code.** It does not depend on a model being right or an API being up.
- **Under 18:** no interpretation, but helplines are still returned.
- **References are computed** from what the report cites.
- **Empty `sources`** means a fixed rule or a restatement of the person's answers.

## Current Mindful application integration

```python
from modules.reporting import build_screening_report
report = build_screening_report(...)
```

- `api.py` and `modules/unified/api.py` expose the existing FastAPI routes; `modules/reporting.py` adapts canonical main-app results to the public report contract.
- PHQ-9/GAD-7 scoring parity and PHQ-9 question 9 safety handling stay in the main application. The report engine cannot override safety handling.
- The All-in-One adult report requires all seven validated Gemini sections; provider failure or rejected output becomes an API error, never a local narrative substitute. Under-18 handling remains support-only.
- Individual assessment pages preserve deterministic local reports; accepted external narrative requires explicit consent, eligible self-reported age, and provider configuration.
- The academic Anxiety questionnaire is separate and is not GAD-7. It is not included in the All-in-One flow.
- All-in-One sends permitted derived assessment context to Gemini; submitted free text is not sent verbatim. Local BM25 retrieval supplies evidence passages to the generation prompt.
- Print/Save as PDF is browser printing of the same report content returned to the frontend.

## Adding the EEG model later

It is currently hidden. To show it, add an `eeg_schizophrenia` entry to
`ALLOWED` in `policy.py` with careful wording, limitations and tests. First
check that it was split by subject (not by EEG segment), that feature selection
happened inside the training folds, and ideally that it was tested on a second
dataset.

## Stage 2: knowledge base

    python -m mh_report.knowledge status          # what is registered and missing
    python -m mh_report.knowledge build           # writes knowledge/build/
    python -m mh_report.knowledge show spitzer2006   # read the passages
    python -m mh_report.knowledge register        # refresh SOURCE_REGISTER.md

How a document becomes passages:

    sources.toml -> loaders.py -> cleaning.py -> chunking.py -> chunks.jsonl
    (allowed?)      (pages,       (headers,      (by heading,    (text and
                     headings)     footers)       with pages)     metadata)

| Folder | Contents |
| --- | --- |
| `knowledge/sources.toml` | The source register |
| `knowledge/notes/` | Short project summaries of sources |
| `knowledge/documents/` | Documents you download (not committed) |
| `knowledge/model_cards/` | What each of your models is. Never indexed |

### Adding or updating a source

1. Add an entry to `sources.toml`.
2. Put the document in `knowledge/documents/` under the `file` name.
3. Run `build`, then `show` to check the text came out correctly.
4. To retire a source, delete its entry and build again.

### Design decisions

- **Nothing unregistered is read**, so every passage has a known origin.
- **NICE is link only.** The register rejects stored text for such sources.
- **Summaries are labelled** "(project summary)" in citations. They were
  written by an AI assistant: check each against its source before your review.
- **Model cards are never indexed**, so an excluded model cannot resurface
  through retrieval.
- **US crisis numbers are removed** from passages; the report gives Indian ones.
- **Page numbers** are the page's position in the PDF file.

### Known limits

- Tested on generated PDFs, not yet on the real downloads. Two-column journal
  layouts and the illustrated WHO guide are the likeliest to extract badly.
- Heading detection uses font size and simple rules, and can miss some.

## Stage 3: evidence retrieval

### Setup and run (Windows PowerShell)

    py -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements.txt
    pip install -r requirements-index.txt     # large: includes PyTorch

    python -m mh_report.knowledge build       # 1. ingest documents into passages
    python -m mh_report.knowledge index       # 2. embed and store (first run downloads BGE)
    python -m mh_report.knowledge search "GAD-7 severity bands"        # 3. retrieve
    python -m mh_report.knowledge.evaluate    # 4. compare hybrid, dense and keyword
    python -m pytest                          # 5. tests

On macOS or Linux use `python3 -m venv .venv` and `source .venv/bin/activate`.

Run `build` and `index` again after changing a document, a note or
`sources.toml`. Search refuses to use an index that no longer matches the text.

More search options:

    python -m mh_report.knowledge search "worry at night" --top-k 3 --topic anxiety
    python -m mh_report.knowledge search "EEG accuracy" --type meta-analysis
    python -m mh_report.knowledge search "bipolar screening" --source takwoingi2015
    python -m mh_report.knowledge search "sleep advice" --mode bm25    # no model needed
    python -m mh_report.knowledge search "sleep advice" --json

Topics: depression, anxiety, bipolar, schizophrenia, eeg, ml_screening, general.
Evidence types are listed in `register.py`.

### From Python (what Stage 4 will call)

```python
from mh_report.knowledge.index import load_embedder
from mh_report.knowledge.retrieval import Retriever

retriever = Retriever(embedder=load_embedder())      # create once, reuse
result = retriever.search("anxiety self-care", top_k=5, topics=["anxiety"])
for p in result.passages:
    print(p.source_id, p.citation, p.limitations, p.licence)
```

`result.has_evidence` is False when nothing was found. `source_id` is the same
id that `Report.references` uses.

### How retrieval works

    query -> filters -> BGE + ChromaDB (meaning) \
                                                   > merge by rank -> dedup -> top k
                     -> BM25 (exact words)        /

| File | What it does |
| --- | --- |
| `bm25.py` | Keyword scoring, no extra library |
| `index.py` | BGE embedder and the ChromaDB store |
| `retrieval.py` | `Retriever.search()`, fusion, filters, `Evidence` |
| `search_cli.py` | The `index` and `search` commands |
| `evaluate.py`, `knowledge/eval/queries.toml` | Metrics and labelled queries |

### Design decisions

- **Reciprocal rank fusion.** It uses positions only, so cosine similarity and
  BM25 scores never have to be put on one scale.
- **Filters run once, in Python,** and both retrievers search the same set.
- **No silent fallback.** Hybrid search without a valid index is an error,
  not quietly keyword-only.
- **Licence and authors** are read from the register at search time, so the
  Stage 2 passage format is unchanged.
- **A removed source is never returned,** even before a rebuild.
- **At most 3 passages per source,** and near-identical text is returned once.
- **Local only.** `index` may download the model. `search` and `evaluate` load
  it from disk. No text is sent anywhere.
- **Separate from scoring and safety.** Nothing here changes a score, a band or
  an urgent flag.

### Evaluation

`queries.toml` has 36 answerable queries and 6 that the knowledge base cannot
answer. Metrics at k=5:

- **source recall**: share of the relevant sources that were retrieved
- **passage recall**: share of the labelled passages that were retrieved
- **hit rate**: queries with at least one labelled passage retrieved
- **MRR**: how near the top the first labelled passage is

Keyword baseline on the 29 summary passages (measured):

| mode | source recall | passage recall | hit rate | MRR |
| --- | --- | --- | --- | --- |
| bm25 | 0.931 | 0.903 | 0.917 | 0.852 |

Dense and hybrid numbers are **not measured yet**. Run `evaluate` and record
them. Use `--json results.json` to save the details. Once you add documents,
add `--notes-only` to compare with the table above, because the labels point at
summary passages.

Read these numbers carefully:

- The corpus is tiny. With random embeddings, source recall was still 0.47.
- The queries, labels and summaries were all written by the same AI assistant,
  so the scores are probably optimistic. Add queries of your own.
- This measures search quality only. It is not clinical validation.

### Known limits

- The real BGE model has not been run. The embedding code was tested with a
  tiny model with random weights, which checks that it works, not how well.
- Tested on Linux. The Windows commands above have not been run by the author.
- **Search always returns something similar.** Keyword search returned passages
  for 3 of the 6 unanswerable queries. `--min-similarity` can cut weak dense
  matches, but it has no default: pick one after reading the similarity ranges
  that `evaluate` prints. The ranges may overlap.
- Keyword search misses paraphrases ("scared and tense" for anxiety).
- Duplicate detection compares wording, so a summary and its source document
  saying the same thing in different words can both be returned.
- Nothing yet turns assessment answers into queries. That belongs to Stage 4.

## Stage 4: evidence-grounded explanations (LLM behind an interface)

### Run it

    python -m mh_report.knowledge build
    python -m mh_report.knowledge index                  # once, for hybrid retrieval
    python -m mh_report.generation samples/inputs/moderate_mixed.json
    python -m mh_report.generation samples/inputs/moderate_mixed.json --retrieval bm25

That runs with no LLM and prints the Stage 1 report. To add Gemini explanations
(**synthetic data only**):

    $env:GEMINI_API_KEY = "your-key"          # PowerShell; bash: export GEMINI_API_KEY=...
    python -m mh_report.generation samples/inputs/moderate_mixed.json --llm gemini

Add `--format json` for the structured result, `--model NAME` to pick the model.
The key is read only from the environment, never from a file or the command line.
The default model name in `generation/llm.py` was **not** checked against Google's
current list: confirm it, or set `GEMINI_MODEL`.

### From Python (for your backend or Codex)

```python
from mh_report.generation import generate_enhanced_report, GeminiClient, render_markdown
from mh_report.knowledge.index import load_embedder
from mh_report.knowledge.retrieval import Retriever

retriever = Retriever(embedder=load_embedder())       # create once, reuse
result = generate_enhanced_report(assessment_dict, retriever, GeminiClient())
result.report        # the Stage 1 report, byte-for-byte what generate_report() returns
result.narrative     # LLM-written sections, each claim cited and verified
result.generation    # mode: llm | partial | template, and why anything fell back
```

`generate_enhanced_report` does not raise for LLM or retrieval trouble; it falls
back and says why in `generation.reasons`. Invalid input still raises
`ValidationError`.

### How it works

    Assessment -> generate_report()  scores, safety, template   (no LLM, unchanged)
               -> plan_slots()       which explanations are allowed, and their sources
               -> retrieve           per slot, only from that slot's source ids
               -> LLM                writes claims that cite passage labels (P1, P2)
               -> verify             citations, numbers, bands, wording, support
               -> EnhancedReport     failed sections are dropped, never shown

| File | What it does |
| --- | --- |
| `generation/slots.py` | The evidence slots: allowed sources, query, facts |
| `generation/llm.py` | `LLMClient` interface and `GeminiClient` (standard library only) |
| `generation/prompt.py` | System rules, prompt text, reply parsing |
| `generation/verify.py` | The checks on each claim |
| `generation/pipeline.py` | `generate_enhanced_report()` and the fallback logic |
| `generation/models.py` | `EnhancedReport` and its citation validator |
| `generation/render.py` | Markdown version, safety text first |

### What the LLM can and cannot do

- It writes only the `narrative` sections. It cannot change a score, band, safety
  message, helpline, next step or experimental-model note. Those stay in code.
- It sees scores, bands and symptom names, plus public research passages. It never
  sees the assessment id, age, or any experimental label.
- When the safety rule fires, the general-habits section is skipped.
- The standalone package development pipeline has its own provider/data-origin policy. In the integrated app, the app adapter controls consent and self-reported adult eligibility before it creates an external client. This remains self-reported, not identity-verified.
- Experimental model results (bipolar and any future module) appear only as the
  fixed wording in `policy.py`. The LLM is not asked to describe them.

### What gets rejected

A section is dropped, after one retry that tells the model why, if any claim:
cites a passage that was not provided or cites nothing; contains a number (digits
or phrases like "nine in ten") not in its cited passages or the person's results;
names a different band from the person's; says the person has a condition;
mentions medicines, doses, self-harm, links, causes or overconfident words; or
shares fewer than 30% of its content words with its sources.

If retrieval finds nothing from a slot's sources, or the model returns no claims,
the section is a fixed sentence saying the available research does not support a
statement. Each supported section also carries an `evidence_note` written by code:
title, evidence type, year, the source's stated limitation, and a reminder that
summaries were written by the project team.

### Limits

- **Live-service status:** a real Gemini `gemini-3.5-flash` All-in-One synthetic flow was historically verified. At handover, quota was reported exhausted; no new live Gemini call was made. Automated provider tests use fakes and are not live verification.
- **The checks are guards, not proof.** They cannot tell whether a sentence is a
  fair reading of a passage. A fluent claim that mixes up sensitivity with the
  chance a positive result is right passes all of them. Review samples by hand.
- **The restored corpus contains ten original source files.** Its recovery report records provenance and licensing limits; automated extraction checks do not amount to human or clinical review.
- **Slots are fixed in code:** PHQ-9 and GAD-7 accuracy, general habits, and bipolar
  context. Nothing else is explained by the LLM.
- **Future modules:** the generic input is `ExperimentalResult(module, version, label)`.
  A module with no entry in `policy.ALLOWED` is silently left out. To show one,
  add its fixed wording and limits there, then, if it needs research context,
  a slot in `slots.py`. EEG is not enabled: it needs its own wording and
  limitations from the model's actual output format.
- **Free-tier Gemini** may use submitted content to improve Google's products and
  has terms that bar medical use. Synthetic data only.
- Not clinically validated. Not a diagnostic tool.

## Stage 4b: score-free public reports and the unified input (A1 and A2)

**What a user may see is `PublicReport`. Never show `Report` or `EnhancedReport`:
they hold questionnaire totals for the deterministic logic.** `PublicReport` has no
field that can hold a total and refuses to be built if a digit appears anywhere
except helpline numbers, reference years and reference links. This covers the
deterministic text, generated text, fallback text and the Markdown.

### The call for the main application

```python
from mh_report.service import generate_public_report
report = generate_public_report(payload_dict, retriever, llm=None)   # -> PublicReport
```

`payload_dict` (see `samples/unified/`):

| Field | Meaning |
| --- | --- |
| `report_mode` | `all_in_one` or `individual_depression` |
| `data_origin` | `synthetic` or `real`. **Required, no default.** The standalone engine applies its own policy; the integrated app separately enforces consent, age eligibility, and provider rules. |
| `age_group` | The app's six values. Never turned into an exact age. `Under 18` gets support guidance only |
| `phq9_responses`, `gad7_responses` | Answer lists (0 to 3). GAD-7 is required for `all_in_one` |
| `context_answers` | The app's nine choices. Only sleep, stress, activity, support and current status are approved for reports; "Prefer not to say" counts as not provided |
| `bipolar_category` | The app's category, `all_in_one` only |
| `canonical` | Optional: the app's own totals, bands and item 9 flag. If they differ from this engine's recomputation, `CanonicalMismatch` is raised and nothing is generated |

Invalid input raises `ValidationError`. The classifier scores, text-classifier
labels and schizophrenia-text category are not part of this contract: keep showing
them as separate fixed cards.

### Individual depression vs all-in-one

- `individual_depression`: one depression report from the PHQ-9. The GAD-7 answers
  are not named or cited. Related experiences are restated in plain words and can
  trigger the follow-up suggestion. No other module's output is accepted.
- `all_in_one`: both questionnaires and fixed experimental category limits; the integrated app also supplies approved text/context-derived facts. Its adult report requires all seven generated sections.

### Rules enforced in code

- No totals, cut-offs, study percentages or dataset sizes in any user-facing text.
  Generated claims containing digits, "percent", "nine in ten" or "twelve" are rejected.
- Findings are described in words ("most", "some"); accuracy is never called
  "highly accurate".
- A source whose limitation contains figures needs a digit-free
  `public_limitations` in `sources.toml` (done for `kroenke2001`).
- If a narrative would break the rule, it is dropped and the deterministic report returned.

### What changed in earlier code (all additive)

`Assessment.age` is now optional, with an optional `age_group`; one of the two is
required. `report.is_minor()` uses the exact age if present, else the group.
`SourceRecord.public_limitations` and `policy.PUBLIC_LIMITATIONS` were added.
Stage 4's own tests were tightened for the no-figures rule.

The Stage 1 command `python -m mh_report` and `samples/outputs/` still print the
internal report with totals. They are developer tools: do not expose them.

### Stage 4c: the seven-section layout (A3)

`PublicReport.layout` holds the seven sections (Overview, Well-being, Areas of Concern,
Daily Life, Recommendations, When to Seek Support, Evidence and References), written by
`mh_report/compose.py` without an LLM. Every sentence is a restatement of the person's
own answers, fixed wording, or a general habit from the NIMH note (cited). Context
answers choose which habits are shown and what strengths or concerns are restated;
they never change a band. Daily-life text only repeats what the person said (the PHQ-9
difficulty answer, their status, their sleep); otherwise it says only they can tell.
Individual depression uses the same sections without any anxiety, GAD-7 or bipolar
wording. "Prefer not to say" for age gets a normal report plus an adults-only note.
`render_markdown()` prints the seven sections; LLM-written evidence notes (if any)
appear inside section 7. Not built: the LLM rewriting of sections 2 to 5 (they are
deterministic on purpose), and the pieces listed below.

## Stage 4d: evidence quality and provenance (A4)

- `sources.toml` records `verification` (`checked`, `partly_checked`, `not_checked`),
  `verified_on`, `verification_method`, `verification_notes` and `doi`. A checked
  source needs the date, method and notes; one with unknown authors cannot be fully
  checked. "Checked" means an automated reading of the original found every statement
  in our note, not that a person did.
- `python -m mh_report.knowledge audit` writes `knowledge/EVIDENCE_AUDIT.md`; the
  findings are in `knowledge/EVIDENCE_AUDIT_REPORT.md`.
- `mh_report/provenance.py` lists every fixed cited sentence with the phrases its
  source note must contain. Tests refuse any cited sentence that is not listed.
- `Retriever.search(min_matched_terms=, min_term_fraction=)` is an abstention gate used
  by the report's evidence slots; a slot without a passing passage says there is not
  enough evidence and the LLM is not asked. It is off by default elsewhere.
- Public references of sources that are not fully checked say so. Section 7 says the
  statements rest on project-written summaries.
- Notes changed, so re-run `python -m mh_report.knowledge build` (and `index`).

## Remaining evaluation and verification limits

- The ten missing registered source files were restored. See `knowledge/RECOVERY_REPORT.md` for paths, hashes, licensing notes, and the unresolved publisher-binary verification caveat for one archived paper copy.
- The A5 labeling workbook and audit are present under `knowledge/eval/`; labels still need independent review by another evaluator. No clinician review or clinical validation is implied.
- Retrieval has a small human-label sample and an imperfect hit rate. The app's BM25 setup is local; embedding/hybrid retrieval is optional and not used by the current adapter.
- Gemini live report generation was historically verified with synthetic inputs, but current quota was exhausted during this handover; no fresh live generation was attempted.
