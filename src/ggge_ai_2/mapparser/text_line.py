from __future__ import annotations

import cv2
import numpy as np

from ggge_ai_2.mapparser.contract import Rect

# The game writes the victory condition over the map, for example '敵軍全滅' or
# '擊敗6架敵軍'. All positions are in pixels of a 2340x1080 frame. The line stands around
# LINE_CENTER, and its length changes with the text. The band has space above and below the
# line, so that a tall bright object does not look like a line.
LINE_CENTER = (1180, 106)
BAND_HALF = 45
# The rows of the line come from the columns within this distance from the center.
CORE_HALF = 45
LINE_HEIGHT = (24, 42)
LINE_WIDTH_MIN = 60
# The place of '敵軍全滅 / 第三軍全滅', the longest line in the runs up to 2026-12-31.
LONGEST_LINE: Rect = (1012, 92, 1349, 120)
# The largest space inside a line. The text '敵軍全滅 / 第三軍全滅' has wide spaces.
SPACE_MAX = 30

# Snow, buildings and white units are as white as the text. A stroke is also thin, so it is
# much brighter than the pixels around it.
STROKE_BRIGHT = 175
STROKE_RISE = 45
STROKE_AROUND = 13
STROKE_CHROMA_MAX = 14.0
# A longer straight run of bright pixels is a grid line.
GRID_LINE_ACROSS = 41
GRID_LINE_DOWN = 36

ROW_INK_MIN = 0.12
ROW_INK_OF_LINE = 0.4
COLUMN_INK_MIN = 0.06
LINE_INK = (0.2, 0.65)
# The rows next to the line are clear when they have at most this share of its ink.
MARGIN_INK_MAX = 0.35


def read_text_line(image: np.ndarray, rects: tuple[Rect, ...]) -> Rect | None:
    """Return the frame rectangle of the text line over the map, or None.

    'rects' is the HUD, which holds other text.
    """
    center, middle = LINE_CENTER
    first_row = middle - BAND_HALF
    strokes = _strokes(image[first_row : middle + BAND_HALF])
    for left, top, right, bottom in rects:
        strokes[max(top - first_row, 0) : max(bottom - first_row, 0), left:right] = False
    rows = _line_rows(strokes[:, center - CORE_HALF : center + CORE_HALF])
    if rows is None:
        return None
    top, bottom = rows
    left, right = _line_columns(strokes[top:bottom].mean(axis=0) > COLUMN_INK_MIN, center)
    if right - left < LINE_WIDTH_MIN:
        return None
    ink = strokes[top:bottom, left:right].mean()
    margins = (strokes[max(top - 7, 0) : max(top - 2, 0)], strokes[bottom + 2 : bottom + 7])
    if not LINE_INK[0] <= ink <= LINE_INK[1] or any(
        margin.size and margin[:, left:right].mean() > MARGIN_INK_MAX * ink for margin in margins
    ):
        return None
    return left, first_row + top, right, first_row + bottom


def _strokes(band: np.ndarray) -> np.ndarray:
    darkest = band.min(axis=2)
    around = np.ones((STROKE_AROUND, STROKE_AROUND), np.uint8)
    rise = cv2.morphologyEx(darkest, cv2.MORPH_TOPHAT, around)
    lab = cv2.cvtColor(band, cv2.COLOR_BGR2Lab).astype(np.float32)
    chroma = np.hypot(lab[..., 1] - 128, lab[..., 2] - 128)
    bright = (darkest >= STROKE_BRIGHT) & (rise >= STROKE_RISE) & (chroma < STROKE_CHROMA_MAX)
    marked = bright.astype(np.uint8)
    across = cv2.morphologyEx(marked, cv2.MORPH_OPEN, np.ones((1, GRID_LINE_ACROSS), np.uint8))
    down = cv2.morphologyEx(marked, cv2.MORPH_OPEN, np.ones((GRID_LINE_DOWN, 1), np.uint8))
    lines = cv2.dilate(cv2.max(across, down), np.ones((3, 3), np.uint8))
    return bright & (lines == 0)


def _line_rows(core: np.ndarray) -> tuple[int, int] | None:
    ink = core.mean(axis=1)
    inked = ink >= max(ROW_INK_MIN, ROW_INK_OF_LINE * float(np.percentile(ink, 85)))
    closed = cv2.morphologyEx(
        inked.astype(np.uint8)[:, None], cv2.MORPH_CLOSE, np.ones((5, 1), np.uint8)
    )[:, 0]
    steps = np.flatnonzero(np.diff(closed, prepend=0, append=0))
    runs = [(int(top), int(bottom)) for top, bottom in zip(steps[::2], steps[1::2], strict=True)]
    if not runs:
        return None
    top, bottom = max(runs, key=lambda run: float(ink[run[0] : run[1]].sum()))
    return (top, bottom) if LINE_HEIGHT[0] <= bottom - top <= LINE_HEIGHT[1] else None


def _line_columns(inked: np.ndarray, center: int) -> tuple[int, int]:
    """Return the first column of the line and the column after its last one."""

    def reach(columns: np.ndarray) -> int:
        last = 0
        for column in np.flatnonzero(columns):
            if column - last > SPACE_MAX:
                break
            last = int(column)
        return last

    return center - reach(inked[center::-1]), center + reach(inked[center:]) + 1
