"""A readable Markdown version of a PublicReport. Safety comes first."""
from ..public import PublicReport


def render_markdown(p: PublicReport) -> str:
    out = ["# Mental health screening report (research prototype)", "",
           "## Support", p.safety.message, ""]
    out += [f"- {h.name}: {h.number}" for h in p.safety.helplines] + [""]
    if p.layout:
        return _seven(p, out)
    out += [c.text for c in p.overview] + [""]
    for res in p.results:
        out += [f"## {res.heading}: {res.band} level"]
        out += [_line(c) for c in res.explanation]
        for sec in p.narrative:
            if sec.slot.startswith(res.instrument.lower().replace("-", "")):
                out += _section(sec)
        out += [""]
    for sec in p.narrative:
        if not sec.slot.endswith("_accuracy"):
            out += _section(sec) + [""]
    if p.experimental:
        out += ["## Experimental models (not a diagnosis)"]
        for n in p.experimental:
            out += [f"**{n.title}.** {n.statement}"] + [f"- {x}" for x in n.limitations]
        out += [""]
    for title, claims in (("Patterns", p.patterns), ("Next steps", p.next_steps)):
        if claims:
            out += [f"## {title}"] + [_line(c) for c in claims] + [""]
    if p.limitations:
        out += ["## Limitations"] + [f"- {x}" for x in p.limitations] + [""]
    if p.references:
        out += ["## References"]
        for x in p.references:
            out += [f"- [{x.id}] {x.authors} ({x.year or 'undated'}). {x.title}. "
                    f"{x.evidence_type}. {x.url}"]
        out += [""]
    out += [f"*{p.disclaimer}*"]
    return "\n".join(out) + "\n"


def _line(claim) -> str:
    cite = f" [{', '.join(claim.sources)}]" if claim.sources else ""
    return f"- {claim.text}{cite}"


def _section(sec) -> list[str]:
    lines = [f"### {sec.heading}"] + [_line(c) for c in sec.claims]
    if sec.evidence_note:
        lines.append(f"*Evidence: {sec.evidence_note}*")
    return lines


def _seven(p: PublicReport, out: list[str]) -> str:
    """Seven numbered sections. Evidence goes last, with the limitations."""
    for sec in p.layout:
        out += [f"## {sec.number}. {sec.title}"]
        out += [_line(c) for c in sec.claims]
        if sec.number == 7:
            for n in p.narrative:
                out += _section(n)
            for n in p.experimental:
                out += [f"**Limits of the {n.title.lower()}**"] + [f"- {x}" for x in n.limitations]
            out += ["", "**Limitations**"] + [f"- {x}" for x in p.limitations]
            out += ["", "**References**"]
            for x in p.references:
                out += [f"- [{x.id}] {x.authors} ({x.year or 'undated'}). {x.title}. "
                        f"{x.evidence_type}. {x.url}"]
        out += [""]
    out += [f"*{p.disclaimer}*"]
    return "\n".join(out) + "\n"
