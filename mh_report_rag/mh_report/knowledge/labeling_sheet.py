"""Build a blind human-labelling workbook from a file of unlabelled queries.

    python -m mh_report.knowledge.labeling_sheet QUERIES.toml OUT.xlsx [--top-k 3]
                                                 [--mode bm25|union] [--seed 1]

Only the query text is read from the input file. Any relevance labels or AI
judgments in it are never opened, so they cannot leak into the sheet. Passages are
shuffled within each query and their rank and score are left out, so the order
does not hint at what the engine thought. The answer key (rank, score, which
mode found it) goes to a separate OUT.key.csv for the analyst, not the labeller.

The query and passage text are copied exactly. Nothing in the engine or data is
changed. "union" adds passages found by dense search (needs the index and model;
not tested in the package's own tests).
"""
import argparse
import csv
import random
import sys
import tomllib
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from .retrieval import Retriever

PASSAGE_CHOICES = ["Answers the query", "Partially answers", "Does not answer"]
OVERALL_CHOICES = ["Answers the query", "Partially answers", "No relevant passage"]
HEAD = ["Query ID", "Query", "Row type", "Source ID", "Source title", "Section",
        "Passage (copied exactly)", "Your judgment", "Short explanation (plain English)"]

INSTRUCTIONS = [
    ("What this is", None),
    ("", "A computer program looks up short passages from health sources in answer to a "
         "question. We want YOU to decide, as an ordinary reader, whether each passage "
         "really answers the question. Your answers tell us how well the lookup works. "
         "There are no right or wrong answers to impress anyone: honest and independent "
         "is what helps."),
    ("How to fill the sheet", None),
    ("1", "Go to the sheet 'Labelling'. Each question (Query) has a few passages under it."),
    ("2", "Read the Query. Then read ONE passage at a time."),
    ("3", "In 'Your judgment', pick from the drop-down list:"),
    ("", "Answers the query: the passage clearly gives what the question asks for."),
    ("", "Partially answers: it is on the right topic and gives part of the answer, or "
         "the answer is there but vague or incomplete."),
    ("", "Does not answer: it may share words with the question but does not help answer it."),
    ("4", "In 'Short explanation', write one plain sentence saying why. A few words is fine."),
    ("5", "After the passages of a query there is an 'Overall' row. Pick: 'Answers the "
          "query' (at least one passage fully answers it), 'Partially answers' (the best "
          "passage only partly answers), or 'No relevant passage' (none of them helps)."),
    ("Examples (not from the real sheet)", None),
    ("", "Query: 'How long should I sleep each night?'  Passage: 'Adults usually need seven "
         "to nine hours of sleep.'  -> Answers the query."),
    ("", "Query: 'How long should I sleep each night?'  Passage: 'A regular bedtime can "
         "help you fall asleep.'  -> Partially answers (relevant, but no length given)."),
    ("", "Query: 'How long should I sleep each night?'  Passage: 'Sleep problems are one "
         "sign of low mood.'  -> Does not answer (mentions sleep, but not how long)."),
    ("Rules", None),
    ("", "Do NOT guess. If you cannot tell, write 'unsure' in the explanation and pick the "
         "closest option. It is better to say unsure than to guess."),
    ("", "Judge only the words on the sheet. Do not search the internet and do not "
         "use outside knowledge about whether the passage is medically correct."),
    ("", "Work alone and do not ask the project author what the 'right' answer is."),
    ("", "Do not edit the Query, Source or Passage columns. Fill only the last two columns."),
    ("", "These passages are short summaries used by a student project. Nothing here is "
         "medical advice, and nothing here is about you."),
    ("When you finish", None),
    ("", "Save the file and send it back. Please fill your name and date below."),
    ("Labeller name", ""),
    ("Date", ""),
]


def read_queries(path: Path) -> list[tuple[str, str]]:
    """(id, text) only. Nothing else in the file is read."""
    with open(path, "rb") as f:
        entries = tomllib.load(f)["query"]
    out = []
    for n, entry in enumerate(entries, 1):
        text = entry["text"]
        out.append((str(entry.get("id") or f"Q{n:02d}"), text))
    ids = [i for i, _ in out]
    if len(set(ids)) != len(ids):
        raise ValueError("query ids are not unique")
    return out


