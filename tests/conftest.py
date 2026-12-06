from __future__ import annotations

import os
from typing import Any

import pytest

from tests.ggge_ai_2.unit.mapparser.tolerance import TALLIES, describe

SUMMARY_LINES = pytest.StashKey[dict[str, str]]()
SUMMARY_KEY = "map_tolerance_summary"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--update-tolerance-baseline",
        action="store_true",
        help="write the current map parser recognition rates into tolerance_baseline.json",
    )


THREAD_LIMIT_VARS = (
    "OPENBLAS_NUM_THREADS",
    "OMP_NUM_THREADS",
    "MKL_NUM_THREADS",
    "NUMEXPR_NUM_THREADS",
)


def pytest_configure(config: pytest.Config) -> None:
    # OpenBLAS and OpenCV default to one thread per CPU core, which oversubscribes the CPU under
    # xdist. Set the environment variables on the controller before worker processes spawn.
    if getattr(config.option, "numprocesses", None):
        for name in THREAD_LIMIT_VARS:
            os.environ.setdefault(name, "1")
    if os.environ.get("PYTEST_XDIST_WORKER"):
        import cv2

        cv2.setNumThreads(1)


def pytest_sessionfinish(session: pytest.Session) -> None:
    workeroutput: dict[str, Any] | None = getattr(session.config, "workeroutput", None)
    if workeroutput is None:
        return
    tallies = session.config.stash.get(TALLIES, {})
    if tallies:
        workeroutput[SUMMARY_KEY] = {
            capability: describe(capability, tally) for capability, tally in tallies.items()
        }


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node: Any, error: object) -> None:
    summary: dict[str, str] | None = node.workeroutput.get(SUMMARY_KEY)
    if summary:
        node.config.stash.setdefault(SUMMARY_LINES, {}).update(summary)


def pytest_terminal_summary(
    terminalreporter: pytest.TerminalReporter, config: pytest.Config
) -> None:
    lines = {
        capability: describe(capability, tally)
        for capability, tally in config.stash.get(TALLIES, {}).items()
    }
    lines.update(config.stash.get(SUMMARY_LINES, {}))
    if not lines:
        return
    terminalreporter.section("map parser recognition against the ruled cases")
    for line in lines.values():
        terminalreporter.write_line(line)
