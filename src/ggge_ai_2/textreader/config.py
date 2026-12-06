from __future__ import annotations

from pathlib import Path

import anthropic
import yaml

from ggge_ai_2.textreader.claude import ClaudeTextReader
from ggge_ai_2.textreader.contract import TextReader
from ggge_ai_2.textreader.ollama import OllamaTextReader


def load_text_reader(path: Path) -> TextReader:
    """Return the reader that the key 'reader' names.

    The Anthropic client reads ANTHROPIC_API_KEY from the environment.
    """
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    name = str(raw["reader"])
    if name not in ("anthropic", "ollama"):
        raise ValueError(f"unknown text reader: {name}")
    values = raw[name]
    if name == "anthropic":
        client = anthropic.Anthropic(timeout=float(values["timeout_s"]))
        return ClaudeTextReader(client, str(values["model"]))
    return OllamaTextReader(
        base_url=str(values["base_url"]),
        model=str(values["model"]),
        timeout=float(values["timeout_s"]),
        num_ctx=int(values["num_ctx"]),
    )
