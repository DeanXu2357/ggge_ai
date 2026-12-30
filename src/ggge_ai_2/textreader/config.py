from __future__ import annotations

from pathlib import Path

import yaml


def load_workers(path: Path) -> int:
    """Return the number of threads that read the text crops."""
    workers = yaml.safe_load(path.read_text(encoding="utf-8"))["text_reader_workers"]
    if type(workers) is not int or workers < 1:
        raise ValueError(f"text_reader_workers is not a whole number from 1: {workers}")
    return workers
