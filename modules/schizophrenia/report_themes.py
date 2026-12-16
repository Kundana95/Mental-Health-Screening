"""Conservative, local-only themes from explicit first-person text.

These are wording cues for a report, not symptoms or classifier features. They
cannot reliably interpret sarcasm, quotations, or complex negation.
"""

import re


_THEMES = (
    ("feeling suspicious", r"\b(?:suspicious|being watched|people are watching me)\b"),
    ("hearing voices", r"\b(?:hearing voices|hear voices|voices that others|voices when)\b"),
    ("difficulty trusting others", r"\b(?:difficulty trusting|hard to trust|cannot trust|can't trust|trouble trusting)\b"),
    ("confusing thoughts", r"\b(?:confusing thoughts|thoughts (?:feel|are|seem) (?:confusing|confused|jumbled)|thoughts are hard to follow)\b"),
    ("pulling away from others", r"\b(?:social withdrawal|withdrawing from (?:people|others)|avoid(?:ing)? (?:people|others)|isolat(?:e|ing) myself)\b"),
    ("sleep difficulties", r"\b(?:cannot sleep|can't sleep|trouble sleeping|difficulty sleeping|sleep (?:is|has been) (?:poor|difficult)|affects? (?:my )?sleep)\b"),
    ("effects on studies", r"\b(?:affects? (?:my )?(?:studies|study|school)|struggling (?:with|in) (?:my )?(?:studies|school)|hard to (?:study|concentrate on my studies))\b"),
)
_FIRST_PERSON = re.compile(r"\b(?:i|i'm|i've|i've been|my|myself)\b", re.I)
_UNCERTAIN = re.compile(r"\b(?:not|never|no longer|don't|do not|doesn't|didn't|without|if|hypothetical|fictional|pretend)\b", re.I)


def reported_text_themes(text):
    """Return only recognized themes in clear first-person sentences.

    Keep raw text out of the output and external prompts. Ambiguous or negated
    sentences are skipped rather than interpreted as reported experiences.
    """
    if not isinstance(text, str):
        return []
    sentences = re.split(r"(?<=[.!?])\s+|[\r\n]+", text[:4000])
    return [label for label, pattern in _THEMES if any(
        _FIRST_PERSON.search(sentence) and not _UNCERTAIN.search(sentence)
        and not re.search(r'["“”]', sentence) and re.search(pattern, sentence, re.I)
        for sentence in sentences
    )]
