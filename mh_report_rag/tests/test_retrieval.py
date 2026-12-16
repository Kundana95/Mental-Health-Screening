"""Stage 3: BM25, fusion, indexing, filtering, metadata and evaluation.

No model download is needed. A tiny stand-in embedder and an in-memory store
exercise the ranking logic; the tests marked with `chroma` use the real
ChromaDB and are skipped when it is not installed.
"""
import json
import math

import pytest

from mh_report.knowledge.bm25 import BM25, tokenize
from mh_report.knowledge.build import build
from mh_report.knowledge.evaluate import evaluate, load_queries, score_query
from mh_report.knowledge.register import load_register
from mh_report.knowledge.retrieval import (RetrievalError, Retriever,
                                           build_index, fuse, is_duplicate,
                                           load_corpus, open_store)

# Words that mean the same thing share a dimension, so "tired" can find "fatigue"
# the way a real embedding model would, while BM25 cannot.
CONCEPTS = [("sleep", "insomnia", "rest"), ("tired", "fatigue", "exhausted"),
            ("worry", "anxious", "anxiety"), ("voices", "hallucination"),
            ("exercise", "walking")]


class ConceptEmbedder:
    name = "concept-test"

    def _vector(self, text):
        words = set(tokenize(text))
        raw = [float(len(words & {tokenize(w)[0] for w in group}))
               for group in CONCEPTS] + [0.1]
        length = math.sqrt(sum(x * x for x in raw))
        return [x / length for x in raw]

    def embed_documents(self, texts):
        return [self._vector(t) for t in texts]

    def embed_query(self, text):
        return self._vector(text)


class MemoryStore:
    """Same interface as ChromaStore, with exact cosine search."""

    def __init__(self):
        self.vectors = {}
        self.collection = self

    def count(self):
        return len(self.vectors)

    def rebuild(self, chunks, embedder):
        found = embedder.embed_documents([c.embedding_text() for c in chunks])
        self.vectors = {c.chunk_id: v for c, v in zip(chunks, found)}
        return len(chunks)

    def query(self, vector, k=5, topics=None, ids=None):
        hits = [{"chunk_id": i, "distance": 1 - sum(a * b for a, b in zip(v, vector))}
                for i, v in self.vectors.items() if ids is None or i in ids]
        return sorted(hits, key=lambda h: (h["distance"], h["chunk_id"]))[:k]


NOTES = {
    "alpha": ("meta-analysis", "anxiety", "A. Alpha", "2020",
              "## Worry\n\nPeople who worry a lot may feel anxious for months.\n\n"
              "## Sleep\n\nInsomnia is common and regular sleep routines may help."),
    "beta": ("public education", "depression", "B. Beta", "",
             "## Energy\n\nFatigue can make ordinary study tasks feel much harder.\n\n"
             "## Movement\n\nWalking each day is a gentle form of exercise."),
    "gamma": ("narrative review", "schizophrenia", "C. Gamma", "2025",
              "## Perception\n\nA hallucination can include hearing voices that other people do not."),
}


def write_root(root, notes=NOTES, extra=""):
    (root / "notes").mkdir(parents=True, exist_ok=True)
    entries = []
    for source_id, (kind, topic, authors, year, body) in notes.items():
        (root / "notes" / f"{source_id}.md").write_text(body, encoding="utf-8")
        entries.append(f'''[[source]]
id = "{source_id}"
title = "Title of {source_id}"
authors = "{authors}"
published = "{year}"
url = "https://example.org/{source_id}"
evidence_type = "{kind}"
topics = ["{topic}"]
limitations = "Limit of {source_id}."
licence = "Licence of {source_id}"
use = "note"
note = "notes/{source_id}.md"
checked_on = "2026-12-10"
review_by = "2027-06-30"
''')
    (root / "sources.toml").write_text("\n".join(entries) + extra, encoding="utf-8")
    build(root)
    return root


@pytest.fixture
def root(tmp_path):
    return write_root(tmp_path)


@pytest.fixture
def retriever(root):
    embedder, store = ConceptEmbedder(), MemoryStore()
    build_index(embedder, root, store)
    return Retriever(root, embedder, store)


# ---------- keyword search ----------

def test_tokenizer_matches_both_spellings_and_plurals():
    assert "gad7" in tokenize("GAD-7") and "gad7" in tokenize("gad7")
    assert tokenize("The symptoms") == tokenize("symptom")
    assert tokenize("what is the") == []


def test_bm25_prefers_rare_words_and_skips_non_matches():
    index = BM25({"a": "common common common", "b": "common rareword",
                  "c": "nothing relevant"})
    ranked = index.search("common rareword")
    assert [i for i, _ in ranked] == ["b", "a"]
    assert index.search("absent") == []
    assert index.search("common", allowed={"a"})[0][0] == "a"
    assert BM25({}).search("anything") == []


# ---------- hybrid ranking ----------

