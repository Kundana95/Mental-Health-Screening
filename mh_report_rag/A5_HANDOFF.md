# Handoff to Phase A5 (evaluation)

State after A4: 281 tests pass. Report structure, public schema, scoring, safety and the
main-application contract are unchanged. Report evidence now has provenance and an
abstention gate.

## What A5 should do

1. **Human verification.** A person reads the original of each source listed under
   "partly checked" or "checked only by automated reading" in
   `knowledge/EVIDENCE_AUDIT_REPORT.md`, starting with the six the report cites:
   `kroenke2001`, `levis2019`, `spitzer2006`, `nimh_caring`, `nimh_bipolar`,
   `who_anxiety`. Record the result in `sources.toml` (`verification_method`).
2. **Download the originals** into `knowledge/documents/` (list: `python -m
   mh_report.knowledge status`), then rebuild, so passages come from documents as well
   as summaries.
3. **Harder, independent query set.** Write paraphrase, near-miss and out-of-scope
   queries without looking at the passages; have a second person label them. The
   current 42 were written by an AI.
4. **Calibrate the gate** (`min_terms`, `min_term_fraction` in `slots.py`) on that set,
   and decide whether hybrid retrieval is worth switching on in the integration.
5. **Synthetic assessment suite** for the whole report: bands across both modes, safety
   precedence, Under 18, missing context, mode separation, no digits, citation support,
   LLM failure and consistency. Reuse the matrices in `tests/test_public.py` and
   `tests/test_evidence.py`.
6. **Human review rubric** for wording (non-diagnostic, grounded, not alarming), done by
   at least one person other than the author, ideally a clinician.
7. Record the BGE model revision in the index marker before relying on dense search.

## Operating notes

- After pulling A4: `python -m mh_report.knowledge build` (and `index` if hybrid is used);
  the notes changed, so an old `knowledge/build/` is stale.
- Do not turn on an external LLM for real data. Real data stays on the deterministic path.

## A5 preparation status

- Added `tests/test_a5_synthetic_suite.py` for explicit PHQ-9/GAD-7 boundary cases,
  both report modes, absent context, score-free output, citation-reference consistency,
  item 9 safety during synthetic LLM failure, and under-18 support-only behavior.
- Added `knowledge/eval/queries_a5_unlabeled.toml` with 24 AI-drafted candidates,
  separate from the original query set. A second reviewer must label answerable
  passages and confirm out-of-scope cases before these can be scored. They are not
  independent or human-labelled evaluation data yet; do not calibrate the gate from
  them in their current state.
- Added `knowledge/eval/HUMAN_REVIEW_RUBRIC.md`. No human report review has been
  performed yet.
- The source downloads and human source checks in items 1–2 above remain outstanding.
- Retrieval gate calibration and a decision about hybrid search remain outstanding
  until independently labelled queries and verified source passages are available.
