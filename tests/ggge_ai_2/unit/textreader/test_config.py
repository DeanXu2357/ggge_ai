from __future__ import annotations

from pathlib import Path

import pytest

from ggge_ai_2.textreader.claude import ClaudeTextReader
from ggge_ai_2.textreader.config import load_text_reader
from ggge_ai_2.textreader.ollama import OllamaTextReader

REPO_CONFIG = Path(__file__).resolve().parents[4] / "config" / "text_reader.yaml"
BLOCKS = """
anthropic:
  model: claude-haiku-5-5
  timeout_s: 30
ollama:
  base_url: http://gpu:11434
  model: gemma4:31b
  timeout_s: 45
  num_ctx: 4096
"""


def config(tmp_path: Path, reader: str) -> Path:
    path = tmp_path / "text_reader.yaml"
    path.write_text(f"reader: {reader}\n{BLOCKS}", encoding="utf-8")
    return path


def test_the_config_gives_the_ollama_reader(tmp_path: Path) -> None:
    reader = load_text_reader(config(tmp_path, "ollama"))

    assert reader == OllamaTextReader("http://gpu:11434", "gemma4:31b", 45.0, 4096)


def test_the_config_gives_the_claude_reader(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")

    reader = load_text_reader(config(tmp_path, "anthropic"))

    assert isinstance(reader, ClaudeTextReader)
    assert (reader.model, reader.client.timeout) == ("claude-haiku-5-5", 30.0)


def test_an_unknown_reader_fails(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown text reader: other"):
        load_text_reader(config(tmp_path, "other"))


def test_the_config_of_the_repo_loads(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")

    load_text_reader(REPO_CONFIG)
