"""Stage 2: register rules, extraction, cleaning, chunking and metadata."""
import hashlib
from datetime import date

import pytest
from pydantic import ValidationError
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from mh_report.knowledge.build import build, read_chunks
from mh_report.knowledge.chunking import MAX_WORDS, chunk_lines
from mh_report.knowledge.cleaning import (clean_pages, mentions_us_service,
                                          normalise)
from mh_report.knowledge.loaders import Line, load
from mh_report.knowledge.register import KNOWLEDGE_DIR, SourceRecord, load_register


def record(**changes) -> SourceRecord:
    data = dict(id="demo", title="Demo guide", authors="A. Author",
                published="2024", url="https://example.org/demo",
                evidence_type="public education", topics=["general"],
                limitations="Test only.", licence="none", use="download",
                file="demo.pdf", checked_on="2026-12-10",
                review_by="2027-06-30")
    return SourceRecord(**{**data, **changes})


def make_pdf(path, pages):
    """pages = list of [(heading_or_None, [body lines])]."""
    pdf = canvas.Canvas(str(path), pagesize=A4)
    for number, blocks in enumerate(pages, 1):
        pdf.setFont("Helvetica", 9)
        pdf.drawString(50, 810, "Demo Health Agency Booklet")
        y = 770
        for heading, body in blocks:
            if heading:
                pdf.setFont("Helvetica-Bold", 16)
                pdf.drawString(50, y, heading)
                y -= 26
            pdf.setFont("Helvetica", 11)
            for line in body:
                pdf.drawString(50, y, line)
                y -= 15
        pdf.setFont("Helvetica", 9)
        pdf.drawString(290, 30, str(number))
        pdf.showPage()
    pdf.save()


PAGES = [
    [("Sleep and mood", [
        "Regular sleep supports mood and concentration for many adults and",
        "a steady routine can help people who are feeling over-",
        "whelmed by their studies."])],
    [(None, [
        "This sentence continues the sleep section on the second page of",
        "the booklet."]),
     ("Getting support", [
        "A counsellor can listen and suggest next steps that suit you.",
        "Call or text 988 to reach the lifeline in the United States."])],
    [("Reprints", [
        "You may reprint this booklet without asking for any permission."])],
]


@pytest.fixture
def pdf_path(tmp_path):
    path = tmp_path / "demo.pdf"
    make_pdf(path, PAGES)
    return path


# ---------- the real register ----------

def test_register_is_valid_and_complete():
    records = load_register()
    for r in records.values():
        assert r.title and r.evidence_type and r.topics and r.limitations
    topics = {t for r in records.values() for t in r.topics}
    assert topics == {"depression", "anxiety", "bipolar", "schizophrenia",
                      "eeg", "ml_screening", "general"}


def test_every_nice_source_is_link_only():
    nice = [r for r in load_register().values() if "nice.org.uk" in r.url]
    assert nice and all(r.use == "link_only" for r in nice)


@pytest.mark.parametrize("changes", [
    {"use": "link_only"},                       # still has a file
    {"file": ""},                               # download without a file
    {"url": ""},
    {"evidence_type": "blog"},
    {"topics": ["astrology"]},
])
def test_bad_register_entries_rejected(changes):
    with pytest.raises(ValidationError):
        record(**changes)


def test_review_date():
    assert record().is_overdue(date(2027, 7, 1))
    assert not record().is_overdue(date(2027, 6, 30))


def test_every_topic_has_indexed_passages():
    chunks, manifest = build(write=False)
    for topic in ("depression", "anxiety", "bipolar", "schizophrenia", "eeg",
                  "ml_screening", "general"):
        assert any(topic in c.topics for c in chunks), topic


def test_internal_and_link_only_sources_are_never_indexed():
    records = load_register()
    chunks, _ = build(write=False)
    assert all(records[c.source_id].use in ("download", "note") for c in chunks)


def test_readable_register_is_up_to_date():
    from mh_report.knowledge.__main__ import register_table
    from mh_report.knowledge.register import KNOWLEDGE_DIR
    saved = (KNOWLEDGE_DIR / "SOURCE_REGISTER.md").read_text(encoding="utf-8")
    assert saved == register_table()


# ---------- cleaning ----------

def test_normalise_fixes_ligatures_and_spacing():
    assert normalise("  deﬁned   terms\x00 ") == "defined terms"


def test_headers_page_numbers_and_split_words():
    pages = [["Running header", f"Body text {w} self-", f"help works {w}.",
              f"More about {w}.", f"End of {w}.", str(i)]
             for i, w in enumerate(["one", "two", "three"], 1)]
    cleaned = clean_pages(pages)
    assert all("Running header" not in page for page in cleaned)
    assert cleaned[0] == ["Body text one self-help", "works one.",
                          "More about one.", "End of one."]


