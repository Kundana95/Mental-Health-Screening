"""Stage 4: evidence-grounded explanations written by a replaceable LLM."""
from .llm import GeminiClient, GroqClient, LLMClient, LLMError, make_client
from .models import EnhancedReport
from .pipeline import generate_enhanced_report
from .render import render_markdown

__all__ = ["generate_enhanced_report", "EnhancedReport", "render_markdown",
           "LLMClient", "LLMError", "GeminiClient", "GroqClient", "make_client"]
