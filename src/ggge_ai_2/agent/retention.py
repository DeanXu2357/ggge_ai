from __future__ import annotations

import re
import shutil
from pathlib import Path

KEEP_RUNS = 20
RUN_NAME = re.compile(r"\d{8}-\d{6}")


def prune_frames(root: Path, keep: int = KEEP_RUNS, dry_run: bool = False) -> list[Path]:
    """Delete the kept frames ('stream/') of each run in root, except the newest 'keep' runs
    that kept frames. Return the deleted directories, newest first.

    Only a directory with a run time as its name ('YYYYMMDD-HHMMSS') is a run.
    """
    runs = sorted(
        (
            run
            for run in root.iterdir()
            if RUN_NAME.fullmatch(run.name) and (run / "stream").is_dir()
        ),
        key=lambda run: run.name,
        reverse=True,
    )
    pruned = [run / "stream" for run in runs[keep:]]
    if not dry_run:
        for frames in pruned:
            shutil.rmtree(frames)
    return pruned
