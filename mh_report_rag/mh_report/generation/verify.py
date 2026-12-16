"""Checks on LLM output. Plain code, no model, nothing leaves the computer.

These are guards, not proof. They catch invented citations, numbers that are not
in the cited text, wrong bands, diagnostic or medical wording, and text with
little in common with its sources. They cannot prove that a sentence is a fair
reading of a passage (for example, confusing sensitivity with the chance that a
positive result is correct): a person must still review samples.
"""
import re

from ..knowledge.bm25 import tokenize
from .slots import SlotSpec

MIN_OVERLAP = 0.3     # share of a claim's content words found in its sources
MAX_CLAIMS = 4
MAX_CHARS = 450

_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_WORDS = ("one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
          "twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand")
# "nine in ten", "one out of three", "half of", "percent": figures written as words
_WORD_STAT = re.compile(rf"\b(?:(?:{_WORDS})\s+(?:in|out of)\s+(?:{_WORDS}|\d+)|"
                        rf"(?:{_WORDS}|\d+)\s+per ?cent|half of|a (?:third|quarter) of)\b", re.I)
_NAMES = re.compile(r"\b(?:PHQ|GAD)[- ]?\d\b|\b2 weeks\b", re.I)
_BANDS = re.compile(r"moderately severe|minimal|moderate\b|severe|mild", re.I)
_ABOUT_YOU = re.compile(r"\byour (?:score|total|result)|\byou scored\b", re.I)
# Totals written as words ("twelve"). "one" and "two" stay allowed: "two weeks".
_SPELLED = re.compile(r"\b(?:three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
                      r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
                      r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|"
                      r"hundred|thousand)\b", re.I)
_PERCENT = re.compile(r"\bper ?cent\w*|\bpercentage\b", re.I)
_GENERIC = {"score", "result", "range", "report", "show", "study", "research",
            "answer", "questionnaire", "also", "suggest", "level", "people"}

