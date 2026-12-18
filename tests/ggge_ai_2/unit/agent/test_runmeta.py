from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ggge_ai_2.agent.runmeta import RunMeta
from ggge_ai_2.device.status import ServiceInfo

TAIPEI = timezone(timedelta(hours=8))
STARTED = datetime(2026, 12, 18, 16, 36, 1, tzinfo=TAIPEI)
SERVICE = ServiceInfo(
    contract_version="2",
    build_revision="04bc1db9a95702ba2a6f56e9746f5cba6b70a202",
    build_time="2026-12-17T11:40:07Z",
    build_modified=True,
    codec="h264",
    bit_rate=32_000_000,
    max_size=0,
)
META = RunMeta(
    run_id="20261218-163601",
    started_at=STARTED,
    command=("scripts/run_loop_v2.py", "--device", "service", "--stage", "uc-hard-1"),
    code_version="b59f811a",
    app_version="2.9.0",
    stage="uc-hard-1",
    seed=58563340,
    device="service",
    serial="R5CRC37JBYJ",
    service=SERVICE,
)


def read(run_dir: Path) -> dict[str, object]:
    return json.loads((run_dir / "run.json").read_text(encoding="utf-8"))


def test_a_started_run_has_no_end(tmp_path: Path) -> None:
    META.write(tmp_path)

    assert read(tmp_path) == {
        "run_id": "20261218-163601",
        "started_at": "2026-12-18T16:36:01+08:00",
        "ended_at": None,
        "seconds": None,
        "exit_code": None,
        "error": None,
        "command": ["scripts/run_loop_v2.py", "--device", "service", "--stage", "uc-hard-1"],
        "code_version": "b59f811a",
        "app_version": "2.9.0",
        "stage": "uc-hard-1",
        "seed": 58563340,
        "device": "service",
        "serial": "R5CRC37JBYJ",
        "service": {
            "contract_version": "2",
            "build_revision": "04bc1db9a95702ba2a6f56e9746f5cba6b70a202",
            "build_time": "2026-12-17T11:40:07Z",
            "build_modified": True,
            "codec": "h264",
            "bit_rate": 32_000_000,
            "max_size": 0,
        },
    }


def test_an_ended_run_gives_its_end_time_duration_and_exit_code(tmp_path: Path) -> None:
    META.write(tmp_path)

    META.ended(STARTED + timedelta(minutes=63, seconds=2.5), exit_code=0).write(tmp_path)

    written = read(tmp_path)
    assert written["ended_at"] == "2026-12-18T17:39:03.500000+08:00"
    assert written["seconds"] == 3782.5
    assert written["exit_code"] == 0
    assert written["error"] is None


def test_a_run_that_raised_gives_the_error_type(tmp_path: Path) -> None:
    META.ended(STARTED + timedelta(seconds=10), error="KeyboardInterrupt").write(tmp_path)

    written = read(tmp_path)
    assert written["exit_code"] is None
    assert written["error"] == "KeyboardInterrupt"


def test_an_adb_run_has_no_service(tmp_path: Path) -> None:
    RunMeta(**{**META.__dict__, "device": "adb", "service": None}).write(tmp_path)

    assert read(tmp_path)["service"] is None
