from __future__ import annotations

import functools
from collections.abc import Callable

import cv2
import numpy as np

from ggge_ai_2.interpreter.contract import AutoMode
from ggge_ai_2.interpreter.elements.region import Region, crop, template
from ggge_ai_2.interpreter.elements.shape import SHAPE_DIRECTIONS, direction_edges, edge_near

AUTO_RECT: Region = (0.743, 0.016, 0.811, 0.081)
AUTO_SHAPE_MARGIN = 12
AUTO_SHAPE_SCORE = 0.85
# Directional-edge dilation can shift the shape match by 1 to 2 pixels.
AUTO_INTERIOR_REFINE = 2
AUTO_INTERIOR_IOU = 0.8
AUTO_BG_STD_MAX = 35.0
AUTO_THRESHOLD = 0.2
AUTO_RED_THRESHOLD = 0.4
# The pill of the manual mode is translucent, so a bright map makes its background uneven. On
# the labeled frames, the manual mode has no blue and no red, a lit key has a share of at least
# 0.26, and the blue tap effect of rec20261014-504 has 0.39.
AUTO_NO_COLOR = 0.05
# A bright part of the map behind the pill moves the Otsu threshold under its brightness. The
# letters of the manual mode are at least 243, and the brightest map behind the pill is 138
# (labeled frames and run 20261224-031623).
MANUAL_LETTERS = 165
# Pill interior inside AUTO_RECT (70x159), excluding the outer rim and corners.
PILL_CENTER = (79.5, 36.0)
PILL_HALF_STRAIGHT = 46.0
PILL_RADIUS = 25.0
# Dilate the letter mask by 2 pixels per side so anti-aliased edges stay out of background stats.
BG_DILATE_SIZE = 5


@functools.cache
def _pill_mask(height: int, width: int) -> np.ndarray:
    yy, xx = np.mgrid[:height, :width]
    cx, cy = PILL_CENTER
    dx = np.maximum(0.0, np.abs(xx - cx) - PILL_HALF_STRAIGHT)
    return np.asarray((dx * dx + (yy - cy) ** 2) <= PILL_RADIUS * PILL_RADIUS, dtype=bool)


@functools.cache
def _interior_template() -> np.ndarray:
    return np.asarray(template("auto_key_interior") > 0, dtype=bool)


@functools.cache
def _background_mask() -> np.ndarray:
    letters = _interior_template()
    pill = _pill_mask(*letters.shape[:2])
    kernel = np.ones((BG_DILATE_SIZE, BG_DILATE_SIZE), np.uint8)
    dilated = cv2.dilate(letters.astype(np.uint8), kernel) > 0
    return np.asarray(pill & ~dilated, dtype=bool)


def _white_interior(gray: np.ndarray, pill: np.ndarray) -> np.ndarray:
    return np.asarray((gray > MANUAL_LETTERS) & pill, dtype=bool)


def _otsu_interior(gray: np.ndarray, pill: np.ndarray) -> np.ndarray:
    threshold, _ = cv2.threshold(
        gray[pill].reshape(-1, 1), 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )
    return np.asarray((gray > threshold) & pill, dtype=bool)


def auto_interior_mask(image: np.ndarray) -> np.ndarray:
    gray = cv2.cvtColor(crop(image, AUTO_RECT), cv2.COLOR_BGR2GRAY)
    return _otsu_interior(gray, _pill_mask(*gray.shape[:2]))


def _locate_shape(image: np.ndarray) -> tuple[float, tuple[int, int], np.ndarray]:
    padded = crop(image, AUTO_RECT, AUTO_SHAPE_MARGIN)
    shape = template("auto_key_shape")
    nonzero = int(np.count_nonzero(shape))
    if nonzero == 0:
        return 0.0, (0, 0), padded
    labels = direction_edges(padded)
    hits: np.ndarray | None = None
    for direction in range(1, SHAPE_DIRECTIONS + 1):
        edges = (shape == direction).astype(np.float32)
        if not edges.any():
            continue
        near = edge_near(labels, direction).astype(np.float32)
        found = cv2.matchTemplate(near, edges, cv2.TM_CCORR)
        hits = found if hits is None else hits + found
    if hits is None:
        return 0.0, (0, 0), padded
    _, best, _, loc = cv2.minMaxLoc(hits)
    return float(best / nonzero), (int(loc[0]), int(loc[1])), padded