@pytest.mark.parametrize("text,expected", [
    ("Call or text 988.", True), ("In an emergency dial 911", True),
    ("We enrolled 6,988 participants.", False),
    ("The mean was 0.911 overall.", False),
])
def test_us_service_detection(text, expected):
    assert mentions_us_service(text) is expected


# ---------- PDF extraction and chunking ----------

def test_pdf_headings_pages_and_noise(pdf_path):
    lines = load(pdf_path)
    assert [l.text for l in lines if l.heading] == [
        "Sleep and mood", "Getting support", "Reprints"]
    text = " ".join(l.text for l in lines)
    assert "Demo Health Agency Booklet" not in text
    assert "overwhelmed" in text
    assert {l.page for l in lines} == {1, 2, 3}


def test_chunks_keep_section_pages_and_metadata(pdf_path):
    chunks = chunk_lines(load(pdf_path), record(skip_sections=["reprint"]),
                         "document")
    assert [c.section for c in chunks] == ["Sleep and mood", "Getting support"]
    sleep, support = chunks
    assert (sleep.page_start, sleep.page_end) == (1, 2)   # spans two pages
    assert (support.page_start, support.page_end) == (2, 2)
    assert sleep.citation() == "Demo guide, pp. 1-2"
    assert support.citation() == "Demo guide, p. 2"
    assert "988" not in support.text and "counsellor" in support.text
    for c in chunks:
        assert (c.source_id, c.url, c.published, c.tier, c.topics) == (
            "demo", "https://example.org/demo", "2024", 4, ["general"])
        assert c.limitations == "Test only."


def test_long_sections_split_with_overlap_and_stable_ids():
    sentences = [f"Sentence number {i} has exactly seven words." for i in range(80)]
    lines = [Line("Long", None, True)] + [Line(s, None) for s in sentences]
    chunks = chunk_lines(lines, record(), "document")
    assert len(chunks) > 1
    assert all(len(c.text.split()) <= MAX_WORDS for c in chunks)
    assert chunks[1].text.startswith(chunks[0].text.split(". ")[-1])
    assert all(any(s in c.text for c in chunks) for s in sentences)  # none lost
    again = chunk_lines(lines, record(), "document")
    assert [c.chunk_id for c in again] == [c.chunk_id for c in chunks]
    assert len({c.chunk_id for c in chunks}) == len(chunks)


def test_one_very_long_sentence_is_still_split():
    sizes = [len(c.text.split()) for c in chunk_lines(
        [Line("A", None, True)] + [Line(" ".join(f"w{i}" for i in range(500)), None)],
        record(), "document")]
    assert sizes == [220, 220, 60]


def test_markdown_note_has_no_page_numbers(tmp_path):
    note = tmp_path / "n.md"
    note.write_text("<!-- hidden -->\n# Findings\nThe study found a clear "
                    "result in a small group of adults.\n", encoding="utf-8")
    chunk, = chunk_lines(load(note), record(), "project_summary")
    assert chunk.section == "Findings" and chunk.page_start is None
    assert "hidden" not in chunk.text
    assert chunk.citation() == "Demo guide (project summary)"


def test_html_loader_extracts_article_text_and_ignores_site_chrome(tmp_path):
    path = tmp_path / "article.html"
    path.write_text("""<!doctype html><html><body>
      <nav><p>Navigation words should not be indexed.</p></nav>
      <main><h1>Support options</h1>
      <p>People can seek support from a qualified health professional.</p>
      <ul><li>Ask someone you trust for help.</li></ul></main>
      <footer><p>Footer text should not be indexed.</p></footer>
      <script>Script text should not be indexed.</script>
    </body></html>""", encoding="utf-8")
    lines = load(path)
    assert [(line.text, line.heading) for line in lines] == [
        ("Support options", True),
        ("People can seek support from a qualified health professional.", False),
        ("Ask someone you trust for help.", False),
    ]


@pytest.mark.parametrize(("source_id", "filename", "expected"), [
    ("nimh_gad", "nimh_gad.html", "Generalized Anxiety Disorder"),
    ("nimh_caring", "nimh_caring.html", "Caring for Your Mental Health"),
])
def test_restored_nimh_html_documents_are_original_pages_indexed(
        source_id, filename, expected):
    from mh_report.knowledge.register import KNOWLEDGE_DIR

    path = KNOWLEDGE_DIR / "documents" / filename
    assert path.is_file()
    lines = load(path)
    text = " ".join(line.text for line in lines)
    assert expected.casefold() in text.casefold()
    assert lines and any(line.heading for line in lines)
    record = load_register()[source_id]
    assert record.file == filename
    assert any(c.source_id == source_id and c.content_type == "document"
               for c in chunk_lines(lines, record, "document"))


