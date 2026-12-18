"""Print the total time of each span name for one or more runs of run_loop_v2.py.

usage:
  uv run python scripts/span_times.py RUN_DIR [RUN_DIR ...]

Each run gives one block: the number of loop cycles, the total seconds of each span name,
and the total seconds of the LLM calls. A span can hold spans of other names, so the totals
of different names overlap.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

SPAN_FILE = "spans.jsonl"
LLM = "llm"
CYCLE = "cycle"


def spans(path: Path) -> Iterator[tuple[str, float]]:
    """Give the name and the seconds of each span in an OTLP JSON span file."""
    for line in path.read_text(encoding="utf-8").splitlines():
        for resource in json.loads(line).get("resourceSpans", []):
            for scope in resource.get("scopeSpans", []):
                for span in scope.get("spans", []):
                    # OTLP JSON leaves out a field with the value 0.
                    end, start = span.get("endTimeUnixNano", 0), span.get("startTimeUnixNano", 0)
                    nanos = int(end) - int(start)
                    yield span["name"], nanos / 1e9


def span_totals(path: Path) -> dict[str, float]:
    totals: dict[str, float] = {}
    for name, seconds in spans(path):
        totals[name] = totals.get(name, 0.0) + seconds
    return totals


def report(run_dir: Path) -> list[str]:
    path = run_dir / SPAN_FILE
    totals = span_totals(path)
    cycles = Counter(name for name, _ in spans(path))[CYCLE]
    lines = [f"{run_dir.name}: {cycles} cycles"]
    width = max(len(name) for name in totals) if totals else 0
    for name, seconds in sorted(totals.items(), key=lambda item: -item[1]):
        lines.append(f"  {name:<{max(width, 9)}}{seconds:>7.3f} s")
    lines.append(f"  {'LLM total':<{max(width, 9)}}{totals.get(LLM, 0.0):>7.3f} s")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Total the span times of runs.")
    parser.add_argument("run_dirs", nargs="+", type=Path)
    args = parser.parse_args(argv)
    status = 0
    for run_dir in args.run_dirs:
        if not (run_dir / SPAN_FILE).is_file():
            print(f"{run_dir.name}: no {SPAN_FILE}", file=sys.stderr)
            status = 1
            continue
        print("\n".join(report(run_dir)))
    return status


if __name__ == "__main__":
    sys.exit(main())
