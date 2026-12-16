"""The seven-section layout, built deterministically.

Every sentence is one of three kinds:
  1. a restatement of the person's own answers (no source needed),
  2. fixed wording written for this prototype (no research claim),
  3. a general self-care habit taken from the NIMH note `nimh_caring` (cited).

Nothing here names a cause, a diagnosis or a daily-life difficulty the person did
not report. Questionnaire totals are never read: only bands, follow-up flags and
the answers themselves. The context answers never change a band or a flag.
"""
from typing import Literal

from .schemas import Claim, Strict

CARE = "nimh_caring"
TITLES = {
    1: "Mental Health Assessment Overview",
    2: "Emotional and Psychological Well-being",
    3: "Areas of Concern",
    4: "How These Experiences May Affect Daily Life",
    5: "Personalized Recommendations",
    6: "When to Seek Professional Support",
    7: "Evidence and References",
}

# The app's choices said in words, so no digit appears in user-facing text.
SLEEP_WORDS = {"Less than 5 hours": "less than five hours", "5–6 hours": "five to six hours",
               "7–8 hours": "seven to eight hours", "More than 8 hours": "more than eight hours",
               "My sleep schedule varies considerably": "a schedule that varies considerably"}
ACTIVITY_WORDS = {"Never": "never", "1–2 days per week": "one or two days a week",
                  "3–4 days per week": "three or four days a week",
                  "5 or more days per week": "five or more days a week"}


class LayoutSection(Strict):
    number: int
    title: str
    status: Literal["supported", "not_enough_information"] = "supported"
    claims: list[Claim]


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _symptoms(report, instrument: str) -> list[str]:
    """Items the person endorsed. PHQ-9 item 9 is left to the safety panel."""
    out = []
    for r in report.results:
        if r.instrument != instrument:
            continue
        out += [i.symptom.lower() for i in r.endorsed_items
                if not (instrument == "PHQ-9" and i.number == 9)]
    return out


def _reported_themes(report, instrument: str) -> list[str]:
    """Summarize endorsed items without replaying the questionnaire wording."""
    numbers = {
        item.number for result in report.results if result.instrument == instrument
        for item in result.endorsed_items
    }
    if instrument == "PHQ-9":
        themes = (
            ((1, 2), "mood or interest"),
            ((3,), "sleep"),
            ((4, 5), "energy or appetite"),
            ((6,), "self-view"),
            ((7,), "concentration"),
            ((8,), "activity or restlessness"),
        )
    else:
        themes = (
            ((1, 2, 3, 7), "worry or feeling on edge"),
            ((4, 5), "relaxation or restlessness"),
            ((6,), "irritability"),
        )
    return [label for items, label in themes if numbers.intersection(items)]


def _context_flags(ctx: dict[str, str]) -> dict[str, bool]:
    return {
        "poor_sleep": ctx.get("sleep_quality") in ("Poor", "Very poor")
                      or ctx.get("sleep_duration") in ("Less than 5 hours", "5–6 hours",
                                                       "My sleep schedule varies considerably"),
        "high_stress": ctx.get("stress_level") in ("High", "Very high"),
        "low_activity": ctx.get("physical_activity") in ("Never", "1–2 days per week"),
        "low_support": ctx.get("emotional_support") in ("Rarely", "Never"),
        "good_support": ctx.get("emotional_support") in ("Always", "Often"),
        "active": ctx.get("physical_activity") in ("3–4 days per week",
                                                   "5 or more days per week"),
        "good_sleep": ctx.get("sleep_quality") in ("Good", "Very good")
                      and ctx.get("sleep_duration") in ("7–8 hours", "More than 8 hours"),
        "low_stress": ctx.get("stress_level") in ("Very low", "Low"),
    }


