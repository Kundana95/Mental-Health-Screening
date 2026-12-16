# RAG source recovery report

Recovery completed: 2026-12-16. This report records the ten download sources
that were missing from the registered evidence corpus. The source IDs and
citations were retained. The two NIMH pages have no official PDF download, so
their exact publisher HTML pages are indexed in their original web format.
Before retrieval, a filename search of the project (excluding virtual
environments, dependency folders, and generated builds) found the project
summaries for some papers but no alternate copies or source archives for the
missing originals. No local backups were available to restore.

## Individual recovery record

| ID / registered name | Bibliographic metadata | Registered expected path → restored path | Bytes / SHA-256 | Identity and content verification |
| --- | --- | --- | --- | --- |
| `levis2019` | Levis B, Benedetti A, Thombs BD et al. (2019). “Accuracy of Patient Health Questionnaire-9 (PHQ-9) for screening to detect major depression: individual participant data meta-analysis.” *BMJ* 365:l1476. DOI `10.1136/bmj.l1476`; meta-analysis; depression; CC BY-NC 4.0. | `knowledge/documents/levis2019.pdf` → same | 370,536 B; `d76a5bde6e583756d68d32cd11c45b639bbc9c9ec56c5173a8136e00aefc9f56` | Recovered from the White Rose institutional repository PDF. PDF text identifies the BMJ article, DOI, title and authors. 12 pages parsed; 78 document passages indexed. [Publisher repository](https://eprints.whiterose.ac.uk/181475/1/bmj.l1476.full.pdf). |
| `nimh_depression` | National Institute of Mental Health (2024), “Depression”; public education; depression; public domain with NIMH attribution. | `knowledge/documents/nimh_depression.pdf` → same | 3,413,565 B; `a65aa4022f641f9ee87bdd2b5058fcdf0e653db5341bf3014e073843607edbd0` | Recovered from NIMH's official PDF URL. PDF title, NIMH attribution, publication number and revised-2024 statement verified; 8 pages parsed; 20 document passages indexed. [NIMH publication](https://www.nimh.nih.gov/health/publications/depression). |
| `nimh_gad` | National Institute of Mental Health (revised 2025), “Generalized Anxiety Disorder: What You Need to Know”; public education; anxiety; public domain with NIMH attribution. | Previously registered as `knowledge/documents/nimh_gad.pdf` → `knowledge/documents/nimh_gad.html` | 67,061 B; `e9a6df7214aab8489f48430f1c755236e3b109127b30b6d593febb314d71499a` | The official NIMH publication is an HTML page and offers no PDF. The exact official page was saved as HTML; its title and content were parsed, including treatment, support and help-seeking sections; 18 document passages indexed. Registry `published` was corrected from blank to 2025 based on the page's “Revised 2025” statement. This is general GAD guidance, not evidence that the separate academic anxiety questionnaire is GAD-7. [NIMH publication](https://www.nimh.nih.gov/health/publications/generalized-anxiety-disorder-gad). |
| `nimh_bipolar` | National Institute of Mental Health (2025), “Bipolar Disorder”; public education; bipolar; public domain with NIMH attribution. | `knowledge/documents/nimh_bipolar.pdf` → same | 356,512 B; `ffca449088b677c2a67035ef4af368bafa4ace8290f077b1267c0ead79d12bd7` | Recovered from NIMH's official PDF URL. Title and revised-2025 attribution verified; 8 pages parsed; 20 document passages indexed (plus 2 project-summary passages already registered). [NIMH publication](https://www.nimh.nih.gov/health/publications/bipolar-disorder). |
| `nimh_schizophrenia` | National Institute of Mental Health (2024), “Schizophrenia”; public education; schizophrenia; public domain with NIMH attribution. | `knowledge/documents/nimh_schizophrenia.pdf` → same | 2,056,798 B; `f1fb8da407c10aa74a2db667fef98793d8b741394d8cdcf823e58ff53c3a837c` | Recovered from NIMH's official PDF URL. Title, NIMH attribution and revised-2024 statement verified; 8 pages parsed; 23 document passages indexed. [NIMH publication](https://www.nimh.nih.gov/health/publications/schizophrenia). |
| `chancellor2020` | Chancellor S, De Choudhury M (2020), “Methods in predictive techniques for mental health status on social media: a critical review.” *npj Digital Medicine* 3:43. DOI `10.1038/s41746-020-0233-7`; critical review; ML screening/schizophrenia; CC BY 4.0. | `knowledge/documents/chancellor2020.pdf` → same | 1,031,564 B; `aa77fae971b5075bf157448018e00e2dd2b52479e28366199860a16c4f38ab2e` | PMC's old PDF/manifest endpoints were unavailable in this environment. The PDF was recovered from an archived copy of the PMC open-access article, then checked internally for the exact title, both authors, DOI, journal/year and CC BY 4.0 license. Its identity matches the publisher's article record; 11 pages parsed; 72 document passages indexed. The archive copy did not come with a publisher-provided binary checksum, so byte-for-byte provenance against the publisher-hosted PDF is not established. [Publisher record](https://www.nature.com/articles/s41746-020-0233-7), [PMC record](https://pmc.ncbi.nlm.nih.gov/articles/PMC7093465). |
| `los2026` | Łoś K, Waszkiewicz N (2026), “Artificial intelligence EEG biomarkers for schizophrenia diagnosis: systematic review with PROBAST+AI assessment.” *European Psychiatry* 69(1):e101. DOI `10.1192/j.eurpsy.2026.12262`; systematic review; EEG/schizophrenia/ML screening; CC BY 4.0. | `knowledge/documents/los2026.pdf` → same | 2,471,544 B; `dcf63efe9a1d56d2c7e58b16bdb26ad9cb90ab4caa53cbc47ddaadbd7e774c25` | Recovered from Cambridge Core's official article PDF. Extracted title, full author names, journal and conclusion match the record; 16 pages parsed; 69 document passages indexed. The article cautions that the evidence does not support immediate clinical implementation. [Cambridge Core article](https://www.cambridge.org/core/journals/european-psychiatry/article/artificial-intelligence-eeg-biomarkers-for-schizophrenia-diagnosis-systematic-review-with-probastai-assessment/7236B34AC19D778DD972F571C4536BF4). |
| `nimh_caring` | National Institute of Mental Health (2026), “Caring for Your Mental Health”; public education; general; public domain with NIMH attribution. | Previously registered as `knowledge/documents/nimh_caring.pdf` → `knowledge/documents/nimh_caring.html` | 64,167 B; `f128ae11a1464123f1208041e5e797b643f5b7388d44359760ffbd5cb5e98014` | NIMH publishes this item as an HTML topic page, not as a PDF. Exact official HTML page saved and parsed; title, self-care and help-seeking content verified; 9 document passages indexed (plus 2 existing project-summary passages). [NIMH topic](https://www.nimh.nih.gov/health/topics/caring-for-your-mental-health). |
| `who_dwm2020` | World Health Organization (2020), “Doing What Matters in Times of Stress: an illustrated guide”; self-help guide; general; CC BY-NC-SA 3.0 IGO. Catalog ISBN `9789240003927`; PDF contents were confirmed against the titled guide. | `knowledge/documents/who_dwm2020.pdf` → same | 3,383,689 B; `5413685924bf3041a4b1fdd14bcad9a640dac2cf823c6e840ade5862400ef5c2` | Recovered through the download link on WHO's official publication record after its former IRIS URL began returning a web shell. PDF title, WHO authorship, 132 pages and guide content verified; 104 document passages indexed. [WHO publication record](https://www.who.int/publications/i/item/9789240003927). |
| `who_mhgap2023` | World Health Organization (2023), “Mental Health Gap Action Programme (mhGAP) guideline for mental, neurological and substance use disorders,” third edition; clinical guideline; general/depression/anxiety/bipolar/schizophrenia; CC BY-NC-SA 3.0 IGO. ISBN `9789240084278`. | `knowledge/documents/who_mhgap2023.pdf` → same | 1,103,723 B; `90f1220536d6323b8d8493090a567be137ef042bc76bffc7fd391ba47cbd005b` | Recovered through WHO's current official publication download link. PDF title, edition, publisher, ISBN, 184 pages and license text verified; 760 document passages indexed. WHO says the guideline is written for non-specialist health workers, not as self-help advice. [WHO publication record](https://www.who.int/publications/i/item/9789240084278). |

The size and SHA-256 values above identify the restored local files for reproducibility; they are not publisher-issued checksums except where independently stated by the publisher. For `chancellor2020`, binary-level publisher checksum verification remains unavailable.

## Report and retrieval use

The source IDs were not removed from `sources.toml`. The active report source map is
`mh_report_rag/mh_report/generation/full_report.py` (`MODULE_SOURCES`):

- `individual_depression`: `levis2019`, `nimh_depression`, and `nimh_caring` (among other sources).
- `all_in_one`: `levis2019`, `nimh_gad`, `nimh_bipolar`, `nimh_schizophrenia`, `chancellor2020`, `nimh_caring`, and `who_mhgap2023` (among other sources). This is reference material; it does not add the separate academic Anxiety questionnaire to All-in-One.
- `academic_anxiety`: `nimh_gad`, `nimh_caring`, `who_dwm2020`, and `who_mhgap2023` (among other sources). The NIMH GAD publication is general background, not validation evidence for that academic questionnaire.
- `bipolar`: `nimh_bipolar`, `nimh_caring`, and `who_mhgap2023` (among other sources).
- `schizophrenia_text`: `nimh_schizophrenia`, `chancellor2020`, `nimh_caring`, and `who_mhgap2023` (among other sources).
- `schizophrenia_eeg`: `los2026`, `nimh_schizophrenia`, and `nimh_caring` (among other sources).

`mh_report_rag/mh_report/generation/slots.py`, `provenance.py`, and
`compose.py` also use registered source IDs for evidence retrieval or
deterministic recommendation provenance. They cite source metadata from the
same register. The individual source-filtered BM25 smoke test for every
restored ID returned a document passage with the matching source ID and
`content_type="document"`; no test hit relied only on a project summary.

## Index and verification result

- `python -m mh_report.knowledge build`: 30 registered sources, 1,205 passages, no missing or failed source entries.
- Ten source-filtered BM25 searches: 10/10 returned passages from the restored document itself.
- The restored PDFs have readable extracted text and nonzero page counts; the NIMH HTML pages yield headings and body passages without navigation/footer text.
- BM25 is constructed from `knowledge/build/chunks.jsonl` at runtime; no separate persistent BM25 database needs rebuilding. The generated chunks and manifest were rebuilt. No dense/Chroma store existed in this package at recovery time, so no vector index was rebuilt.
- `mh_report_rag/knowledge/SOURCE_REGISTER.md` was regenerated from the retained TOML register.

## Limitations

- This is technical document identity/extraction/retrieval verification, not clinical validation, human source review, or a judgment that a passage supports a particular recommendation.
- `chancellor2020.pdf` is an archived PMC open-access copy. Its publication identity and printed license were checked against the canonical publisher record, but a publisher-supplied file checksum was not available.
- WHO works use non-commercial share-alike licenses. Preserve attribution and comply with the terms before redistribution or adaptation. NIMH text is reusable with credit; images are excluded from that permission.
- Other source-register entries may intentionally be notes, link-only, or internal records. This recovery restores the ten previously missing download documents; it does not convert those other entries into originals or certify every existing source summary.
- The RAG passages are available locally. A fresh clone that does not receive these source files must obtain the license-compatible originals separately and rebuild before full-source retrieval.