def test_fusion_rewards_passages_both_retrievers_like():
    scores = fuse([["x", "y", "z"], ["y", "w"]])
    assert sorted(scores, key=scores.get, reverse=True) == ["y", "x", "w", "z"]
    assert scores["y"] == pytest.approx(1 / 62 + 1 / 61)


def test_dense_finds_a_synonym_that_keywords_miss(retriever):
    query = "exhausted"
    assert retriever.search(query, mode="bm25").passages == []
    for mode in ("dense", "hybrid"):
        assert retriever.search(query, mode=mode).passages[0].section == "Energy"


def test_hybrid_records_where_each_passage_ranked(retriever):
    top = retriever.search("insomnia sleep").passages[0]
    assert (top.section, top.dense_rank, top.bm25_rank) == ("Sleep", 1, 1)
    assert top.score == pytest.approx(2 / 61)
    assert top.dense_similarity > 0.9 and top.bm25_score > 0


def test_results_are_repeatable_and_ranked(retriever):
    first = retriever.search("worry and sleep", top_k=4)
    assert first == retriever.search("worry and sleep", top_k=4)
    assert [p.rank for p in first.passages] == [1, 2, 3, 4]
    scores = [p.score for p in first.passages]
    assert scores == sorted(scores, reverse=True)


# ---------- metadata ----------

def test_results_carry_all_source_metadata(retriever, root):
    passage = retriever.search("hearing voices", top_k=1).passages[0]
    record = load_register(root)["gamma"]
    assert passage.source_id == "gamma"
    assert passage.chunk_id.startswith("gamma#note-")
    assert (passage.title, passage.authors, passage.url) == (
        record.title, "C. Gamma", record.url)
    assert (passage.evidence_type, passage.tier) == ("narrative review", record.tier)
    assert passage.limitations == "Limit of gamma."
    assert passage.licence == "Licence of gamma"
    assert (passage.published, passage.content_type) == ("2025", "project_summary")
    assert passage.section == "Perception" and passage.page_start is None
    assert "project summary" in passage.citation
    assert record.to_reference().id == passage.source_id    # fits Report.references
    json.loads(retriever.search("voices").model_dump_json())


def test_page_numbers_survive_for_documents(root):
    path = root / "build" / "chunks.jsonl"
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    row = next(r for r in rows if r["section"] == "Perception")
    row.update(content_type="document", page_start=3, page_end=4)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    register = (root / "sources.toml").read_text(encoding="utf-8")
    head, tail = register.split('id = "gamma"')
    tail = tail.replace('use = "note"', 'use = "download"\nfile = "g.pdf"')
    (root / "sources.toml").write_text(head + 'id = "gamma"' + tail, encoding="utf-8")

    passage = Retriever(root).search("voices", mode="bm25").passages[0]
    assert (passage.page_start, passage.page_end) == (3, 4)
    assert "pp. 3-4" in passage.citation


# ---------- filters and duplicates ----------

def test_filters_apply_to_every_mode(retriever):
    for mode in ("hybrid", "dense", "bm25"):
        def found(**filters):
            hits = retriever.search("worry sleep fatigue voices", mode=mode,
                                    top_k=10, **filters)
            return {p.source_id for p in hits.passages}
        assert found(topics=["depression"]) == {"beta"}
        assert found(evidence_types=["meta-analysis"]) == {"alpha"}
        assert found(source_ids=["gamma"]) == {"gamma"}
        assert found(topics=["depression", "anxiety"]) == {"alpha", "beta"}
        assert found(topics=["eeg"]) == set()


@pytest.mark.parametrize("filters", [
    {"topics": ["depresion"]}, {"evidence_types": ["blog"]},
    {"source_ids": ["nobody"]}, {"topics": "anxiety"},
])
def test_misspelled_filters_are_rejected(retriever, filters):
    with pytest.raises(ValueError):
        retriever.search("sleep", **filters)


def test_repeated_text_is_returned_once(tmp_path):
    same = "## Sleep\n\nRegular sleep routines may help people who have insomnia at night."
    notes = {"one": ("meta-analysis", "general", "A", "2020", same),
             "two": ("narrative review", "general", "B", "2021", same)}
    hits = Retriever(write_root(tmp_path, notes)).search("insomnia", mode="bm25")
    assert [p.source_id for p in hits.passages] == ["one"]   # stronger evidence kept
    assert is_duplicate("a b c d e f g", "a b c d e f g h")
    assert not is_duplicate("a b c d e f g", "h i j k l m n")


def test_one_source_cannot_fill_every_place(tmp_path):
    body = "\n\n".join(
        f"## Part {w}\n\nSleep advice about {w} {w} for {w} students and {w} staff."
        for w in ("light", "noise", "caffeine", "screens", "naps"))
    notes = {"one": ("narrative review", "general", "A", "2020", body)}
    found = Retriever(write_root(tmp_path, notes))
    assert len(found.search("sleep", mode="bm25").passages) == 3
    assert len(found.search("sleep", mode="bm25", max_per_source=None).passages) == 5


# ---------- edge cases ----------

