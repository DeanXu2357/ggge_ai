from __future__ import annotations

from dataclasses import dataclass

from ggge_ai_2.interpreter.contract import Interpreter, Screen, Situation
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.stream.files import FrameFiles


@dataclass(frozen=True)
class KeptInterpreter:
    """Keep each frame that the inner interpreter reads."""

    inner: Interpreter
    files: FrameFiles

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        self.files.keep_read(frame)
        return self.inner.interpret(frame, candidates)
