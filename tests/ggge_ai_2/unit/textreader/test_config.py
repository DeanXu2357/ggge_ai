from __future__ import annotations

from pathlib import Path

from ggge_ai_2.textreader.config import load_text_reader

REPO_CONFIG = Path(__file__).resolve().parents[4] / "config" / "text_reader.yaml"


def test_the_config_gives_the_reader_of_the_model(tmp_path: Path) -> None:
    path = tmp_path / "text_reader.yaml"
    path.write_text(
        "base_url: http://gpu:11434\nmodel: gemma4:31b\ntimeout_s: 45\nnum_ctx: 4096\n",
        encoding="utf-8",
    )

    reader = load_text_reader(path)

    assert (reader.base_url, reader.model, reader.timeout, reader.num_ctx) == (
        "http://gpu:11434",
        "gemma4:31b",
        45.0,
        4096,
    )


def test_the_config_of_the_repo_loads() -> None:
    assert load_text_reader(REPO_CONFIG).model == "gemma4:31b"