_BANNED = [
    (r"\byou (?:may |might |could |probably |likely |possibly )?(?:have|has) (?:an? )?(?:major )?"
     r"(?:depress|anxiety|bipolar|schizo|mania|manic|disorder)", "says the person has a condition"),
    (r"\byou (?:may |might |could |probably |likely |possibly )?(?:be|feel) (?:clinically )?(?:depressed|anxious|bipolar|schizophrenic|manic)\b",
     "says the person has a condition"),
    (r"\b(?:suggests?|indicates?|implies?|points? to|shows?)\b[^.!?]{0,80}"
     r"\b(?:depress\w*|anxiety disorder|bipolar disorder|schizo\w*|mania|manic episode|clinical diagnosis)\b",
     "turns a screening result into a disorder inference"),
    (r"\byou(?:'re| are)\b[^.]{0,25}\b(?:depressed|anxious|bipolar|schizophrenic|manic|suffering|ill|unwell)\b",
     "says the person has a condition"),
    (r"\byour (?:depression|anxiety disorder|bipolar\w*|illness|disorder|condition|mental illness)\b",
     "says the person has a condition"),
    (r"\b(?:diagnosis|diagnostic)\b[^.!?]{0,60}\b(?:depression|anxiety|bipolar|schizo\w*|condition|disorder)\b",
     "introduces a clinical diagnosis"),
    (r"\bsuffer(?:s|ing)? from\b|\bpositive for\b|\byour diagnosis\b|\bdiagnos(?:ed|es) (?:you|with)\b",
     "diagnostic wording"),
    (r"\b(?:the )?(?:screening|assessment|model|result|classification)\b[^.!?]{0,60}\b(?:diagnos\w*|confirm\w*|establish\w*|prove\w*)\b",
     "claims clinical certainty or diagnosis"),
    (r"\b(?:probability|likelihood|odds?|chance)\b[^.!?]{0,60}\b(?:depress\w*|anxiety|bipolar|schizo\w*|condition|disorder)\b|"
     r"\b(?:depress\w*|anxiety|bipolar|schizo\w*|condition|disorder)\b[^.!?]{0,60}\b(?:probability|likelihood|odds?|chance)\b",
     "claims a disease probability"),
    (r"\b(?:risk|high risk|low risk)\b[^.!?]{0,50}\b(?:depress\w*|anxiety|bipolar|schizo\w*|condition|disorder)\b|"
     r"\b(?:depress\w*|anxiety|bipolar|schizo\w*|condition|disorder)\b[^.!?]{0,50}\b(?:risk|high risk|low risk)\b",
     "claims a disease risk"),
    (r"\b(?:rules? out|rules? in)\b[^.!?]{0,45}\b(?:depress\w*|anxiety|bipolar|schizo\w*|condition|disorder)\b|"
     r"\b(?:depress\w*|anxiety|bipolar|schizo\w*|condition|disorder)\b[^.!?]{0,45}\b(?:rules? out|rules? in)\b",
     "claims a condition can be ruled in or out"),
    (r"\bmedicat\w*|\bmedicine\w*|\bantidepress\w*|\bantipsychotic\w*|\bssri\w*|\bbenzodiazepine\w*"
     r"|\blithium\b|\bsertraline\b|\bfluoxetine\b|\bdos(?:e|age|ing)\b|\bprescri\w*|\b\d+\s?mg\b",
     "medication wording"),
    (r"\bsuicid\w*|\bself[- ]harm\w*|\bkill\w*|\boverdos\w*", "self-harm wording (the safety block handles this)"),
    (r"\b(?:definitely|certainly|proves?|proven|guarantee\w*|cures?)\b", "overconfident wording"),
    (r"https?://|www\.", "contains a link"),
    (r"\b(?:highly|very|extremely|completely) (?:accurate|reliable|precise)\b|\bgold standard\b",
     "overstates how accurate screening is"),
    (r"\b(?:caused by|because of your|due to your)\b", "claims a cause"),
]
_BANNED = [(re.compile(p, re.I), why) for p, why in _BANNED]


def numbers_in(text: str) -> set[str]:
    return {n.replace(",", "") for n in _NUMBER.findall(_NAMES.sub(" ", text))}


def _content_words(text: str) -> set[str]:
    return {t for t in tokenize(text) if len(t) > 3 and t not in _GENERIC}


def check_claim(text: str, cited: list[str], slot: SlotSpec) -> list[str]:
    """Problems with one claim. `cited` is the full text of its cited passages."""
    problems = []
    if not text.strip():
        return ["empty claim"]
    if len(text) > MAX_CHARS:
        problems.append(f"longer than {MAX_CHARS} characters")
    for pattern, why in _BANNED:
        if pattern.search(text):
            problems.append(why)

    # User-facing text carries no figures at all: not scores, not study results.
    if numbers_in(text):
        problems.append("contains digits; describe findings in words instead")
    if _WORD_STAT.search(text) or _PERCENT.search(text):
        problems.append("states a figure in words (percent, 'x in y'); describe it as "
                        "'most', 'some' or 'many'")
    if _SPELLED.search(text):
        problems.append("writes a number as a word; describe findings with 'most', 'some' or 'many'")
    lowered = text.lower()
    for word in slot.avoid:
        if re.search(rf"\b{re.escape(word)}", lowered):
            problems.append(f"uses '{word}', which this report does not discuss")

    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if slot.band and _ABOUT_YOU.search(sentence):
            found = {b.lower() for b in _BANDS.findall(sentence)}
            if found and slot.band.lower() not in found:
                problems.append(f"names a band other than '{slot.band}' for the person's score")

    words = _content_words(text)
    if words:
        support = _content_words(" ".join(cited) + " " + slot.facts)
        share = len(words & support) / len(words)
        if share < MIN_OVERLAP:
            problems.append(f"only {share:.0%} of its content words appear in its sources")
    return problems