def retrieve(retriever: Retriever, text: str, top_k: int, mode: str):
    """[(passage, found_by)] without a gate, deduplicated by passage id."""
    found: dict[str, tuple] = {}
    for m in (["bm25"] if mode == "bm25" else ["bm25", "dense"]):
        for p in retriever.search(text, top_k=top_k, mode=m).passages:
            old = found.get(p.chunk_id)
            found[p.chunk_id] = (p, f"{old[1]}+{m}" if old else m)
    return list(found.values())


def build_sheet(queries, retriever, out: Path, *, top_k=3, mode="bm25", seed=1) -> Path:
    rng = random.Random(seed)
    wb = Workbook()
    guide = wb.active
    guide.title = "Instructions"
    guide.column_dimensions["A"].width = 30
    guide.column_dimensions["B"].width = 110
    for row, (a, b) in enumerate(INSTRUCTIONS, 1):
        guide.cell(row, 1, a)
        if b is None:
            guide.cell(row, 1).font = Font(bold=True, size=13)
        else:
            guide.cell(row, 2, b).alignment = Alignment(wrap_text=True, vertical="top")

    sheet = wb.create_sheet("Labelling")
    sheet.append(HEAD)
    for c in sheet[1]:
        c.font, c.fill = Font(bold=True), PatternFill("solid", fgColor="DDDDDD")
    for letter, width in zip("ABCDEFGHI", (9, 38, 11, 16, 34, 28, 80, 22, 45)):
        sheet.column_dimensions[letter].width = width
    sheet.freeze_panes = "C2"
    passage_dv = DataValidation(type="list", formula1='"' + ",".join(PASSAGE_CHOICES) + '"',
                                allow_blank=True, showErrorMessage=True)
    overall_dv = DataValidation(type="list", formula1='"' + ",".join(OVERALL_CHOICES) + '"',
                                allow_blank=True, showErrorMessage=True)
    sheet.add_data_validation(passage_dv)
    sheet.add_data_validation(overall_dv)

    key = []
    for qid, text in queries:
        hits = retrieve(retriever, text, top_k, mode)
        rng.shuffle(hits)                       # order carries no information
        for n, (p, found_by) in enumerate(hits, 1):
            sheet.append([qid, text, f"Passage {n}", p.source_id, p.title, p.section,
                          p.text, None, None])
            passage_dv.add(f"H{sheet.max_row}")
            key.append([qid, f"Passage {n}", p.chunk_id, p.rank, p.bm25_score,
                        p.dense_similarity, found_by])
        sheet.append([qid, text, "Overall", None, None, None,
                      "Overall for this query: does any passage above answer it?",
                      None, None])
        overall_dv.add(f"H{sheet.max_row}")
        for cell in sheet[sheet.max_row]:
            cell.fill = PatternFill("solid", fgColor="F2F2F2")
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for row in sheet.iter_rows(min_row=2, min_col=8, max_col=9):
        for cell in row:
            cell.fill = PatternFill("solid", fgColor="FFF9D6")
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    with open(out.with_suffix(".key.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["query_id", "row", "chunk_id", "engine_rank", "bm25_score",
                    "dense_similarity", "found_by"])
        w.writerows(key)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("queries", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--top-k", type=int, default=3)
    ap.add_argument("--mode", choices=["bm25", "union"], default="bm25")
    ap.add_argument("--seed", type=int, default=1)
    args = ap.parse_args(argv)
    queries = read_queries(args.queries)
    embedder = None
    if args.mode == "union":
        from .index import load_embedder
        embedder = load_embedder()
    path = build_sheet(queries, Retriever(embedder=embedder), args.out,
                       top_k=args.top_k, mode=args.mode, seed=args.seed)
    print(f"{len(queries)} queries -> {path} (answer key: {path.with_suffix('.key.csv')})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