@pytest.mark.parametrize("arguments", [
    {"query": ""}, {"query": "   "}, {"query": "the of and"},
    {"query": "sleep", "top_k": 0}, {"query": "sleep", "mode": "magic"},
    {"query": "sleep", "max_per_source": 0},
    {"query": "sleep", "mode": "bm25", "min_similarity": 0.5},
])
def test_bad_arguments_are_rejected(retriever, arguments):
    with pytest.raises(ValueError):
        retriever.search(**arguments)


def test_no_evidence_gives_an_empty_result(retriever):
    result = retriever.search("zebra", mode="bm25")
    assert result.passages == [] and not result.has_evidence
    assert not retriever.search("sleep", min_similarity=1.01).has_evidence


def test_top_k_is_configurable_and_may_exceed_the_corpus(retriever):
    assert len(retriever.search("sleep", top_k=2).passages) == 2
    assert len(retriever.search("sleep", top_k=99).passages) == 5


def test_missing_build_and_missing_embedder_explain_themselves(tmp_path, root):
    with pytest.raises(RetrievalError, match="build"):
        Retriever(tmp_path / "empty")
    with pytest.raises(RetrievalError, match="embedder"):
        Retriever(root).search("sleep")          # never silently keyword-only


def test_index_must_exist_and_match_the_passages(root):
    embedder, store = ConceptEmbedder(), MemoryStore()
    with pytest.raises(RetrievalError, match="index"):
        Retriever(root, embedder, store)
    build_index(embedder, root, store)
    Retriever(root, embedder, store)

    other = ConceptEmbedder()
    other.name = "another-model"
    with pytest.raises(RetrievalError, match="out of date"):
        Retriever(root, other, store)

    (root / "notes" / "gamma.md").write_text("## New\n\nChanged text.", encoding="utf-8")
    build(root)
    with pytest.raises(RetrievalError, match="out of date"):
        Retriever(root, embedder, store)


def test_a_withdrawn_source_is_never_returned(root):
    register = (root / "sources.toml").read_text(encoding="utf-8")
    start = register.index('[[source]]\nid = "gamma"')
    (root / "sources.toml").write_text(register[:start], encoding="utf-8")
    assert {c.source_id for c in load_corpus(root)} == {"alpha", "beta"}


# ---------- real ChromaDB ----------

def test_chroma_index_persists_and_matches_the_memory_store(root):
    pytest.importorskip("chromadb")
    embedder = ConceptEmbedder()
    assert build_index(embedder, root) == 5
    assert build_index(embedder, root) == 5                  # no duplicates
    assert open_store(root).collection.count() == 5
    assert (root / "build" / "chroma").is_dir()

    chroma = Retriever(root, embedder)                       # reopened from disk
    memory = MemoryStore()
    memory.rebuild(load_corpus(root), embedder)
    reference = Retriever(root, embedder, memory)
    for query, filters in [("exhausted", {}), ("sleep worry", {"topics": ["anxiety"]}),
                           ("walking", {"source_ids": ["beta"]})]:
        ours = chroma.search(query, mode="dense", top_k=2, **filters).passages
        exact = reference.search(query, mode="dense", top_k=2, **filters).passages
        assert [p.chunk_id for p in ours] == [p.chunk_id for p in exact]
        assert ours[0].dense_similarity == pytest.approx(exact[0].dense_similarity,
                                                         abs=1e-5)


# ---------- evaluation ----------

def test_metrics_on_a_known_result(retriever):
    passages = retriever.search("sleep", mode="bm25").passages
    found = score_query(passages, ["alpha::Sleep", "gamma::Perception"])
    assert found == {"source_recall": 0.5, "passage_recall": 0.5,
                     "hit": 1.0, "mrr": 1.0}
    assert score_query([], ["alpha::Sleep"])["mrr"] == 0.0


def test_every_label_points_at_a_real_passage():
    chunks, _ = build(write=False)
    real = {f"{c.source_id}::{c.section}" for c in chunks
            if c.content_type == "project_summary"}
    queries = load_queries()
    assert len(queries) >= 40
    assert len({q["text"] for q in queries}) == len(queries)
    for q in queries:
        assert set(q["relevant"]) <= real, q["text"]
        assert (q["style"] == "unanswerable") == (not q["relevant"])


def test_keyword_baseline_on_the_real_notes(tmp_path):
    """A regression guard for the keyword half, using only committed files."""
    import shutil
    from mh_report.knowledge.register import KNOWLEDGE_DIR
    shutil.copy(KNOWLEDGE_DIR / "sources.toml", tmp_path)
    shutil.copytree(KNOWLEDGE_DIR / "notes", tmp_path / "notes")
    shutil.copytree(KNOWLEDGE_DIR / "model_cards", tmp_path / "model_cards")
    build(tmp_path)
    report = evaluate(Retriever(tmp_path), load_queries(), "bm25")
    assert report["source_recall"] >= 0.85
    assert all(p.evidence_type != "internal documentation"
               for p in Retriever(tmp_path).search(
                   "text classification model", mode="bm25").passages)
