import os

from modules.env_config import load_project_env


def test_loads_supported_project_settings_without_overwriting_environment(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# local settings\nLLM_PROVIDER=gemini\nGEMINI_MODEL=\"gemini-3.5-flash\"\n"
        "GEMINI_API_KEY=example-secret-value\nUNRELATED=value\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "from-process")

    load_project_env(env_file)

    assert os.environ["LLM_PROVIDER"] == "gemini"
    assert os.environ["GEMINI_MODEL"] == "gemini-3.5-flash"
    assert os.environ["GEMINI_API_KEY"] == "from-process"
    assert "UNRELATED" not in os.environ


def test_missing_env_file_is_a_noop(tmp_path, monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    load_project_env(tmp_path / "absent.env")
    assert "LLM_PROVIDER" not in os.environ
