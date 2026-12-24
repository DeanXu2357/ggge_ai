from __future__ import annotations

from pathlib import Path

from ggge_ai_2.agent.retention import prune_frames


def make_run(root: Path, name: str, frames: bool = True) -> Path:
    run_dir = root / name
    run_dir.mkdir(parents=True)
    (run_dir / "run.log").write_text("{}\n")
    if frames:
        (run_dir / "stream").mkdir()
        (run_dir / "stream" / "000001.png").write_bytes(b"png")
    return run_dir


def test_deletes_the_kept_frames_of_each_run_before_the_newest_runs(tmp_path: Path) -> None:
    names = ["20261216-090000", "20261217-090000", "20261218-090000", "20261218-100000"]
    runs = [make_run(tmp_path, name) for name in names]

    pruned = prune_frames(tmp_path, keep=2)

    assert pruned == [runs[1] / "stream", runs[0] / "stream"]
    assert [(run / "stream").exists() for run in runs] == [False, False, True, True]
    assert all((run / "run.log").exists() for run in runs)


def test_counts_only_the_runs_that_kept_frames(tmp_path: Path) -> None:
    older = make_run(tmp_path, "20261217-090000")
    make_run(tmp_path, "20261218-090000", frames=False)
    newer = make_run(tmp_path, "20261218-100000")

    assert prune_frames(tmp_path, keep=2) == []
    assert (older / "stream").exists()
    assert (newer / "stream").exists()


def test_leaves_a_directory_with_a_name_that_is_not_a_run_time(tmp_path: Path) -> None:
    other = make_run(tmp_path, "verify-uc-hard-1-20261201-010702")
    make_run(tmp_path, "20261218-090000")

    assert prune_frames(tmp_path, keep=1) == []
    assert (other / "stream").exists()


def test_dry_run_deletes_nothing(tmp_path: Path) -> None:
    older = make_run(tmp_path, "20261217-090000")
    make_run(tmp_path, "20261218-090000")

    assert prune_frames(tmp_path, keep=1, dry_run=True) == [older / "stream"]
    assert (older / "stream").exists()
