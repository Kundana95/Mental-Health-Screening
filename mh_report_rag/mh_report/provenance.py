"""Which source supports which fixed sentence.

Sentences the report writes without an LLM carry citations. A citation tells the
reader "this source supports this sentence", so each fixed cited sentence is
listed here with the words that must appear in the cited source's note. The
tests refuse a cited sentence that is not listed, and a listed sentence whose
words are not in the note. This is a guard against drift, not proof that the
sentence is right: a person still has to read the originals.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Support:
    prefix: str                  # how the sentence starts
    sources: tuple[str, ...]     # sources it may cite
    phrases: tuple[str, ...]     # must all appear in those sources' notes


FIXED_SUPPORT = (
    Support("Your responses suggest a", ("kroenke2001", "spitzer2006"),
            ("totals of 5, 10",)),
    Support("Your responses are in the range where a conversation",
            ("kroenke2001", "spitzer2006"), ("sensitivity", "specificity")),
    Support("Your responses are below the range", ("kroenke2001", "spitzer2006"),
            ("sensitivity",)),
    Support("Arrange to talk with a doctor", ("nimh_caring",),
            ("seek professional help",)),
    Support("Staying in touch with people who can support you", ("nimh_caring",),
            ("staying connected", "regular exercise", "consistent schedule")),
    Support("Keep a consistent sleep schedule", ("nimh_caring",),
            ("consistent schedule", "before bed")),
    Support("Add regular physical activity", ("nimh_caring",), ("regular exercise",)),
    Support("Try relaxation activities", ("nimh_caring",),
            ("breathing exercises", "priorities")),
    Support("Stay connected with friends or family", ("nimh_caring",),
            ("staying connected",)),
    Support("Make regular time for an enjoyable activity", ("nimh_caring",),
            ("enjoyable activities",)),
    Support("Eat healthy, regular meals", ("nimh_caring",),
            ("regular meals", "hydrated", "enjoyable activities")),
    Support("Seek professional help for severe or distressing symptoms",
            ("nimh_caring",), ("two weeks or more", "unable to complete usual tasks")),
)


def support_for(text: str) -> Support | None:
    return next((s for s in FIXED_SUPPORT if text.startswith(s.prefix)), None)
