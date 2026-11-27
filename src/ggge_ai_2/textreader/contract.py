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


class TextReader(Protocol):
    def read(self, image: np.ndarray, kind: TextKind) -> tuple[str, ...] | None:
        """Return the text lines of the image in Traditional Chinese, as the game shows them.

        Return None when the reader gives no answer in the schema, or an answer with a
        Simplified Chinese or Japanese form of a character. Do not guess the text: the survey
        stores it.
        """
        ...
