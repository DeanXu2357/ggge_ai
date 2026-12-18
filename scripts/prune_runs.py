"""Delete the kept frames of the older runs of run_loop_v2.py.

usage:
  uv run python scripts/prune_runs.py [--root data/runs] [--keep 20] [--dry-run]

The newest --keep runs that kept frames keep their stream/ directory. The script deletes the
stream/ directory of each older run. The other files of a run stay. run_loop_v2.py does the
same at the end of each run.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ggge_ai_2.agent.retention import KEEP_RUNS, prune_frames


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Delete the kept frames of the older runs.")
    parser.add_argument("--root", type=Path, default=Path("data/runs"))
    parser.add_argument("--keep", type=int, default=KEEP_RUNS)
    parser.add_argument("--dry-run", action="store_true", help="name the frames; delete nothing")
    args = parser.parse_args(argv)
    pruned = prune_frames(args.root, args.keep, args.dry_run)
    verb = "would delete" if args.dry_run else "deleted"
    for frames in pruned:
        print(f"{verb} {frames}")
    runs = "run" if len(pruned) == 1 else "runs"
    print(f"{verb} the frames of {len(pruned)} {runs}; kept the frames of the newest {args.keep}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
