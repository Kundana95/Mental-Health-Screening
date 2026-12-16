"""Concise local All-in-One narrative using reported facts, never model diagnoses."""
def compose_combined_local(report, *, phq, gad, context, themes):
    """Replace repetitive combined layout with cautious, deterministic guidance."""
    from mh_report.public import PublicReport, _public_reference
    if report["status"] != "complete":
        return report
    sections = [[] for _ in range(7)]

    def add(index, text, sources=()):
        sections[index - 1].append({"text": text, "sources": list(sources)})

    add(1, "This overview brings your questionnaire responses and optional context together. "
           "Experimental model labels cannot establish or exclude a condition.")
    if context.get("assessment_reason") and context["assessment_reason"] != "Prefer not to say":
        add(1, "Your reason for taking part was: " + context["assessment_reason"] + ".")
    mood = bool(phq[1] or "low mood" in themes)
    interest = bool(phq[0] or "loss of interest" in themes)
    worry = any(gad[i] for i in (1, 2)) or "persistent worry" in themes
    sleep = bool(phq[2] or "sleep difficulties" in themes or context.get("sleep_quality") in ("Poor", "Very poor"))
    focus = bool(phq[6] or "difficulty concentrating" in themes)
    stress = context.get("stress_level") in ("High", "Very high") or "academic stress" in themes
    experiences = [name for yes, name in (
        (mood, "low mood"), (interest, "reduced interest"), (worry, "worry"),
        (sleep, "sleep difficulties"), (focus, "difficulty concentrating"),
        (stress, "high stress"),
    ) if yes]
    if experiences:
        add(2, "You described " + _join(experiences) + ". It can be difficult to manage "
               "several concerns at once. Your answers do not establish how they are connected.")
    else:
        add(2, "You did not report these particular difficulties in the answers reviewed. "
               "A short screening cannot capture every aspect of well-being.")
    if context.get("emotional_support") in ("Often", "Always"):
        add(2, "You also reported having someone to turn to for emotional support.")
    elif context.get("emotional_support") in ("Rarely", "Never"):
        add(2, "You indicated that emotional support is not often available to you.")

    other = [t for t in themes if t in (
        "feeling suspicious", "hearing voices", "difficulty trusting others",
        "confusing thoughts", "pulling away from others")]
    if other:
        add(3, "In your own description, you mentioned " + _join(other)
               + ". These experiences deserve to be heard without assuming a diagnosis.")
    if experiences:
        add(3, "If these concerns persist or feel distressing, you can bring them up with "
               "a qualified professional. The answers cannot explain their cause.")
    elif not other:
        add(3, "No specific concern can be inferred from the information provided.")

    impact = context.get("perceived_daily_impact")
    if impact in ("Studies or work", "Relationships or social life", "Daily routines", "More than one area"):
        area = {"Studies or work": "studies or work", "Relationships or social life": "relationships or social life",
                "Daily routines": "daily routines", "More than one area": "more than one area of daily life"}[impact]
        add(4, f"You said your experiences affect {area}. Only you can describe what that looks like day to day.")
    elif "effects on studies" in themes:
        add(4, "You described an effect on your studies. The report cannot determine what caused it.")
    else:
        add(4, "The impact on daily life is unclear from the information shared. "
               "Consider whether routines, study, work or relationships have changed.")

    declined = context.get("support_preference") == "I am not looking for a next step right now"
    if report["safety"]["urgent"]:
        add(5, "Please use the support information at the top of this report if you feel unsafe.")
    elif declined:
        add(5, "You indicated that you are not looking for a next step right now. You can return to these options later.")
    else:
        if sleep:
            add(5, "If sleep feels difficult, try a consistent bedtime and reduce screen light before bed. "
                   "Note changes that you may want to discuss with a professional.", ("nimh_caring",))
        if worry or stress:
            add(5, "For worry or stress, try a brief relaxation break and choose one manageable task "
                   "to focus on. Adjust the routine to what feels realistic for you.", ("nimh_caring",))
        if mood or interest:
            add(5, "Consider making room for a small enjoyable activity or contacting someone you trust, "
                   "if that feels comfortable.", ("nimh_caring",))
        if not sections[4]:
            add(5, "If you want a next step, consider talking with someone you trust about what support would feel useful.",
                ("nimh_caring",))
        if context.get("support_preference") == "Someone to talk with":
            sections[4].insert(0, {"text": "You indicated that someone to talk with may be helpful. "
                                         "Consider reaching out to a trusted person.", "sources": []})

    add(6, "A qualified health professional can help you explore concerns that persist, feel distressing, "
           "or interfere with daily life. You can share this report if you wish.", ("nimh_caring",))
    add(7, "This is a screening summary, not a diagnosis. The linked guidance is based on the "
           "available source summaries and has limitations.")
    for section, claims in zip(report["layout"], sections):
        section["claims"] = claims
        section["status"] = "supported"
    # PublicReport also retains non-layout fields for compatibility. Keep only
    # references actually used by those fields or the new layout.
    used = {source for section in report["layout"] for claim in section["claims"] for source in claim["sources"]}
    used.update(source for key in ("overview", "patterns", "next_steps") for claim in report[key]
                for source in claim["sources"])
    used.update(source for result in report["results"] for claim in result["explanation"]
                for source in claim["sources"])
    used.update(source for section in report["narrative"] for claim in section["claims"]
                for source in claim["sources"])
    refs = {ref["id"]: ref for ref in report["references"]}
    for source in used:
        if source not in refs:
            refs[source] = _public_reference(source).model_dump(mode="json")
    report["references"] = [ref for key, ref in refs.items() if key in used]
    return PublicReport.model_validate(report).model_dump(mode="json")


def _join(items):
    if len(items) < 2:
        return items[0]
    return ", ".join(items[:-1]) + " and " + items[-1]
