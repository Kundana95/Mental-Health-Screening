"""Load supported project settings from a local .env file without a dependency.

Existing process environment variables take precedence. Values are never logged.
Only the provider settings used by this application are accepted.
"""

from __future__ import annotations

import os
from pathlib import Path
import re


_ALLOWED_KEYS = {
    "LLM_PROVIDER",
    "GEMINI_API_KEY",
    "GEMINI_MODEL",
    "OPENAI_API_KEY",
    "OPENAI_MODEL",
    "GROQ_API_KEY",
    "GROQ_MODEL",
    "MINDFUL_RETRIEVAL_MODE",
}
_KEY_PATTERN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def load_project_env(path: str | Path | None = None) -> None:
    """Read simple KEY=VALUE settings from the project .env, if present.

    This intentionally does not support shell expansion or execute file content.
    Blank lines and comments are ignored; matching single or double quotes around
    a value are removed. The caller's environment always wins.
    """
    env_path = Path(path) if path is not None else Path(__file__).resolve().parents[1] / ".env"
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return

    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, separator, value = line.partition("=")
        key = key.strip()
        if not separator or not _KEY_PATTERN.fullmatch(key) or key not in _ALLOWED_KEYS:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key not in os.environ:
            os.environ[key] = value
