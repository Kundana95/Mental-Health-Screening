"""Retrieval evaluation against hand-labelled queries.

    python -m mh_report.knowledge.evaluate                 # all three modes
    python -m mh_report.knowledge.evaluate --modes bm25    # no model needed
"""
import argparse
import json
import sys
import tomllib
from pathlib import Path

from .register import KNOWLEDGE_DIR
from .retrieval import MODES, RetrievalError, Retriever

QUERIES = KNOWLEDGE_DIR / "eval" / "queries.toml"


def load_queries(path: Path = QUERIES) -> list[dict]:
    with open(path, "rb") as f:
        return tomllib.load(f)["query"]


def matches(passage, label: str) -> bool:
    """A label is "source_id::section"."""
    source_id, section = label.split("::", 1)
    return passage.source_id == source_id and passage.section == section


def score_query(passages: list, labels: list[str]) -> dict:
    wanted = {label.split("::")[0] for label in labels}
    found = {p.source_id for p in passages}
    ranks = [p.rank for p in passages if any(matches(p, label) for label in labels)]
    return {
        # share of the relevant sources that appear in the results
        "source_recall": len(wanted & found) / len(wanted),
        # share of the labelled passages that appear in the results
        "passage_recall": sum(any(matches(p, label) for p in passages)
                              for label in labels) / len(labels),
        "hit": float(bool(ranks)),                    # any labelled passage found
        "mrr": 1 / min(ranks) if ranks else 0.0,      # how high the first one is
    }


def evaluate(retriever: Retriever, queries: list[dict], mode: str, k: int = 5,
             notes_only: bool = False) -> dict:
    content = ["project_summary"] if notes_only else None
    rows, unanswerable = [], []
    for q in queries:
        result = retriever.search(q["text"], top_k=k, mode=mode, content_types=content)
        similarity = max((p.dense_similarity for p in result.passages
                          if p.dense_similarity is not None), default=None)
        if q["relevant"]:
            rows.append({"query": q["text"], "style": q["style"],
                         "best_similarity": similarity,
                         **score_query(result.passages, q["relevant"])})
        else:
            unanswerable.append({"query": q["text"], "returned": len(result.passages),
                                 "best_similarity": similarity})

    def mean(name, style=None):
        values = [r[name] for r in rows if style in (None, r["style"])]
        return sum(values) / len(values) if values else 0.0

    return {
        "mode": mode, "k": k, "answerable_queries": len(rows),
        "source_recall": mean("source_recall"),
        "passage_recall": mean("passage_recall"),
        "hit_rate": mean("hit"), "mrr": mean("mrr"),
        "recall_by_style": {s: mean("source_recall", s)
                            for s in sorted({r["style"] for r in rows})},
        "misses": [r["query"] for r in rows if not r["hit"]],
        "answerable": rows, "unanswerable": unanswerable,
    }


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Evaluate retrieval.")
    parser.add_argument("--modes", nargs="+", choices=MODES, default=list(MODES))
    parser.add_argument("-k", type=int, default=5)
    parser.add_argument("--notes-only", action="store_true",
                        help="search only the project summaries")
    parser.add_argument("--model", help="embedding model name or local folder")
    parser.add_argument("--json", type=Path, help="also save full results here")
    parser.add_argument("--min-recall", type=float,
                        help="exit with an error if source recall is lower")
    args = parser.parse_args(argv)

    try:
        embedder = None
        if set(args.modes) != {"bm25"}:
            from .index import load_embedder
            embedder = load_embedder(args.model)
        retriever = Retriever(embedder=embedder)
        reports = [evaluate(retriever, load_queries(), m, args.k, args.notes_only)
                   for m in args.modes]
    except (RetrievalError, ValueError) as error:
        print(error, file=sys.stderr)
        return 1

    print(f"{len(retriever.chunks)} passages, "
          f"{reports[0]['answerable_queries']} answerable queries, k={args.k}\n")
    print(f"{'mode':8}{'source recall':>15}{'passage recall':>16}{'hit rate':>10}{'MRR':>7}")
    for r in reports:
        print(f"{r['mode']:8}{r['source_recall']:>15.3f}{r['passage_recall']:>16.3f}"
              f"{r['hit_rate']:>10.3f}{r['mrr']:>7.3f}")
    for r in reports:
        print(f"\n{r['mode']}: source recall by query style: " + ", ".join(
            f"{s} {v:.3f}" for s, v in r["recall_by_style"].items()))
        for query in r["misses"]:
            print(f"  missed: {query}")
        values = [x["best_similarity"] for x in r["answerable"]
                  if x["best_similarity"] is not None]
        other = [x["best_similarity"] for x in r["unanswerable"]
                 if x["best_similarity"] is not None]
        if values and other:
            print(f"  best similarity: answerable {min(values):.3f} to {max(values):.3f}; "
                  f"unanswerable {min(other):.3f} to {max(other):.3f}")
        returned = sum(x["returned"] > 0 for x in r["unanswerable"])
        print(f"  unanswerable queries that still returned passages: "
              f"{returned} of {len(r['unanswerable'])}")

    if args.json:
        args.json.write_text(json.dumps(reports, indent=2), encoding="utf-8")
    if args.min_recall is not None:
        if any(r["source_recall"] < args.min_recall for r in reports):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
