"""Command line: python -m mh_report samples/inputs/moderate_mixed.json"""
import json
import sys

from pydantic import ValidationError

from .report import generate_report


def main() -> int:
    # Windows would otherwise use cp1252 when output is redirected or piped.
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 2:
        print("usage: python -m mh_report ASSESSMENT.json", file=sys.stderr)
        return 2
    with open(sys.argv[1], encoding="utf-8") as f:
        data = json.load(f)
    try:
        report = generate_report(data)
    except ValidationError as error:
        print(f"Invalid assessment:\n{error}", file=sys.stderr)
        return 1
    print(report.model_dump_json(indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
