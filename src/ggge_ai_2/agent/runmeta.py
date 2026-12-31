from __future__ import annotations

import json
import subprocess
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml

from ggge_ai_2.device.status import ServiceInfo

META_FILE = "run.json"


def script_version(repo: Path) -> dict[str, Any]:
    """Return the version of the checkout, in the form of 'Build' in the device contract."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], capture_output=True, text=True, check=True, cwd=repo
        ).stdout.strip()

    revision, time = git("show", "-s", "--format=%H %cI").split()
    modified = git("status", "--porcelain", "--untracked-files=no") != ""
    return {"revision": revision, "time": time, "modified": modified}


def llm_config(path: Path) -> dict[str, Any]:
    """Return the path and the whole content of the LLM config. The file can change after the
    run."""
    return {"path": str(path), "content": yaml.safe_load(path.read_text(encoding="utf-8"))}


@dataclass(frozen=True)
class RunMeta:
    """The facts of one run that its logs do not give: the versions, the start options, and
    the start and the end of the run."""

    run_id: str
    started_at: datetime
    command: tuple[str, ...]
    code_version: str
    app_version: str
    stage: str
    survey_stage: bool
    seed: int
    device: str
    serial: str
    service: ServiceInfo | None
    environment: dict[str, Any]
    llm_config: dict[str, Any]
    ended_at: datetime | None = None
    exit_code: int | None = None
    error: str | None = None

    def ended(
        self, at: datetime, exit_code: int | None = None, error: str | None = None
    ) -> RunMeta:
        return replace(self, ended_at=at, exit_code=exit_code, error=error)

    def write(self, run_dir: Path) -> None:
        data = {
            "run_id": self.run_id,
            "started_at": self.started_at.isoformat(),
            "ended_at": None if self.ended_at is None else self.ended_at.isoformat(),
            "seconds": None
            if self.ended_at is None
            else (self.ended_at - self.started_at).total_seconds(),
            "exit_code": self.exit_code,
            "error": self.error,
            "command": list(self.command),
            "code_version": self.code_version,
            "app_version": self.app_version,
            "stage": self.stage,
            "survey_stage": self.survey_stage,
            "seed": self.seed,
            "device": self.device,
            "serial": self.serial,
            "service": None if self.service is None else asdict(self.service),
            "environment": self.environment,
            "llm_config": self.llm_config,
        }
        # A reader never sees a half-written file, also when the run stops during the write.
        partial = run_dir / f"{META_FILE}.partial"
        partial.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", "utf-8")
        partial.replace(run_dir / META_FILE)
