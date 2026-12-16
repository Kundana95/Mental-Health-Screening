"""PHQ-9 and GAD-7 definitions and scoring. Plain arithmetic, no ML, no LLM.

The website should show QUESTION wording exactly as written here. A reworded
questionnaire (for example "due to academic pressure") is no longer the
validated instrument, and these cut-offs would not apply to it.
"""
from dataclasses import dataclass

STEM = ("Over the last 2 weeks, how often have you been bothered by "
        "any of the following problems?")
RESPONSES = ("Not at all", "Several days", "More than half the days",
             "Nearly every day")
DIFFICULTY = ("not difficult at all", "somewhat difficult", "very difficult",
              "extremely difficult")


@dataclass(frozen=True)
class Instrument:
    name: str
    measures: str
    questions: tuple[str, ...]     # official wording, for the website form
    symptoms: tuple[str, ...]      # short labels, for the report
    bands: tuple[tuple[int, str], ...]   # (lowest score in band, band name)
    follow_up_cutoff: int
    source_id: str

    @property
    def max_score(self) -> int:
        return 3 * len(self.questions)

    def band(self, score: int) -> str:
        if not 0 <= score <= self.max_score:
            raise ValueError(f"{self.name} score out of range: {score}")
        return [name for low, name in self.bands if score >= low][-1]


PHQ9 = Instrument(
    name="PHQ-9",
    measures="depressive symptoms",
    questions=(
        "Little interest or pleasure in doing things",
        "Feeling down, depressed, or hopeless",
        "Trouble falling or staying asleep, or sleeping too much",
        "Feeling tired or having little energy",
        "Poor appetite or overeating",
        "Feeling bad about yourself, or that you are a failure or have let "
        "yourself or your family down",
        "Trouble concentrating on things, such as reading the newspaper or "
        "watching television",
        "Moving or speaking so slowly that other people could have noticed? "
        "Or the opposite, being so fidgety or restless that you have been "
        "moving around a lot more than usual",
        "Thoughts that you would be better off dead or of hurting yourself "
        "in some way",
    ),
    symptoms=(
        "little interest or pleasure", "feeling down or hopeless",
        "sleep problems", "tiredness or low energy",
        "appetite changes", "feeling bad about yourself",
        "trouble concentrating", "moving slowly or feeling restless",
        "thoughts of being better off dead or of self-harm",
    ),
    bands=((0, "minimal"), (5, "mild"), (10, "moderate"),
           (15, "moderately severe"), (20, "severe")),
    follow_up_cutoff=10,
    source_id="kroenke2001",
)

GAD7 = Instrument(
    name="GAD-7",
    measures="anxiety symptoms",
    questions=(
        "Feeling nervous, anxious, or on edge",
        "Not being able to stop or control worrying",
        "Worrying too much about different things",
        "Trouble relaxing",
        "Being so restless that it is hard to sit still",
        "Becoming easily annoyed or irritable",
        "Feeling afraid, as if something awful might happen",
    ),
    symptoms=(
        "feeling nervous or on edge", "uncontrollable worry",
        "worrying about many things", "trouble relaxing",
        "restlessness", "irritability",
        "fear that something awful might happen",
    ),
    bands=((0, "minimal"), (5, "mild"), (10, "moderate"), (15, "severe")),
    follow_up_cutoff=10,
    source_id="spitzer2006",
)
