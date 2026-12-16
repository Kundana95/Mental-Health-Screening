"""Hybrid evidence retrieval over the passages built in Stage 2.

    query -> filters -> dense (BGE + Chroma) \
                                              > rank fusion -> dedup -> top k
                     -> keyword (BM25)       /

This module knows nothing about scores or safety rules, and it never leaves
your computer. Stage 4 will call Retriever.search() and receive Evidence.
"""
import hashlib
import json
from pathlib import Path

from ..schemas import Strict
from .bm25 import BM25, tokenize
from .build import read_chunks
from .chunking import Chunk
from .index import ChromaStore, Embedder
from .register import KNOWLEDGE_DIR, TIERS, Topic, load_register

MODES = ("hybrid", "dense", "bm25")
RRF_K = 60                # standard constant for reciprocal rank fusion
CANDIDATES = 50           # how deep each retriever looks before fusion
DUPLICATE_OVERLAP = 0.6   # share of 5-word runs that makes two passages "the same"


class RetrievalError(RuntimeError):
    """Something the user must fix, such as a missing or stale index."""


class Evidence(Strict):
    """One retrieved passage with everything needed to cite and judge it."""
    chunk_id: str
    source_id: str           # same ids as Report.references
    title: str
    authors: str
    url: str
    published: str
    evidence_type: str
    tier: int
    topics: list[str]
    limitations: str
    licence: str
    content_type: str        # "document" or "project_summary"
    section: str
    page_start: int | None
    page_end: int | None
    citation: str
    text: str
    rank: int
    score: float             # fused rank score: only for ordering, not a probability
    dense_rank: int | None = None
    dense_similarity: float | None = None   # cosine similarity
    bm25_rank: int | None = None
    bm25_score: float | None = None


class RetrievalResult(Strict):
    query: str
    mode: str
    passages: list[Evidence]

    @property
    def has_evidence(self) -> bool:
        return bool(self.passages)


# ---------- corpus and index ----------

def load_corpus(root: Path = KNOWLEDGE_DIR) -> list[Chunk]:
    """Built passages, minus any whose source has since been withdrawn."""
    if not (root / "build" / "chunks.jsonl").exists():
        raise RetrievalError("No passages found. Run: python -m mh_report.knowledge build")
    records = load_register(root)

    def allowed(chunk: Chunk) -> bool:
        record = records.get(chunk.source_id)
        if record is None or record.use not in ("download", "note"):
            return False
        return record.use == "download" or chunk.content_type == "project_summary"

    return [c for c in read_chunks(root) if allowed(c)]


def fingerprint(chunks: list[Chunk], embedder: Embedder) -> str:
    """Changes whenever the passages or the embedding model change."""
    digest = hashlib.sha256(getattr(embedder, "name", type(embedder).__name__).encode())
    for chunk in sorted(chunks, key=lambda c: c.chunk_id):
        digest.update(f"\0{chunk.chunk_id}\0{chunk.embedding_text()}".encode())
    return digest.hexdigest()


def open_store(root: Path = KNOWLEDGE_DIR) -> ChromaStore:
    return ChromaStore(root / "build" / "chroma")


def build_index(embedder: Embedder, root: Path = KNOWLEDGE_DIR,
                store: ChromaStore | None = None) -> int:
    """Embed every passage and replace the vector store's contents."""
    chunks = load_corpus(root)
    store = store or open_store(root)
    marker = root / "build" / "index.json"
    marker.unlink(missing_ok=True)       # a half-finished index must not look valid
    count = store.rebuild(chunks, embedder)
    marker.write_text(json.dumps({"fingerprint": fingerprint(chunks, embedder),
                                  "passages": count}, indent=2), encoding="utf-8")
    return count


# ---------- ranking ----------

def fuse(rankings: list[list[str]], k: int = RRF_K) -> dict[str, float]:
    """Reciprocal rank fusion: each list adds 1 / (k + rank) to a passage.

    Only positions are used, so cosine similarities and BM25 scores never need
    to be put on a common scale.
    """
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, chunk_id in enumerate(ranking, 1):
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1 / (k + rank)
    return scores


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = text.lower().split()
    return {tuple(words[i:i + 5]) for i in range(max(len(words) - 4, 1))}


def is_duplicate(a: str, b: str) -> bool:
    """True if one passage mostly repeats the other."""
    first, second = _shingles(a), _shingles(b)
    return len(first & second) / min(len(first), len(second)) >= DUPLICATE_OVERLAP


# ---------- search ----------

