"""Turns a PDF, Markdown or text file into lines tagged with page and heading.

Page numbers are the position of the page in the PDF file (first page = 1),
which can differ from the number printed on the page.
"""
import re
from collections import Counter
from dataclasses import dataclass
from html.parser import HTMLParser
from math import hypot
from pathlib import Path

from .cleaning import clean_pages, normalise


@dataclass
class Line:
    text: str
    page: int | None
    heading: bool = False


_NUMBERED = re.compile(r"^\d+(\.\d+)*\.?\s+[A-Z]")


def looks_like_heading(text: str) -> bool:
    """Fallback for headings that are not set apart by their font."""
    if not 3 <= len(text) <= 90 or len(text.split()) > 12:
        return False
    if text[0] in "•-*" or text.endswith((".", ",", ";", ":")):
        return False
    if _NUMBERED.match(text) or (text.endswith("?") and text[0].isupper()):
        return True
    letters = [c for c in text if c.isalpha()]
    return len(letters) > 5 and all(c.isupper() for c in letters)


def _key(text: str) -> str:
    return re.sub(r"\W+", "", normalise(text)).lower()


def _read_pdf(path: Path) -> tuple[list[list[str]], list[set[str]]]:
    """Return each page's lines, and the lines set in a heading-like font."""
    from pypdf import PdfReader

    pages, styled, sizes = [], [], Counter()
    for page in PdfReader(path).pages:
        runs = []

        def visit(text, cm, tm, font, size, runs=runs):
            if not text.strip():
                return
            scale = hypot(tm[2], tm[3]) * hypot(cm[2], cm[3])
            name = str((font or {}).get("/BaseFont", ""))
            for part in text.split("\n"):
                if part.strip():
                    runs.append((part.strip(), round(size * scale, 1),
                                 "Bold" in name))

        pages.append((page.extract_text(visitor_text=visit) or "").split("\n"))
        styled.append(runs)
        for text, size, _ in runs:
            sizes[size] += len(text)

    body = sizes.most_common(1)[0][0] if sizes else 0
    headings = [
        {_key(t) for t, size, bold in runs
         if len(t) <= 90 and (size >= body * 1.12 or (bold and size >= body))
         and not t.endswith((".", ",", ";"))}
        for runs in styled
    ]
    return pages, headings


def load_pdf(path: Path) -> list[Line]:
    pages, styled = _read_pdf(path)
    lines = []
    for number, (raw, headings) in enumerate(zip(clean_pages(pages), styled), 1):
        for text in raw:
            is_heading = bool(_key(text)) and (_key(text) in headings
                                               or looks_like_heading(text))
            lines.append(Line(text, number, is_heading))
    return lines


def load_text(path: Path) -> list[Line]:
    content = path.read_text(encoding="utf-8-sig")
    content = re.sub(r"<!--.*?-->", "", content, flags=re.S)
    markdown = path.suffix.lower() == ".md"
    lines = []
    for raw in content.split("\n"):
        text = normalise(raw)
        if not text:
            continue
        if markdown and text.startswith("#"):
            lines.append(Line(text.lstrip("#").strip(), None, True))
        else:
            lines.append(Line(text, None,
                              not markdown and looks_like_heading(text)))
    return lines


class _ArticleText(HTMLParser):
    """Extract article headings and prose while ignoring site furniture."""
    _BLOCKED = {"script", "style", "nav", "header", "footer", "aside",
                "form", "svg", "noscript"}
    _TEXT_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "li"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines: list[Line] = []
        self._blocked = 0
        self._current_tag: str | None = None
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs):
        if tag in self._BLOCKED:
            self._blocked += 1
        elif not self._blocked and tag in self._TEXT_TAGS:
            self._current_tag = tag
            self._parts = []

    def handle_endtag(self, tag: str):
        if tag in self._BLOCKED:
            self._blocked = max(0, self._blocked - 1)
        elif not self._blocked and tag == self._current_tag:
            text = normalise(" ".join(self._parts))
            if text:
                self.lines.append(Line(text, None, tag.startswith("h")))
            self._current_tag = None
            self._parts = []

    def handle_data(self, data: str):
        if not self._blocked and self._current_tag:
            self._parts.append(data)


def load_html(path: Path) -> list[Line]:
    """Read the article body from an official HTML publication page."""
    parser = _ArticleText()
    parser.feed(path.read_text(encoding="utf-8-sig"))
    parser.close()
    return parser.lines


def load(path: Path) -> list[Line]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return load_pdf(path)
    if suffix in (".html", ".htm"):
        return load_html(path)
    if suffix in (".md", ".txt"):
        return load_text(path)
    raise ValueError(f"unsupported file type: {path.name}")
