"""Conservative self-report cues for the combined report, not model findings."""
import re

from modules.schizophrenia.report_themes import reported_text_themes

_PATTERNS = (
    ("low mood", r"\b(?:feel(?:ing)? (?:low|down|sad)|low mood|feeling depressed)\b"),
    ("loss of interest", r"\b(?:lost interest|loss of interest|little interest|no longer enjoy)\b"),
    ("persistent worry", r"\b(?:worr(?:y|ied|ying) (?:a lot|constantly|often|too much)|constant worry|can't stop worrying|cannot stop worrying)\b"),
    ("low energy", r"\b(?:feel(?:ing)? (?:exhausted|tired)|low energy|often tired)\b"),
    ("difficulty concentrating", r"\b(?:hard to concentrate|trouble concentrating|difficulty concentrating|can't concentrate|cannot concentrate)\b"),
    ("academic stress", r"\b(?:academic stress|stressed (?:about|by|with) (?:my )?(?:studies|school|college|exams)|pressure (?:from|about) (?:my )?(?:studies|school|college|exams))\b"),
)
_FIRST_PERSON = re.compile(r"\b(?:i|i'm|i've|my|myself)\b", re.I)
_AMBIGUOUS = re.compile(r"\b(?:not|never|no longer|don't|do not|doesn't|didn't|without|if|hypothetical|fictional|pretend)\b", re.I)


def broader_reported_themes(text):
    """Extract explicit first-person themes locally without transmitting raw text."""
    if not isinstance(text, str):
        return []
    sentences = re.split(r"(?<=[.!?])\s+|[\r\n]+", text[:4000])
    themes = reported_text_themes(text)
    themes.extend(label for label, pattern in _PATTERNS if any(
        _FIRST_PERSON.search(sentence) and not _AMBIGUOUS.search(sentence)
        and not re.search(r'["“”]', sentence) and re.search(pattern, sentence, re.I)
        for sentence in sentences
    ))
    return list(dict.fromkeys(themes))
