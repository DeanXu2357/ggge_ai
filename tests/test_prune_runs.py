from __future__ import annotations

from pathlib import Path

import pytest

from scripts.prune_runs import main


def make_run(root: Path, name: str) -> Path:
    frames = root / name / "stream"
    frames.mkdir(parents=True)
    (frames / "000001.png").write_bytes(b"png")
    return root / name


def test_deletes_the_older_frames_and_names_each_run(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    older = make_run(tmp_path, "20261217-090000")
    newer = make_run(tmp_path, "20261218-090000")

    assert main(["--root", str(tmp_path), "--keep", "1"]) == 0

    assert not (older / "stream").exists()
    assert (newer / "stream").exists()
    assert capsys.readouterr().out.splitlines() == [
        f"deleted {older / 'stream'}",
        "deleted the frames of 1 run; kept the frames of the newest 1",
    ]


def test_dry_run_names_the_frames_and_deletes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    older = make_run(tmp_path, "20261217-090000")
    make_run(tmp_path, "20261218-090000")

    assert main(["--root", str(tmp_path), "--keep", "1", "--dry-run"]) == 0

    assert (older / "stream").exists()
    assert capsys.readouterr().out.splitlines() == [
        f"would delete {older / 'stream'}",
        "would delete the frames of 1 run; kept the frames of the newest 1",
    ]
