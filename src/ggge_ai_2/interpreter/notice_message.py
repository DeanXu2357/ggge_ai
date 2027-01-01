from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ggge_ai_2.interpreter.contract import Interpreter, Screen, Situation
from ggge_ai_2.interpreter.elements.notice import (
    FRAME_BOX,
    FRAME_SCORE,
    notice_body,
    notice_frame,
)
from ggge_ai_2.interpreter.elements.weapon_info import SHIFT
from ggge_ai_2.stream.contract import Frame
from ggge_ai_2.textreader.contract import TextKind, TextReader

log = logging.getLogger(__name__)

NOTICE_SCREENS = frozenset({Screen.ERROR_300_NOTIFY, Screen.DAY_CHANGE_NOTIFY})


@dataclass
class NoticeMessageInterpreter:
    """Read and log the body of a single-button return notice once per appearance."""

    inner: Interpreter
    reader: TextReader
    _last_screen: Screen | None = field(default=None, init=False)

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        situation = self.inner.interpret(frame, candidates)
        screen = None if situation is None else situation.screen
        if screen is not None and screen in NOTICE_SCREENS and screen is not self._last_screen:
            self._log_body(frame, screen)
        self._last_screen = screen
        return situation

    def _log_body(self, frame: Frame, screen: Screen) -> None:
        height, width = frame.image.shape[:2]
        if height < FRAME_BOX[3] or width < FRAME_BOX[2]:
            log.warning(
                "notice message unread",
                extra={"screen": screen.value, "frame_seq": frame.seq},
            )
            return
        box = FRAME_BOX
        if width >= FRAME_BOX[2] + SHIFT and FRAME_BOX[0] >= SHIFT:
            found = notice_frame(frame.image)
            if found.score >= FRAME_SCORE:
                box = found.box
        lines = self.reader.read(notice_body(frame.image, box), TextKind.TEXT)
        if lines is None:
            log.warning(
                "notice message unread",
                extra={"screen": screen.value, "frame_seq": frame.seq},
            )
            return
        log.info(
            "notice message",
            extra={"screen": screen.value, "frame_seq": frame.seq, "lines": list(lines)},
        )
