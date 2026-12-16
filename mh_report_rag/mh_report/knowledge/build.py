"""Builds knowledge/build/chunks.jsonl from the register."""
import hashlib
import json
from datetime import date
from pathlib import Path

from .chunking import Chunk, chunk_lines
from .loaders import load
from .register import KNOWLEDGE_DIR, SourceRecord, load_register


def _ingest(record: SourceRecord, root: Path) -> tuple[list[Chunk], dict]:
    chunks: list[Chunk] = []
    info: dict = {"use": record.use, "status": "ok"}
    if record.use in ("link_only", "internal"):
        info["status"] = "not indexed"
        return chunks, info

    if record.note:
        chunks += chunk_lines(load(root / record.note), record, "project_summary")

    if record.use == "download":
        path = root / "documents" / record.file
        if not path.exists():
            info["status"] = "document missing"
        else:
            try:
                lines = load(path)
                found = chunk_lines(lines, record, "document")
                info["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
                info["pages"] = max((l.page or 0 for l in lines), default=0)
                info["document_chunks"] = len(found)
                if not found:
                    info["status"] = "no text extracted (scanned PDF?)"
                chunks += found
            except Exception as error:     # one bad file must not stop the build
                info["status"] = f"error: {type(error).__name__}: {error}"
    info["chunks"] = len(chunks)
    return chunks, info


def build(root: Path = KNOWLEDGE_DIR, write: bool = True) -> tuple[list[Chunk], dict]:
    records = load_register(root)
    documents = root / "documents"
    present = ({p.name for p in documents.iterdir()
                if p.is_file() and not p.name.startswith(".")
                and p.name != "README.md"} if documents.exists() else set())

    chunks, sources = [], {}
    for record in records.values():
        found, info = _ingest(record, root)
        chunks += found
        sources[record.id] = info

    manifest = {
        "total_chunks": len(chunks),
        "sources": sources,
        # Files nobody registered are never read.
        "ignored_files": sorted(present - {r.file for r in records.values()}),
        "overdue_for_review": [r.id for r in records.values()
                               if r.is_overdue(date.today())],
    }
    if write:
        out = root / "build"
        out.mkdir(exist_ok=True)
        with open(out / "chunks.jsonl", "w", encoding="utf-8") as f:
            for chunk in chunks:
                f.write(json.dumps(chunk.to_dict(), ensure_ascii=False) + "\n")
        (out / "manifest.json").write_text(json.dumps(manifest, indent=2),
                                           encoding="utf-8")
    return chunks, manifest


def read_chunks(root: Path = KNOWLEDGE_DIR) -> list[Chunk]:
    with open(root / "build" / "chunks.jsonl", encoding="utf-8") as f:
        return [Chunk(**json.loads(line)) for line in f]
