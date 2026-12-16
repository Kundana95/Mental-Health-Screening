"""Text cleaning. Deliberately conservative: it removes layout noise only."""
import re
import unicodedata
from collections import Counter

# US crisis and referral services. The report supplies Indian numbers itself,
# so a passage must never put a US number in front of the reader.
_US_SERVICES = re.compile(
    r"(?<![\d,.])(?:988|911)(?![,.]?\d)|741741|Crisis Text Line|988lifeline"
    r"|SAMHSA|findtreatment\.gov|1-800-662", re.I)

# Words that keep their hyphen when split across two lines.
_KEEP_HYPHEN = {"self", "non", "well", "long", "short", "evidence", "follow",
                "first", "high", "low", "co", "post", "pre"}


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)       # fixes ligatures like "ﬁ"
    text = "".join(c for c in text
                   if c == "\t" or unicodedata.category(c)[0] != "C")
    return " ".join(text.split())


def mentions_us_service(sentence: str) -> bool:
    return bool(_US_SERVICES.search(sentence))


def _edge_key(line: str) -> str:
    return re.sub(r"\d+", "#", line.lower())


def _join_hyphens(lines: list[str]) -> list[str]:
    joined: list[str] = []
    for line in lines:
        previous = joined[-1] if joined else ""
        match = re.search(r"([A-Za-z]+)-$", previous)
        if match and line[:1].islower():
            first, _, rest = line.partition(" ")
            hyphen = "-" if match.group(1).lower() in _KEEP_HYPHEN else ""
            joined[-1] = previous[:-1] + hyphen + first
            if rest:
                joined.append(rest)
        else:
            joined.append(line)
    return joined


def clean_pages(pages: list[list[str]]) -> list[list[str]]:
    """Drop running headers, footers and page numbers; rejoin split words."""
    pages = [[t for t in map(normalise, page) if t] for page in pages]

    # A line near the top or bottom of at least half the pages is furniture.
    counts = Counter(key for page in pages
                     for key in {_edge_key(t) for t in page[:2] + page[-2:]})
    needed = max(3, (len(pages) + 1) // 2)
    repeated = {key for key, n in counts.items() if n >= needed}

    cleaned = []
    for page in pages:
        kept = []
        for i, line in enumerate(page):
            at_edge = i < 2 or i >= len(page) - 2
            if at_edge and _edge_key(line) in repeated:
                continue
            if at_edge and re.fullmatch(r"(page\s*)?\d{1,4}", line, re.I):
                continue
            kept.append(line)
        cleaned.append(_join_hyphens(kept))
    return cleaned
