"""Windows defaults to cp1252. Output must be UTF-8 on every system."""
import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from mh_report.knowledge import __main__ as knowledge_cli
from mh_report.knowledge.chunking import chunk_lines
from mh_report.knowledge.loaders import Line
from mh_report.knowledge.register import load_register

ROOT = Path(__file__).parent.parent


@pytest.mark.parametrize("name", ["low_scores", "moderate_mixed",
                                  "urgent_low_total"])
def test_report_cli_prints_utf8_on_a_cp1252_system(name):
    run = subprocess.run(
        [sys.executable, "-m", "mh_report", f"samples/inputs/{name}.json"],
        cwd=ROOT, capture_output=True, check=True,
        env={**os.environ, "PYTHONIOENCODING": "cp1252"})
    saved = (ROOT / "samples" / "outputs" / f"{name}.json").read_bytes()
    assert json.loads(run.stdout.decode("utf-8")) == json.loads(saved.decode("utf-8"))


def test_show_can_print_characters_cp1252_lacks(monkeypatch):
    source = load_register()["spitzer2006"]
    text = "A score \u2265 10 was reported by \u0141o\u015b and others in the study."
    chunks = chunk_lines([Line(text, None)], source, "document")
    monkeypatch.setattr(knowledge_cli, "build", lambda write: (chunks, {}))
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding="cp1252"))
    assert knowledge_cli.main(["show", source.id]) == 0
    sys.stdout.flush()
    assert text in raw.getvalue().decode("utf-8")
