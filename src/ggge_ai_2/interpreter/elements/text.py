"""Match a fixed text of the game with a template of its strokes."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.region import template
from ggge_ai_2.interpreter.elements.weapon_info import search
from ggge_ai_2.screenmodel.contract import Rect

# On the labeled frames a text gives 0.86 or more in its own place and 0.72 or less elsewhere.
TEXT_SCORE = 0.8


def text_score(image: np.ndarray, box: Rect, name: str) -> float:
    left, top, right, bottom = search(box)
    # White text is high in all three channels. A blue or an orange button is low in at least
    # one, so the lowest channel separates the strokes from the button. The HSV value does not.
    ink = image[max(0, top) : bottom, left:right].min(axis=2)
    _, best, _, _ = cv2.minMaxLoc(cv2.matchTemplate(ink, template(name), cv2.TM_CCOEFF_NORMED))
    return float(best)


def has_text(image: np.ndarray, box: Rect, name: str) -> bool:
    return text_score(image, box, name) >= TEXT_SCORE


def read_text[Text: StrEnum](
    image: np.ndarray, boxes: Mapping[Text, Rect], prefix: str
) -> Text | None:
    """Return the text that fits best in its box, or None for an unknown text."""
    scores = {text: text_score(image, box, f"{prefix}_{text.value}") for text, box in boxes.items()}
    best = max(scores, key=lambda text: scores[text])
    return best if scores[best] >= TEXT_SCORE else None