class Retriever:
    def __init__(self, root: Path = KNOWLEDGE_DIR, embedder: Embedder | None = None,
                 store: ChromaStore | None = None):
        """Without an embedder only mode="bm25" is available."""
        self.chunks = {c.chunk_id: c for c in load_corpus(root)}
        self.records = load_register(root)
        self.bm25 = BM25({i: c.embedding_text() for i, c in self.chunks.items()})
        self.embedder, self.store = embedder, None
        if embedder is not None:
            self._check_index(root, embedder)
            self.store = store or open_store(root)
            if self.store.collection.count() != len(self.chunks):
                raise RetrievalError(
                    "The vector store is incomplete. Run: python -m mh_report.knowledge index")

    def _check_index(self, root: Path, embedder: Embedder) -> None:
        marker = root / "build" / "index.json"
        saved = (json.loads(marker.read_text(encoding="utf-8"))["fingerprint"]
                 if marker.exists() else None)
        if saved != fingerprint(list(self.chunks.values()), embedder):
            raise RetrievalError(
                "The index is missing or out of date. Run: python -m mh_report.knowledge index")

    def _filter(self, topics, evidence_types, source_ids, content_types) -> set[str]:
        # A misspelled filter must fail loudly, not quietly return nothing.
        for name, wanted, known in (
                ("topic", topics, set(Topic.__args__)),
                ("evidence type", evidence_types, set(TIERS)),
                ("source id", source_ids, set(self.records)),
                ("content type", content_types, {"document", "project_summary"})):
            if wanted is not None:
                if isinstance(wanted, str):
                    raise ValueError(f"{name} filter must be a list")
                unknown = set(wanted) - known
                if unknown:
                    raise ValueError(f"unknown {name}: {', '.join(sorted(unknown))}")
        return {
            i for i, c in self.chunks.items()
            if (not topics or set(topics) & set(c.topics))
            and (not evidence_types or c.evidence_type in evidence_types)
            and (not source_ids or c.source_id in source_ids)
            and (not content_types or c.content_type in content_types)
        }

    def search(self, query: str, top_k: int = 5, mode: str = "hybrid", *,
               topics: list[str] | None = None,
               evidence_types: list[str] | None = None,
               source_ids: list[str] | None = None,
               content_types: list[str] | None = None,
               max_per_source: int | None = 3,
               min_similarity: float | None = None,
               min_matched_terms: int | None = None,
               min_term_fraction: float | None = None) -> RetrievalResult:
        """Return up to top_k passages. An empty list means no evidence found.

        min_matched_terms / min_term_fraction are an abstention gate that works in
        every mode: a passage must contain at least that many (or that share of)
        the query's own words, so a passage that only ranks well because
        something has to rank first is dropped. Untuned defaults are None.
        """
        if not query or not tokenize(query):
            raise ValueError("the query needs at least one meaningful word")
        if top_k < 1:
            raise ValueError("top_k must be at least 1")
        if max_per_source is not None and max_per_source < 1:
            raise ValueError("max_per_source must be at least 1, or None")
        if mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}")
        if mode != "bm25" and self.embedder is None:
            raise RetrievalError(f"{mode} search needs an embedder and an index")
        if mode == "bm25" and min_similarity is not None:
            raise ValueError("min_similarity applies to dense and hybrid search")

        allowed = self._filter(topics, evidence_types, source_ids, content_types)
        result = RetrievalResult(query=query, mode=mode, passages=[])
        if not allowed:
            return result
        depth = max(CANDIDATES, top_k * 10)

        dense, keyword = {}, {}
        if mode != "bm25":
            hits = self.store.query(self.embedder.embed_query(query),
                                    k=min(depth, len(allowed)), ids=sorted(allowed))
            for rank, hit in enumerate(hits, 1):
                dense[hit["chunk_id"]] = (rank, 1 - hit["distance"])
        if mode != "dense":
            for rank, (i, score) in enumerate(self.bm25.search(query, allowed)[:depth], 1):
                keyword[i] = (rank, score)

        fused = fuse([list(dense), list(keyword)])
        if min_similarity is not None:
            fused = {i: s for i, s in fused.items()
                     if i in dense and dense[i][1] >= min_similarity}
        if min_matched_terms or min_term_fraction:
            def strong_enough(i):
                found, total = self.bm25.matched_terms(query, i)
                return (found >= (min_matched_terms or 0)
                        and found >= (min_term_fraction or 0) * total)
            fused = {i: s for i, s in fused.items() if strong_enough(i)}
        # Ties go to the stronger kind of evidence.
        ordered = sorted(fused, key=lambda i: (-fused[i], self.chunks[i].tier, i))

        per_source: dict[str, int] = {}
        for chunk_id in ordered:
            chunk = self.chunks[chunk_id]
            if max_per_source and per_source.get(chunk.source_id, 0) >= max_per_source:
                continue
            if any(is_duplicate(chunk.text, p.text) for p in result.passages):
                continue
            per_source[chunk.source_id] = per_source.get(chunk.source_id, 0) + 1
            record = self.records[chunk.source_id]
            d_rank, similarity = dense.get(chunk_id, (None, None))
            k_rank, k_score = keyword.get(chunk_id, (None, None))
            result.passages.append(Evidence(
                **chunk.to_dict(), authors=record.authors, licence=record.licence,
                citation=chunk.citation(), rank=len(result.passages) + 1,
                score=fused[chunk_id], dense_rank=d_rank,
                dense_similarity=similarity, bm25_rank=k_rank, bm25_score=k_score))
            if len(result.passages) == top_k:
                break
        return result
