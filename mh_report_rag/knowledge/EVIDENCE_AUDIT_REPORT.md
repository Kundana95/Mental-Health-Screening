# Evidence audit report (Phase A4, 2026-12-13)

The per-source table is generated: see `EVIDENCE_AUDIT.md`
(`python -m mh_report.knowledge audit`). This file records what was found and changed.

## How sources were checked, and how far that can be trusted

For 15 sources the original page or paper text was fetched from the URL in the register
and each statement in our note was compared with it. The reading was done with an
AI page-reading tool, **not by a person**, so "checked" means "found in the original by
an automated reading". Several long papers were read only up to the first 100,000
characters (Chancellor, Los, Newson and the EEG preprint), which covers the abstract and
main results but not every table. Nothing here replaces a person reading the originals.

Not obtained: the original PDFs were not downloaded into `knowledge/documents/` (the
shell has no route to those hosts). The notes are therefore still project-written
summaries; the register records that.

## Findings and what was done

| # | Finding | Risk | Action |
| --- | --- | --- | --- |
| 1 | The default report (no LLM, and always for real data) never uses retrieval; its citations are fixed in code. Nothing checked that a cited source supports the sentence. | High | New `provenance.py` lists each fixed cited sentence with phrases that must appear in the source note; tests fail on unlisted or unsupported citations. |
| 2 | "Arrange to talk with a doctor..." cited the two validation papers, which do not make that recommendation. | High | Now cites `nimh_caring` (seek professional help for symptoms lasting two weeks or more). |
| 3 | Habit wording not found on the NIMH page: "even short walks" (that is WHO wording), "balanced meals and enough water", "challenging unhelpful thoughts", "telling one person you trust". | Medium | Note and report wording corrected to the page: regular exercise such as walking; healthy, regular meals and staying hydrated; stay connected with friends or family. The unsupported line was removed. |
| 4 | Overstatements: Los 2026 "does not support clinical use" (paper: "immediate clinical implementation"); NIMH bipolar "often delayed"; GAD-7 bands "correspond" (paper: "might be interpreted"); WHO schizophrenia "fully recover" vs "remission". | Medium | Notes reworded to the sources. |
| 5 | Limitations missing from notes and register: PHQ-9 telephone interviews and cross-sectional design; GAD-7 two-week scale vs six-month interview standard, one anxiety disorder, probable diagnoses only; PHQ-9 lower accuracy against fully structured interviews and missing data in a fifth of studies; high risk of bias in several bipolar-screening studies. | Medium | Added to notes and `limitations`; user-facing versions stay free of figures. |
| 6 | Metadata gaps: no DOIs; EEG leakage preprint authors missing; WHO fact sheets had no date; MDQ meta-analysis authors still not shown on the fetched page. | Low | DOIs added where found on the page; EEG authors added (Racz, Csukly); dates added; MDQ authors left as "not recorded" and the source kept at "partly checked". |
| 7 | Bipolar screening meta-analysis (Takwoingi): the fetched page showed no title, authors or DOI, and figures were paired to instruments by list order. | Medium | Kept "partly checked". Not cited by the report. |
| 8 | Retrieval: BM25 returns any passage sharing one word with the query; hybrid search always returns the nearest dense passages. A weak passage could reach the LLM as "evidence". | Medium | New optional abstention gate (a passage must contain at least three, and 30%, of the query's own words), used by the report's evidence slots. A section without a passing passage says there is not enough evidence and the LLM is not asked. Off by default for other callers. |
| 9 | Eight "download" or "note" sources and four NICE guidelines have no indexed text (no document, no note). They look citable in the register. | Low | Marked "not checked / no indexed text" in the audit; a test fails if the report could cite any source without indexed text. |
| 10 | Every indexed passage comes from a project-written summary, not an original document. | Medium | Public references for sources not fully checked now say so; section 7 says the statements are based on project summaries. |

## Retrieval gate: what it costs

On the 42 AI-written labelled queries, with BM25 and a two-word, 30% gate: answerable
queries with a correct passage in the top five fall from 34 of 36 to 29 of 36, and
unanswerable queries still returning passages fall from 3 of 6 to 0 of 6. So the gate
is **not** switched on for general search. The report's slot queries are long, fixed
sentences, and each real slot still finds its evidence with a three-word, 30% gate
(tested). The settings were chosen by looking at these few cases, not calibrated.
Calibration needs the larger independent query set planned for A5.

## Remaining unverified evidence

- Not checked, no text indexed: `nimh_depression`, `nimh_gad`, `nimh_schizophrenia`,
  `who_dwm2020`, `who_mhgap2023`, and the NICE guidelines `nice_cg185`, `nice_cg178`,
  `nice_ng222`, `nice_cg113` (link only; AI use of NICE text needs a licence).
- Partly checked: `who_anxiety` (symptom list not fully confirmed), `takwoingi2015`,
  `mdq_meta2015` (authors unknown).
- Checked only by automated reading, by no person: all other cited sources.
- The Spitzer 2006 DOI comes from the journal record, not the fetched page.
- No clinician has reviewed any wording.
