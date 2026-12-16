"""The `index` and `search` commands."""
import argparse
import sys

from .index import load_embedder
from .retrieval import MODES, RetrievalError, Retriever, build_index


def run(command: str, argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog=f"python -m mh_report.knowledge {command}")
    parser.add_argument("--model", help="embedding model name or local folder")
    if command == "search":
        parser.add_argument("query")
        parser.add_argument("--mode", choices=MODES, default="hybrid")
        parser.add_argument("--top-k", type=int, default=5)
        parser.add_argument("--topic", action="append", help="may be repeated")
        parser.add_argument("--type", action="append", dest="evidence_type",
                            help='evidence type, e.g. "meta-analysis"')
        parser.add_argument("--source", action="append", help="source id")
        parser.add_argument("--min-similarity", type=float)
        parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    try:
        if command == "index":
            # The only step allowed to download: it fetches model files once.
            count = build_index(load_embedder(args.model, download=True))
            print(f"Indexed {count} passages in knowledge/build/chroma/")
            return 0
        embedder = None if args.mode == "bm25" else load_embedder(args.model)
        result = Retriever(embedder=embedder).search(
            args.query, top_k=args.top_k, mode=args.mode, topics=args.topic,
            evidence_types=args.evidence_type, source_ids=args.source,
            min_similarity=args.min_similarity)
    except (RetrievalError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1

    if args.json:
        print(result.model_dump_json(indent=2))
        return 0
    if not result.has_evidence:
        print("No evidence found for this query and these filters.")
    for p in result.passages:
        ranks = [f"dense #{p.dense_rank} ({p.dense_similarity:.2f})" if p.dense_rank else "",
                 f"keyword #{p.bm25_rank}" if p.bm25_rank else ""]
        print(f"\n{p.rank}. {p.citation}  [{p.source_id}]\n"
              f"   {p.evidence_type}, {p.published or 'date not found'}; "
              f"{', '.join(r for r in ranks if r)}\n"
              f"   {p.section}: {p.text}\n"
              f"   Limitation: {p.limitations}\n"
              f"   Licence: {p.licence}\n"
              f"   {p.url}  ({p.chunk_id})")
    return 0