def _align_interior(
    padded: np.ndarray,
    loc: tuple[int, int],
    interior: Callable[[np.ndarray, np.ndarray], np.ndarray] = _otsu_interior,
) -> tuple[float, np.ndarray]:
    letters = _interior_template()
    height, width = letters.shape[:2]
    pill = _pill_mask(height, width)
    gray_pad = cv2.cvtColor(padded, cv2.COLOR_BGR2GRAY)
    pad_h, pad_w = gray_pad.shape[:2]
    lx, ly = loc
    best_iou = 0.0
    best_y = min(max(0, ly), max(0, pad_h - height))
    best_x = min(max(0, lx), max(0, pad_w - width))
    for dy in range(-AUTO_INTERIOR_REFINE, AUTO_INTERIOR_REFINE + 1):
        for dx in range(-AUTO_INTERIOR_REFINE, AUTO_INTERIOR_REFINE + 1):
            ny, nx = ly + dy, lx + dx
            if ny < 0 or nx < 0 or ny + height > pad_h or nx + width > pad_w:
                continue
            bw = interior(gray_pad[ny : ny + height, nx : nx + width], pill)
            union = int(np.count_nonzero(bw | letters))
            iou = float(np.count_nonzero(bw & letters) / union) if union else 0.0
            if iou > best_iou:
                best_iou = iou
                best_x, best_y = nx, ny
    return best_iou, padded[best_y : best_y + height, best_x : best_x + width]


def _bg_color_std(aligned: np.ndarray) -> float:
    return float(aligned.astype(np.float32)[_background_mask()].std(axis=0).max())


def _pill_hsv(aligned: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    pill = _pill_mask(*aligned.shape[:2])
    hsv = cv2.cvtColor(aligned, cv2.COLOR_BGR2HSV)
    return hsv[..., 0][pill], hsv[..., 1][pill], hsv[..., 2][pill]


def _blue_fraction(aligned: np.ndarray) -> float:
    hue, sat, val = _pill_hsv(aligned)
    blue = (hue >= 90) & (hue <= 115) & (sat > 120) & (val > 150)
    return float(blue.mean())


def _red_fraction(aligned: np.ndarray) -> float:
    hue, sat, val = _pill_hsv(aligned)
    red = ((hue <= 10) | (hue >= 160)) & (sat > 100) & (val > 120)
    return float(red.mean())


def auto_shape_score(image: np.ndarray) -> float:
    return _locate_shape(image)[0]


def has_auto_key(image: np.ndarray) -> bool:
    return auto_shape_score(image) >= AUTO_SHAPE_SCORE


def auto_interior_iou(image: np.ndarray) -> float:
    _, loc, padded = _locate_shape(image)
    iou, _ = _align_interior(padded, loc)
    return iou


def auto_bg_color_std(image: np.ndarray) -> float:
    _, loc, padded = _locate_shape(image)
    _, aligned = _align_interior(padded, loc)
    return _bg_color_std(aligned)


def auto_blue_fraction(image: np.ndarray) -> float:
    _, loc, padded = _locate_shape(image)
    _, aligned = _align_interior(padded, loc)
    return _blue_fraction(aligned)


def auto_red_fraction(image: np.ndarray) -> float:
    _, loc, padded = _locate_shape(image)
    _, aligned = _align_interior(padded, loc)
    return _red_fraction(aligned)


def _manual_over_bright_map(padded: np.ndarray, loc: tuple[int, int]) -> AutoMode | None:
    iou, aligned = _align_interior(padded, loc, _white_interior)
    if iou < AUTO_INTERIOR_IOU:
        return None
    if max(_blue_fraction(aligned), _red_fraction(aligned)) > AUTO_NO_COLOR:
        return None
    return AutoMode.MANUAL


def detect_auto_key(image: np.ndarray) -> tuple[bool, AutoMode | None]:
    score, loc, padded = _locate_shape(image)
    if score < AUTO_SHAPE_SCORE:
        return False, None
    iou, aligned = _align_interior(padded, loc)
    if iou < AUTO_INTERIOR_IOU:
        return True, _manual_over_bright_map(padded, loc)
    blue, red = _blue_fraction(aligned), _red_fraction(aligned)
    if _bg_color_std(aligned) > AUTO_BG_STD_MAX and max(blue, red) > AUTO_NO_COLOR:
        return True, None
    if blue >= AUTO_THRESHOLD:
        return True, AutoMode.FULL
    if red >= AUTO_RED_THRESHOLD:
        return True, AutoMode.SEMI
    return True, AutoMode.MANUAL


def auto_mode(image: np.ndarray) -> AutoMode | None:
    return detect_auto_key(image)[1]
