from __future__ import annotations

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.region import template
from ggge_ai_2.screenmodel.contract import Rect

# The panel shows the text of a weapon, a skill or a response. Its content changes, but each
# panel has a straight white line on its left side, an end of the line at the top left and a
# slanted end at the bottom left, and a dark blue translucent backdrop.
PANEL_BOX: Rect = (1538, 280, 2216, 545)
LINE_X = 1542
LINE_ROWS = (296, 524)
# The top left corners of the templates in the frame. Each template is the median of the
# darkest channel of 19 labeled panels.
CORNERS = {
    "description_panel_top_left": (1534, 280),
    "description_panel_bottom_left": (1534, 516),
}
BACKDROP_LEFT, BACKDROP_RIGHT = 1552, 2205

# A display cutout moves the other panels of the battle HUD by 33 px. No frame shows this panel
# at the other places yet.
SHIFTS = (0, -33, 33)
LINE_SLACK = 2

# A grid line of the map leans, so it crosses a pixel column on a part of the rows only. The
# 19 panels have a line share of 0.79 or more, corners of 0.47 or more and a backdrop share of
# 0.52 or more. In 4500 map frames the largest line share is 0.52.
LINE_SHARE_MIN = 0.65
CORNER_SCORE_MIN = 0.4
BACKDROP_SHARE_MIN = 0.35

LINE_RISE = 25
LINE_AROUND = 4
# The backdrop has a Lab b value under this limit, also over a red map.
BACKDROP_BLUE = 120
TEXT_WHITE = 150


def description_panel(image: np.ndarray) -> tuple[Rect, ...]:
    left, top, right, bottom = PANEL_BOX
    blue, green, red = cv2.split(image[: bottom + 1])
    darkest = cv2.min(cv2.min(blue, green), red)
    return tuple(
        (left + shift, top, right + shift, bottom)
        for shift in SHIFTS
        if _line_share(darkest, shift) >= LINE_SHARE_MIN
        and _corner_score(darkest, shift) >= CORNER_SCORE_MIN
        and _backdrop_share(image, darkest, shift) >= BACKDROP_SHARE_MIN
    )[:1]


def _line_share(darkest: np.ndarray, shift: int) -> float:
    """Return the share of the rows where one pixel column is brighter than both its sides."""
    reach = LINE_SLACK + LINE_AROUND
    x = LINE_X + shift
    near = darkest[slice(*LINE_ROWS), x - reach : x + reach + 1].astype(np.int16)
    line = near[:, LINE_AROUND:-LINE_AROUND]
    before, after = near[:, : -2 * LINE_AROUND], near[:, 2 * LINE_AROUND :]
    return float((line > np.maximum(before, after) + LINE_RISE).mean(axis=0).max())


def _corner_score(darkest: np.ndarray, shift: int) -> float:
    """Return the score of the weaker corner, with both corners at the same offset."""
    scores: list[np.ndarray] = []
    for name, (x, y) in CORNERS.items():
        corner = template(name)
        height, width = corner.shape
        around = darkest[y - 1 : y + height + 1, x + shift - 2 : x + shift + width + 2]
        scores.append(cv2.matchTemplate(around, corner, cv2.TM_CCOEFF_NORMED))
    return float(np.minimum(*scores).max())


def _backdrop_share(image: np.ndarray, darkest: np.ndarray, shift: int) -> float:
    area = slice(*LINE_ROWS), slice(BACKDROP_LEFT + shift, BACKDROP_RIGHT + shift)
    text = cv2.dilate((darkest[area] > TEXT_WHITE).astype(np.uint8), np.ones((7, 7), np.uint8))
    blue = cv2.cvtColor(image[area], cv2.COLOR_BGR2Lab)[..., 2] < BACKDROP_BLUE
    backdrop = blue[text == 0]
    return float(backdrop.mean()) if backdrop.size else 0.0
