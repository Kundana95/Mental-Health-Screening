"""Safety rules. Fixed text, decided by code. The LLM never touches this.

The rule: any non-zero answer to PHQ-9 item 9 is urgent, whatever the total.
"""
from .schemas import Assessment, Helpline, Safety

HELPLINES = [
    Helpline(name="Tele-MANAS (free, 24/7)", number="14416 or 1800-89-14416"),
    Helpline(name="Emergency services", number="112"),
]

URGENT_MESSAGE = (
    "You answered that you have had thoughts of being better off dead or of "
    "hurting yourself. Please do not wait for a later appointment: "
    "contact Tele-MANAS today, and tell someone you trust how "
    "you are feeling. If you might act on these thoughts or are in immediate "
    "danger, call 112 or go to the nearest hospital now."
)

STANDARD_MESSAGE = (
    "If you ever feel unsafe, or have thoughts of harming yourself, contact "
    "Tele-MANAS or call 112 straight away, whatever your scores say."
)


def assess_safety(assessment: Assessment) -> Safety:
    phq9 = assessment.phq9
    urgent = phq9 is not None and phq9.items[8] > 0
    return Safety(
        urgent=urgent,
        message=URGENT_MESSAGE if urgent else STANDARD_MESSAGE,
        helplines=HELPLINES,
    )
