"""References used by the report, taken from the source register."""
from .knowledge.register import load_register

SOURCES = {r.id: r.to_reference() for r in load_register().values()
           if r.use != "internal"}

# Accuracy of the follow-up cut-off, as reported by the cited validation study.
ACCURACY = {
    "PHQ-9": ("major depression", 88, 88),
    "GAD-7": ("generalised anxiety disorder", 89, 82),
}