def compose(e, public_results, ctx: dict[str, str], age_group: str | None):
    """Return the sections that apply to this report. `e` is the internal
    EnhancedReport (read only for bands, flags and answers, never totals)."""
    r = e.report
    depression_only = e.report_mode == "individual_depression"
    urgent = r.safety.urgent
    f = _context_flags(ctx)
    sections: dict[int, list[Claim]] = {n: [] for n in TITLES}

    # 1. Overview
    if depression_only:
        sections[1].append(Claim(text="This report looks at your responses to the "
                                      "depression screening questions."))
    else:
        sections[1] += list(r.overview)
    for res in public_results:
        sections[1].append(Claim(
            text=f"{res.heading}: your responses suggest a {res.band} level over the past "
                 f"two weeks. This is a screening result, not a diagnosis."
                 if not depression_only else
                 f"Your responses suggest a {res.band} level of low mood and related "
                 f"experiences over the past two weeks. This is a screening result, not a "
                 f"diagnosis.", sources=[]))
    if ctx.get("assessment_reason"):
        sections[1].append(Claim(
            text=f"You said you came to this assessment because: {ctx['assessment_reason']}. "
                 "This is your reason for taking part, not a model finding."))
    if age_group == "Prefer not to say":
        sections[1].append(Claim(
            text="You chose not to share your age group. This prototype is designed for "
                 "adults. If you are under eighteen, please talk to a trusted adult or "
                 "contact Tele-MANAS."))

    # 2. Well-being (strengths and how the person described themselves)
    strengths = []
    if f["good_support"]:
        strengths.append("you often or always have emotional support available")
    if f["active"]:
        strengths.append("you reported being physically active on several days each week")
    if f["good_sleep"]:
        strengths.append("you described your sleep as good and long enough")
    if f["low_stress"]:
        strengths.append("you described your current stress as low")
    if strengths:
        sections[2].append(Claim(text="Things you reported that may help: "
                                      + _join(strengths) + "."))
        sections[2].append(Claim(
            text="Staying in touch with people who can support you, regular exercise and "
                 "a consistent sleep schedule are all habits the National Institute of "
                 "Mental Health lists for looking after mental health.",
            sources=[CARE]))
    any_endorsed = any(x.endorsed_items for x in r.results
                       if not (depression_only and x.instrument != "PHQ-9"))
    if not any_endorsed:
        sections[2].append(Claim(
            text="You did not report ongoing difficulties on the questions asked. "
                 "Screening questions are short, so they cannot show everything you may "
                 "be feeling."))
    elif not strengths:
        sections[2].append(Claim(
            text="You reported some difficult experiences, which are listed in the next "
                 "section. Many people have times like this, and support is available."))

    # 3. Areas of concern (only what was reported)
    phq_themes = _reported_themes(r, "PHQ-9")
    gad_themes = [] if depression_only else _reported_themes(r, "GAD-7")
    if phq_themes:
        sections[3].append(Claim(
            text="Your depression-question responses touched on " + _join(phq_themes)
                 + ". These are areas the questionnaire asks about, not a diagnosis."))
    if gad_themes:
        sections[3].append(Claim(
            text="Your anxiety-question responses touched on " + _join(gad_themes)
                 + ". These are areas the questionnaire asks about, not a diagnosis."))
    for res in public_results:
        if res.follow_up_suggested:
            sections[3].append(Claim(
                text=("Your depression responses" if depression_only else
                      f"Your {res.instrument} responses")
                     + " are in the range where talking with a professional is usually "
                       "suggested.", sources=[]))
    if not depression_only:
        sections[3] += list(r.patterns)
        for n in r.experimental:
            sections[3].append(Claim(text=n.statement))
    reported = []
    if f["poor_sleep"]:
        reported.append("sleep that was short, irregular or poor")
    if f["high_stress"]:
        reported.append("high stress")
    if f["low_support"]:
        reported.append("little emotional support")
    if f["low_activity"]:
        reported.append("little physical activity")
    if reported:
        sections[3].append(Claim(text="You also described " + _join(reported) + "."))
    if not sections[3]:
        sections[3].append(Claim(text="No areas of concern were reported on the "
                                      "questions asked."))

    # 4. Daily life: only what the person said. No difficulty is inferred.
    dl = []
    for res in public_results:
        for c in res.explanation:
            if c.text.startswith("You said these problems have made daily life"):
                dl.append(c)
    if dl:
        sections[4] += dl
    if ctx.get("perceived_daily_impact"):
        sections[4].append(Claim(
            text=f"You selected “{ctx['perceived_daily_impact']}” when asked which parts of daily life, if any, feel affected. "
                 "This is your report; the screening did not assess or verify daily-life impact."))
    if ctx.get("current_status") and (f["high_stress"] or f["poor_sleep"]):
        status = ctx["current_status"].lower()
        sections[4].append(Claim(
            text=f"You said you are currently {_a(status)}"
                 + (" and described high stress" if f["high_stress"] else "")
                 + (" and sleep that was short, irregular or poor" if f["poor_sleep"] else "")
                 + ". This report cannot say how these are connected."))
    if ctx.get("sleep_duration") in SLEEP_WORDS and f["poor_sleep"]:
        sections[4].append(Claim(
            text="You said you usually sleep " + SLEEP_WORDS[ctx["sleep_duration"]] + "."))
    if not sections[4]:
        sections[4].append(Claim(
            text="Only you can say how these experiences affect your daily life. If "
                 "they get in the way of studies, work or relationships, that is a good "
                 "reason to talk with someone."))

    # 5. Recommendations (self-care only when the safety message is not urgent)
    if not urgent:
        habits = []
        phq_items = {item.number for result in r.results if result.instrument == "PHQ-9"
                     for item in result.endorsed_items}
        gad_items = {item.number for result in r.results if result.instrument == "GAD-7"
                     for item in result.endorsed_items}
        if f["poor_sleep"] or (3 in phq_items and not f["good_sleep"]):
            habits.append("Keep a consistent sleep schedule and reduce screen light "
                          "before bed.")
        if f["low_activity"]:
            habits.append("Add regular physical activity, such as walking.")
        if f["high_stress"] or gad_items.intersection({1, 2, 3, 4, 5, 7}):
            habits.append("Try relaxation activities such as breathing exercises, and "
                          "set goals and priorities.")
        if phq_items.intersection({1, 2}):
            habits.append("Make regular time for an enjoyable activity, even if you "
                          "start with something small.")
        if f["low_support"] or ctx.get("emotional_support") == "Sometimes":
            habits.append("Stay connected with friends or family who can offer support.")
        if not habits and (phq_items or gad_items):
            habits.append("Choose one manageable routine or relaxing activity that "
                          "feels useful to you; these are general wellbeing ideas, not treatment.")
        for h in habits:
            sections[5].append(Claim(text=h, sources=[CARE]))
        if ctx.get("support_preference"):
            sections[5].append(Claim(
                text=f"You said this kind of information or support may feel useful to you: {ctx['support_preference']}. "
                     "This reflects your preference, not a recommendation based on the screening category."))
    sections[5] += [c for c in e_next_steps(e)]

    # 6. When to seek support
    sections[6].append(Claim(
        text="Seek professional help for severe or distressing symptoms that have lasted "
             "two weeks or more, or that make usual tasks hard to do.", sources=[CARE]))
    sections[6].append(Claim(
        text="If you ever feel you might hurt yourself, or you are in danger, contact "
             "emergency services or one of the helplines at the top of this report "
             "straight away."))
    if any(x.follow_up_suggested for x in public_results):
        sections[6].append(Claim(
            text="Your responses are in the range where a conversation with a doctor or "
                 "mental health professional is usually suggested. You can share this "
                 "report with them."))

    out = []
    for n in range(1, 7):
        if not depression_only or n != 4 or sections[4]:
            out.append(LayoutSection(number=n, title=TITLES[n], claims=sections[n]))
    out.append(LayoutSection(
        number=7, title=TITLES[7], claims=[Claim(
            text="The research and guidance behind this report is listed below with each "
                 "source's limitations. Statements are based on short summaries of those "
                 "sources written for this prototype; where a summary has not been fully "
                 "checked against the original, the reference says so. A questionnaire "
                 "result is a screening, not a diagnosis.")]))
    return out


def e_next_steps(e):
    from .public import _next_steps
    return _next_steps(e)


def _a(status: str) -> str:
    return ("an " if status[:1] in "aeiou" else "a ") + status if status != "other" \
        else "in a situation other than study or work"
