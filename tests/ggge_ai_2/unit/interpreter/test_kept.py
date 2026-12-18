from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
import pytest

from ggge_ai_2.interpreter.contract import Screen, Situation, TransitionFrame
from ggge_ai_2.interpreter.kept import KeptInterpreter
from ggge_ai_2.stream.contract import Frame

FRAMES = [
    Frame(np.full((8, 8, 3), value, np.uint8), 10.0 + index, 100 + index)
    for index, value in enumerate((0, 128, 255))
]


@dataclass
class Fixed:
    situation: Situation | None = None
    error: Exception | None = None
    read: list[int] = field(default_factory=list)

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        self.read.append(frame.seq)
        if self.error is not None:
            raise self.error
        return self.situation


def index_rows(directory: Path) -> list[str]:
    return (directory / "frames.csv").read_text().splitlines()


def test_keeps_each_frame_that_the_interpreter_reads_and_its_capture_time(
    tmp_path: Path,
) -> None:
    situation = Situation(100, Screen.STORY_STAGE_LIST)
    inner = Fixed(situation)

    with KeptInterpreter(inner, tmp_path) as interpreter:
        given = [interpreter.interpret(frame, frozenset()) for frame in FRAMES]

    assert given == [situation] * len(FRAMES)
    assert inner.read == [frame.seq for frame in FRAMES]
    assert index_rows(tmp_path) == [
        "seq,captured_at",
        *(f"{frame.seq},{frame.captured_at}" for frame in FRAMES),
    ]
    for frame in FRAMES:
        kept = cv2.imread(str(tmp_path / f"{frame.seq:06d}.png"))
        assert kept is not None
        assert np.array_equal(kept, frame.image)


def test_keeps_a_frame_once_when_the_interpreter_reads_it_again(tmp_path: Path) -> None:
    with KeptInterpreter(Fixed(), tmp_path) as interpreter:
        interpreter.interpret(FRAMES[0], frozenset())
        interpreter.interpret(FRAMES[0], frozenset())

    assert index_rows(tmp_path) == ["seq,captured_at", f"{FRAMES[0].seq},{FRAMES[0].captured_at}"]


def test_keeps_a_transition_frame(tmp_path: Path) -> None:
    inner = Fixed(error=TransitionFrame(FRAMES[1].seq))

    with KeptInterpreter(inner, tmp_path) as interpreter:
        with pytest.raises(TransitionFrame):
            interpreter.interpret(FRAMES[1], frozenset())

    assert (tmp_path / f"{FRAMES[1].seq:06d}.png").is_file()


def test_logs_a_frame_that_it_cannot_write(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with KeptInterpreter(Fixed(), tmp_path) as interpreter:
        (tmp_path / "frames.csv").unlink()
        (tmp_path / "frames.csv").mkdir()
        interpreter.interpret(FRAMES[2], frozenset())

    assert [record.__dict__["frame_seq"] for record in caplog.records] == [FRAMES[2].seq]
