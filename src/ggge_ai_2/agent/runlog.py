from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.stream.files import FrameFiles


@dataclass(frozen=True)
class StepRecord:
    frame_seq: int
    time: float
    interpreted: str | None
    believed: str | None
    auto: str | None
    passing: str | None
    expected: tuple[str | None, ...]
    matched: bool | None
    outside_candidates: bool
    step: str | None
    gesture: str | None
    frame: str
    trace_id: str | None


class RunLog:
    def __init__(self, run_dir: Path, files: FrameFiles) -> None:
        self.run_dir = run_dir
        self.files = files

    def record(self, entry: StepRecord, frame: Frame) -> None:
        self.files.save_frame(frame)
        with (self.run_dir / "steps.jsonl").open("a", encoding="utf-8") as steps:
            steps.write(json.dumps(asdict(entry), ensure_ascii=False) + "\n")
