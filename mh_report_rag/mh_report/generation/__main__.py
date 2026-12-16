"""python -m mh_report.generation INPUT.json [--llm gemini] [--retrieval hybrid]

INPUT.json is either the main application's unified format (has "phq9_responses")
or the older Stage 1 assessment format (has "phq9"). Output is always the
score-free public report.
"""
import argparse
import json
import sys

from pydantic import ValidationError

from ..adapter import CanonicalMismatch, UnifiedInput
from ..knowledge.index import load_embedder
from ..knowledge.retrieval import RetrievalError, Retriever
from ..service import generate_public_report, public_or_template
from .llm import GeminiClient, GroqClient
from .pipeline import generate_enhanced_report
from .render import render_markdown


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description="Generate an evidence-grounded report.")
    p.add_argument("assessment", help="assessment JSON file (synthetic data only)")
    p.add_argument("--llm", choices=["none", "gemini", "groq"], default="none")
    p.add_argument("--model", help="Gemini model name (default: GEMINI_MODEL or built-in)")
    p.add_argument("--retrieval", choices=["hybrid", "dense", "bm25"], default="hybrid")
    p.add_argument("--mode", choices=["all_in_one", "individual_depression"],
                   default="all_in_one", help="only for the older Stage 1 format")
    p.add_argument("--format", choices=["markdown", "json"], default="markdown")
    args = p.parse_args(argv)
    with open(args.assessment, encoding="utf-8") as f:
        data = json.load(f)
    try:
        embedder = None if args.retrieval == "bm25" else load_embedder()
        retriever = Retriever(embedder=embedder)
        llm = (GeminiClient(args.model) if args.llm == "gemini" else
               GroqClient(args.model) if args.llm == "groq" else None)
        if "phq9_responses" in data:
            public = generate_public_report(data, retriever, llm,
                                            retrieval_mode=args.retrieval)
        else:
            public = public_or_template(generate_enhanced_report(
                data, retriever, llm, mode=args.retrieval, report_mode=args.mode))
    except (RetrievalError, ValidationError, ValueError, CanonicalMismatch) as error:
        print(error, file=sys.stderr)
        return 1
    print(render_markdown(public) if args.format == "markdown"
          else public.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
