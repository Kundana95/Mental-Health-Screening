"""Which ML outputs may reach a user. This is an allow-list.

A module that is not listed here is left out of the report completely: no
label, no mention. So the Depression_Type model, the text schizophrenia model
and the not-yet-integrated EEG model are excluded by default, and so is any
new model someone adds without thinking about it.
"""
from .schemas import ExperimentalNote, ExperimentalResult

_BIPOLAR_LIMITS = [
    "It is not a validated screening questionnaire.",
    "It was trained and tested on a very small dataset (120 records), so its "
    "reported accuracy says little about how it behaves for other people.",
    "It cannot diagnose bipolar disorder or any type of it.",
]

# model label -> what we are willing to say. The raw label is never shown.
_BIPOLAR_STATEMENTS = {
    "Bipolar Type 1": "flagged",
    "Bipolar Type 2": "flagged",
    "No Bipolar Indication": "not_flagged",
}

_BIPOLAR_TEXT = {
    "flagged": (
        "An experimental model matched your answers to a pattern it learned "
        "from a small set of records about bipolar disorder. This is not a "
        "finding about you. Only a qualified professional can assess this."
    ),
    "not_flagged": (
        "An experimental model did not flag a bipolar-related pattern in your "
        "answers. This does not rule anything out."
    ),
}


def _bipolar_note(result: ExperimentalResult) -> ExperimentalNote | None:
    outcome = _BIPOLAR_STATEMENTS.get(result.label)
    if outcome is None:          # unexpected label: say nothing, do not guess
        return None
    return ExperimentalNote(
        module=result.module,
        title="Experimental mood model (research prototype)",
        statement=_BIPOLAR_TEXT[outcome],
        limitations=_BIPOLAR_LIMITS,
    )


# Wording for user-facing reports: no figures, only the substance of the limits.
PUBLIC_LIMITATIONS = {
    "bipolar_rf": [
        "It is not a validated screening questionnaire.",
        "It was trained and tested on a very small dataset, so its reported "
        "accuracy says little about how it behaves for other people.",
        "It cannot diagnose bipolar disorder or any type of it.",
    ],
}

ALLOWED = {"bipolar_rf": _bipolar_note}


def experimental_notes(results: list[ExperimentalResult]) -> list[ExperimentalNote]:
    notes = [ALLOWED[r.module](r) for r in results if r.module in ALLOWED]
    return [n for n in notes if n is not None]


def is_flagged(results: list[ExperimentalResult], module: str) -> bool:
    return any(r.module == module and _BIPOLAR_STATEMENTS.get(r.label) == "flagged"
               for r in results)
