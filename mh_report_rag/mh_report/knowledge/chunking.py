"""Heading-aware chunking.

Rules: a chunk never crosses a heading, ends on a sentence where possible,
repeats one short sentence from the previous chunk, and remembers which pages
its words came from.
"""
import hashlib
import re
from dataclasses import asdict, dataclass

from .cleaning import mentions_us_service
from .loaders import Line
from .register import SourceRecord

MAX_WORDS = 220      # stays under the 512-token limit of the embedding model
OVERLAP_MAX = 40     # only repeat a sentence if it is this short
MIN_WORDS = 8

_ENDS = re.compile(r"[.?!][\"')\]]*$")
_ABBREVIATIONS = {"e.g.", "i.e.", "al.", "vs.", "dr.", "fig.", "approx."}
_BULLETS = ("•", "▪", "◦", "- ", "* ")

Word = tuple[str, int | None]        # (word, page)


@dataclass
class Chunk:
    chunk_id: str
    source_id: str
    title: str
    url: str
    published: str
    evidence_type: str
    tier: int
    topics: list[str]
    limitations: str
    content_type: str        # "document" or "project_summary"
    section: str
    page_start: int | None
    page_end: int | None
    text: str

    def embedding_text(self) -> str:
        """Title and section give a short passage the context it needs."""
        return f"{self.title}. {self.section}. {self.text}"

    def citation(self) -> str:
        label = self.title
        if self.content_type == "project_summary":
            label += " (project summary)"
        if self.page_start is None:
            return label
        if self.page_start == self.page_end:
            return f"{label}, p. {self.page_start}"
        return f"{label}, pp. {self.page_start}-{self.page_end}"

    def to_dict(self) -> dict:
        return asdict(self)


def _sections(lines: list[Line]):
    heading, body = "", []
    for line in lines:
        if line.heading:
            if body:
                yield heading, body
                heading, body = line.text, []
            else:       # two headings in a row: keep both
                heading = f"{heading}: {line.text}" if heading else line.text
        else:
            body.append(line)
    if body:
        yield heading, body


def _sentences(lines: list[Line]):
    current: list[Word] = []
    for line in lines:
        if line.text.startswith(_BULLETS) and current:
            yield current
            current = []
        for word in line.text.split():
            current.append((word, line.page))
            if _ENDS.search(word) and word.lower() not in _ABBREVIATIONS:
                yield current
                current = []
    if current:
        yield current


def _pack(sentences: list[list[Word]]) -> list[list[Word]]:
    pieces = [s[i:i + MAX_WORDS] for s in sentences
              for i in range(0, len(s), MAX_WORDS)]
    chunks: list[list[Word]] = []
    current: list[Word] = []
    last: list[Word] = []
    for sentence in pieces:
        if current and len(current) + len(sentence) > MAX_WORDS:
            chunks.append(current)
            fits = len(last) <= OVERLAP_MAX and len(last) + len(sentence) <= MAX_WORDS
            current = list(last) if fits else []
        current = current + sentence
        last = sentence
    if current:
        chunks.append(current)
    return chunks


def chunk_lines(lines: list[Line], source: SourceRecord,
                content_type: str) -> list[Chunk]:
    chunks, seen = [], set()
    skip = [s.lower() for s in source.skip_sections]
    for section, body in _sections(lines):
        if any(s in section.lower() for s in skip):
            continue
        sentences = [
            s for s in _sentences(body)
            if not mentions_us_service(" ".join(w for w, _ in s))
        ]
        for words in _pack(sentences):
            text = " ".join(w for w, _ in words)
            if len(words) < MIN_WORDS or text in seen:
                continue
            seen.add(text)
            pages = [p for _, p in words if p is not None]
            digest = hashlib.sha1(f"{section}|{text}".encode()).hexdigest()[:10]
            kind = "doc" if content_type == "document" else "note"
            chunks.append(Chunk(
                chunk_id=f"{source.id}#{kind}-{digest}",
                source_id=source.id, title=source.title, url=source.url,
                published=source.published,
                evidence_type=source.evidence_type, tier=source.tier,
                topics=list(source.topics), limitations=source.limitations,
                content_type=content_type, section=section,
                page_start=min(pages) if pages else None,
                page_end=max(pages) if pages else None, text=text))
    return chunks
