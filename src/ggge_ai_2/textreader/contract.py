from __future__ import annotations

from enum import StrEnum
from typing import Protocol

import numpy as np


class TextKind(StrEnum):
    # One line: the name of a weapon or of a skill.
    NAME = "name"
    # One or more lines: a description, an effect or a use limit.
    TEXT = "text"
    # Two lines: the kind word in the box of an ability chip, then the text of the chip.
    CHIP = "chip"
    # One or more lines: the text of a series logo, which can be Japanese or English.
    LOGO = "logo"


class TextReader(Protocol):
    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        """Return the text lines of the image as the game shows them: a logo in its own
        language, and each other kind in Traditional Chinese.

        Return None when the reader gives no answer in the schema. Return None also when an
        answer that is not a logo has a Simplified Chinese or Japanese form of a character.
        Do not guess the text: the survey stores it.
        """
        ...