def test_restored_sources_build_and_return_source_filtered_passages():
    from mh_report.knowledge.retrieval import Retriever

    queries = {
        "levis2019": "PHQ-9 screening accuracy sensitivity meta analysis",
        "nimh_depression": "depression symptoms treatment signs",
        "nimh_gad": "generalized anxiety disorder worry sleep CBT treatment",
        "nimh_bipolar": "bipolar disorder manic depressive episodes treatment",
        "nimh_schizophrenia": "schizophrenia symptoms treatment hearing voices",
        "chancellor2020": "social media mental health prediction construct validity",
        "los2026": "EEG schizophrenia clinical implementation risk of bias",
        "nimh_caring": "mental health self care when seek professional help",
        "who_dwm2020": "stress management grounding values self help skills",
        "who_mhgap2023": "mental health guideline psychosocial interventions",
    }
    records = load_register()
    chunks, manifest = build(write=False)
    assert all(manifest["sources"][source]["status"] == "ok"
               for source in queries)
    assert all(manifest["sources"][source]["document_chunks"] > 0
               for source in queries)
    assert all((KNOWLEDGE_DIR / "documents" / records[source].file).is_file()
               for source in queries)

    # Confirm the indexed passages can be retrieved from each source alone,
    # rather than merely inheriting a citation from a project-authored note.
    retriever = Retriever()
    for source, query in queries.items():
        result = retriever.search(query, top_k=1, mode="bm25",
                                  source_ids=[source],
                                  content_types=["document"])
        assert result.passages, source
        assert result.passages[0].source_id == source
        assert result.passages[0].content_type == "document"


def test_unsupported_file_type(tmp_path):
    with pytest.raises(ValueError):
        load(tmp_path / "x.docx")


# ---------- the build ----------

def toml_entry(r: SourceRecord) -> str:
    import json
    values = r.model_dump(mode="json")
    return "[[source]]\n" + "".join(f"{k} = {json.dumps(v)}\n"
                                    for k, v in values.items())


@pytest.fixture
def root(tmp_path):
    (tmp_path / "documents").mkdir()
    entries = [record(), record(id="gone", file="gone.pdf"),
               record(id="broken", file="broken.pdf")]
    (tmp_path / "sources.toml").write_text("".join(map(toml_entry, entries)),
                                           encoding="utf-8")
    make_pdf(tmp_path / "documents" / "demo.pdf", PAGES)
    (tmp_path / "documents" / "broken.pdf").write_text("not a pdf", encoding="utf-8")
    (tmp_path / "documents" / "stranger.pdf").write_text("unregistered",
                                              encoding="utf-8")
    return tmp_path


def test_build_reports_missing_broken_and_unregistered(root):
    chunks, manifest = build(root)
    status = {k: v["status"] for k, v in manifest["sources"].items()}
    assert status["demo"] == "ok"
    assert status["gone"] == "document missing"
    assert status["broken"].startswith("error")
    assert manifest["ignored_files"] == ["stranger.pdf"]
    assert manifest["sources"]["demo"]["sha256"] == hashlib.sha256(
        (root / "documents" / "demo.pdf").read_bytes()).hexdigest()
    assert read_chunks(root) == chunks      # nothing lost on disk


# ---------- vector store (skipped if chromadb is not installed) ----------

class WordCountEmbedder:
    """Stand-in for the real model: enough to test storage and filtering."""
    WORDS = ["sleep", "counsellor", "eeg", "anxiety"]

    def embed_query(self, text):
        return [text.lower().count(w) + 0.01 for w in self.WORDS]

    def embed_documents(self, texts):
        return [self.embed_query(t) for t in texts]


def test_chroma_keeps_metadata_filters_topics_and_rebuilds(tmp_path, pdf_path):
    pytest.importorskip("chromadb")
    from mh_report.knowledge.index import ChromaStore

    lines = load(pdf_path)
    chunks = (chunk_lines(lines, record(skip_sections=["reprint"]), "document")
              + chunk_lines(lines, record(id="other", topics=["eeg"]), "document"))
    store, embedder = ChromaStore(tmp_path / "db"), WordCountEmbedder()
    assert store.rebuild(chunks, embedder) == len(chunks)

    hit = store.query(embedder.embed_query("counsellor"), k=1,
                      topics=["general"])[0]
    assert (hit["source_id"], hit["section"], hit["page_start"]) == (
        "demo", "Getting support", 2)
    only_eeg = store.query(embedder.embed_query("sleep"), k=10, topics=["eeg"])
    assert only_eeg and all(h["source_id"] == "other" for h in only_eeg)

    assert store.rebuild(chunks[:1], embedder) == 1     # old entries are gone
