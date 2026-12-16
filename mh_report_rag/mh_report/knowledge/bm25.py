"""Okapi BM25 keyword search, small enough to read in one sitting.

BM25 scores a passage higher when it contains the query's words often, when
those words are rare across all passages, and when the passage is short.
"""
import math
import re
from collections import Counter

K1 = 1.5      # how quickly repeating a word stops adding score
B = 0.75      # how strongly long passages are penalised

_TOKEN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_STOPWORDS = frozenset(
    "a an and are as at be been being but by can could do does for from had "
    "has have how i if in into is it its me my of on or our should so than "
    "that the their them then there these they this those to was we were what "
    "when where which who why will with would you your".split())


def _singular(word: str) -> str:
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def tokenize(text: str) -> list[str]:
    """Lower-case words. "GAD-7" also yields "gad7", so either spelling matches."""
    tokens = []
    for word in _TOKEN.findall(text.lower()):
        if "-" in word:
            tokens.append(word.replace("-", ""))
            tokens += [_singular(p) for p in word.split("-")
                       if len(p) > 1 and p not in _STOPWORDS]
        elif word not in _STOPWORDS:
            tokens.append(_singular(word))
    return tokens


class BM25:
    def __init__(self, documents: dict[str, str]):
        self.counts = {i: Counter(tokenize(t)) for i, t in documents.items()}
        self.lengths = {i: sum(c.values()) for i, c in self.counts.items()}
        self.average = sum(self.lengths.values()) / max(len(documents), 1) or 1.0
        frequency = Counter(term for c in self.counts.values() for term in c)
        n = len(documents)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5))
                    for t, f in frequency.items()}

    def matched_terms(self, query: str, doc_id: str) -> tuple[int, int]:
        """(query words found in this passage, query words). Independent of rank."""
        terms = set(tokenize(query))
        return len(terms & set(self.counts[doc_id])), len(terms)

    def search(self, query: str, allowed: set[str] | None = None) -> list[tuple[str, float]]:
        """(id, score) pairs, best first. Passages sharing no word are left out."""
        terms = set(tokenize(query))
        scores = []
        for doc_id, counts in self.counts.items():
            if allowed is not None and doc_id not in allowed:
                continue
            norm = K1 * (1 - B + B * self.lengths[doc_id] / self.average)
            score = sum(self.idf[t] * counts[t] * (K1 + 1) / (counts[t] + norm)
                        for t in terms if t in counts)
            if score > 0:
                scores.append((doc_id, score))
        return sorted(scores, key=lambda item: (-item[1], item[0]))
