"""generate_public_report(): what the main application should call."""
from pydantic import ValidationError

from .adapter import UnifiedInput
from .generation.llm import LLMClient
from .generation.pipeline import generate_enhanced_report
from .public import PublicReport


def generate_public_report(payload: UnifiedInput | dict, retriever,
                           llm: LLMClient | None = None, *,
                           retrieval_mode: str = "hybrid") -> PublicReport:
    """Validate, check against the main app's results, generate, return the
    score-free report. Raises ValidationError for bad input and CanonicalMismatch
    if the main app's totals or bands disagree with this engine's: in that case
    nothing is generated.
    """
    data = payload if isinstance(payload, UnifiedInput) else UnifiedInput.model_validate(payload)
    data.check_canonical()
    enhanced = generate_enhanced_report(data.to_assessment(), retriever, llm,
                                        mode=retrieval_mode, report_mode=data.report_mode)
    return public_or_template(enhanced, data.context_answers.for_report(), data.age_group)


def public_or_template(enhanced, context=None, age_group=None):
    """The public report; if the narrative would break the score-free rule
    (for example a source limitation with a figure in it), drop the narrative and
    return the deterministic report instead of failing."""
    try:
        return enhanced.public(context, age_group)
    except ValidationError:
        return enhanced.model_copy(update={"narrative": [], "references": []}).public(context, age_group)
