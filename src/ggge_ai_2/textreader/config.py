from __future__ import annotations

from pathlib import Path

import yaml

from ggge_ai_2.textreader.ollama import OllamaTextReader


def load_text_reader(path: Path) -> OllamaTextReader:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    return OllamaTextReader(
        base_url=str(raw["base_url"]),
        model=str(raw["model"]),
        timeout=float(raw["timeout_s"]),
        num_ctx=int(raw["num_ctx"]),
    )
