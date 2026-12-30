from __future__ import annotations

from pathlib import Path

import pytest

from ggge_ai_2.textreader.config import load_workers

REPO_CONFIG = Path(__file__).resolve().parents[4] / "config" / "llm.yaml"


def config(tmp_path: Path, workers: str) -> Path:
    path = tmp_path / "llm.yaml"
    path.write_text(f"text_reader_workers: {workers}\n", encoding="utf-8")
    return path


def test_the_config_gives_the_number_of_workers(tmp_path: Path) -> None:
    assert load_workers(config(tmp_path, "3")) == 3


@pytest.mark.parametrize("workers", ["0", "many", "true"])
def test_a_wrong_number_of_workers_fails(tmp_path: Path, workers: str) -> None:
    with pytest.raises(ValueError, match="text_reader_workers"):
        load_workers(config(tmp_path, workers))


def test_the_config_of_the_repo_loads() -> None:
    assert load_workers(REPO_CONFIG) >= 1
