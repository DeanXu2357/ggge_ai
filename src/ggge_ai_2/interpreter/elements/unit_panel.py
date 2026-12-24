from __future__ import annotations

import cv2
import numpy as np

from ggge_ai_2.screenmodel.contract import Rect

PANEL_ROWS = (135, 255)
# Each panel has two blocks with straight vertical edges. The battle prep screens draw the
# left blocks a few pixels apart from the map screens (rec20261014-648: x=563 and x=976 for
# x=554 and x=971), and display cutout insets shift edge-anchored panels horizontally.
LEFT_PANEL_VARIANTS: tuple[tuple[int, int], ...] = ((554, 971), (563, 976))
RIGHT_PANEL_VARIANTS: tuple[tuple[int, int], ...] = ((1381, 1798),)
PANEL_SHIFT = 48
LINE_HALF = 2
LINE_AROUND = (5, 20)
LINE_PEAK_RATIO = 7.0
# The mech block between the two vertical borders holds a dark translucent backdrop with
# white name/HP/EN text. Checking this rejects two bare map grid lines that happen to sit
# 417 px apart on zoomed-in maps (rec20261014-1122).
MECH_TEXT_ROWS = (135, 225)
MECH_TEXT_INSET = 15
WHITE_THRESHOLD = 170
DARK_THRESHOLD = 120
WHITE_SHARE = (0.08, 0.45)
DARK_SHARE_MIN = 0.40
LEFT_PANEL_BOX: Rect = (145, 118, 978, 295)
RIGHT_PANEL_BOX: Rect = (1382, 118, 2215, 295)


def _median_ratios(image: np.ndarray, variants: tuple[tuple[int, int], ...]) -> np.ndarray:
    """Return, for each column near the variants, the median row gradient over the median
    background gradient beside it. A straight vertical border stays high across most rows,
    while a slanted map grid line crosses any single column on fewer than half the rows."""
    top, bottom = PANEL_ROWS
    gray = cv2.cvtColor(image[top:bottom], cv2.COLOR_BGR2GRAY).astype(np.float32)
    diff = np.abs(np.diff(gray, axis=1))
    mean_grad = diff.mean(axis=0)
    median_grad = np.median(diff, axis=0)
    near, far = LINE_AROUND
    columns = [x for pair in variants for x in pair]
    pad = PANEL_SHIFT + LINE_HALF
    start = max(far, min(columns) - pad)
    end = min(mean_grad.shape[0] - far, max(columns) + pad + 1)
    ratios = np.zeros(mean_grad.shape[0], dtype=np.float32)
    for x in range(start, end):
        around = np.concatenate([mean_grad[x - far : x - near], mean_grad[x + near : x + far]])
        ratios[x] = median_grad[x] / (float(np.median(around)) + 1.0)
    return ratios


def _has_mech_block(image: np.ndarray, left: int, right: int) -> bool:
    top, bottom = MECH_TEXT_ROWS
    area = image[top:bottom, left + MECH_TEXT_INSET : right - MECH_TEXT_INSET]
    if area.size == 0:
        return False
    white = float((area.min(axis=2) >= WHITE_THRESHOLD).mean())
    dark = float((area.max(axis=2) <= DARK_THRESHOLD).mean())
    return WHITE_SHARE[0] <= white <= WHITE_SHARE[1] and dark >= DARK_SHARE_MIN


def _panel_shift(image: np.ndarray, variants: tuple[tuple[int, int], ...]) -> int | None:
    ratios = _median_ratios(image, variants)
    best_dx = 0
    best_score = -1.0
    best_exact = -1.0
    for pair in variants:
        for dx in range(-PANEL_SHIFT, PANEL_SHIFT + 1):
            peaks = [float(ratios[x + dx - LINE_HALF : x + dx + LINE_HALF + 1].max()) for x in pair]
            score = min(peaks)
            if score < LINE_PEAK_RATIO:
                continue
            if not _has_mech_block(image, pair[0] + dx, pair[1] + dx):
                continue
            exact = sum(float(ratios[x + dx]) for x in pair)
            if score > best_score or (score == best_score and exact > best_exact):
                best_score, best_exact, best_dx = score, exact, dx
    return best_dx if best_score >= LINE_PEAK_RATIO else None


def _shift_box(image: np.ndarray, box: Rect, dx: int) -> Rect:
    left, top, right, bottom = box
    width = image.shape[1]
    return max(0, left + dx), top, min(width, right + dx), bottom


def left_unit_panel(image: np.ndarray) -> tuple[Rect, ...]:
    dx = _panel_shift(image, LEFT_PANEL_VARIANTS)
    if dx is None:
        return ()
    return (_shift_box(image, LEFT_PANEL_BOX, dx),)


def right_unit_panel(image: np.ndarray) -> tuple[Rect, ...]:
    dx = _panel_shift(image, RIGHT_PANEL_VARIANTS)
    if dx is None:
        return ()
    return (_shift_box(image, RIGHT_PANEL_BOX, dx),)
