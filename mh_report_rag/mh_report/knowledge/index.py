"""Embedding and vector store layer, used by retrieval.py.

The rest of the code depends only on the two small interfaces below, so the
embedding model or the database can be swapped without touching ingestion.
"""
import os
from pathlib import Path
from typing import Protocol

from .chunking import Chunk


class Embedder(Protocol):
    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class SentenceTransformerEmbedder:
    """BGE small. Runs on your computer; text is never sent anywhere."""
    QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

    def __init__(self, model: str = "BAAI/bge-small-en-v1.5",
                 download: bool = True):
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        from sentence_transformers import SentenceTransformer
        self.name = model
        # download=False means: use the copy on disk and make no network calls.
        self.model = SentenceTransformer(model, local_files_only=not download)

    def embed_documents(self, texts):
        return self.model.encode(texts, normalize_embeddings=True).tolist()

    def embed_query(self, text):
        return self.embed_documents([self.QUERY_PREFIX + text])[0]


def load_embedder(model: str | None = None,
                  download: bool = False) -> SentenceTransformerEmbedder:
    """The BGE embedder, with setup problems explained in plain words."""
    from .retrieval import RetrievalError
    try:
        import chromadb  # noqa: F401  (fail early with the same advice)
        options = {"model": model} if model else {}
        return SentenceTransformerEmbedder(download=download, **options)
    except ImportError as error:
        raise RetrievalError(f"Missing library ({error.name}). "
                             "Run: pip install -r requirements-index.txt") from error
    except OSError as error:
        raise RetrievalError(
            "The embedding model could not be loaded. Run "
            "`python -m mh_report.knowledge index` once while online.\n"
            f"Details: {error}") from error


def to_metadata(chunk: Chunk) -> dict:
    """Chroma stores only simple values, so topics become true/false flags."""
    data = chunk.to_dict()
    for key in ("chunk_id", "text", "topics"):
        del data[key]
    data = {k: v for k, v in data.items() if v is not None}
    data.update({f"topic_{t}": True for t in chunk.topics})
    return data


class ChromaStore:
    def __init__(self, path: Path, name: str = "knowledge"):
        import chromadb
        from chromadb.config import Settings
        self.client = chromadb.PersistentClient(
            path=str(path), settings=Settings(anonymized_telemetry=False))
        self.name = name
        self.collection = self._open()

    def _open(self):
        # We always pass our own vectors, so Chroma needs no embedding model.
        return self.client.get_or_create_collection(
            self.name, embedding_function=None,
            configuration={"hnsw": {"space": "cosine"}})

    def rebuild(self, chunks: list[Chunk], embedder: Embedder) -> int:
        """Replace everything, so removed or retired sources really disappear."""
        self.client.delete_collection(self.name)
        self.collection = self._open()
        if chunks:
            vectors = embedder.embed_documents([c.embedding_text() for c in chunks])
            self.collection.add(
                ids=[c.chunk_id for c in chunks], embeddings=vectors,
                documents=[c.text for c in chunks],
                metadatas=[to_metadata(c) for c in chunks])
        return self.collection.count()

    def query(self, vector: list[float], k: int = 5,
              topics: list[str] | None = None,
              ids: list[str] | None = None) -> list[dict]:
        where = None
        if topics:
            flags = [{f"topic_{t}": True} for t in topics]
            where = flags[0] if len(flags) == 1 else {"$or": flags}
        found = self.collection.query(query_embeddings=[vector], n_results=k,
                                      where=where, ids=ids)
        return [{"chunk_id": i, "text": t, "distance": d, **m}
                for i, t, d, m in zip(found["ids"][0], found["documents"][0],
                                      found["distances"][0],
                                      found["metadatas"][0])]
