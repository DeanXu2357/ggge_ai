from __future__ import annotations

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.region import Region

TURN_BOX_REGION: Region = (0.072, 0.066, 0.14, 0.09)
# Safe-area insets shift left-edge HUD elements by ~33 px between landscape orientations
# on the test phone (run 20261125-154426).
TURN_BOX_SHIFT = 48
TURN_BOX_WHITE_SHARE = 0.5


def _turn_box_best(image: np.ndarray) -> tuple[float, int]:
    h, w = image.shape[:2]
    left, top, right, bottom = TURN_BOX_REGION
    y0, y1 = int(top * h), int(bottom * h)
    x0, x1 = int(left * w), int(right * w)
    tw = x1 - x0
    sx0, sx1 = max(0, x0 - TURN_BOX_SHIFT), min(w, x1 + TURN_BOX_SHIFT)
    hsv = cv2.cvtColor(image[y0:y1, sx0:sx1], cv2.COLOR_BGR2HSV)
    white = ((hsv[..., 2] > 200) & (hsv[..., 1] < 50)).astype(np.float32)
    prefix = np.concatenate(([0.0], np.cumsum(white.mean(axis=0))))
    shares = (prefix[tw:] - prefix[:-tw]) / tw
    offset = int(np.argmax(shares))
    return float(shares[offset]), sx0 + offset - x0


def turn_box_white_share(image: np.ndarray) -> float:
    return _turn_box_best(image)[0]


def turn_box_shift(image: np.ndarray) -> int | None:
    """Return the horizontal pixel shift of the TURN box from 'TURN_BOX_REGION', or None."""
    share, dx = _turn_box_best(image)
    return dx if share >= TURN_BOX_WHITE_SHARE else None


def has_turn_box(image: np.ndarray) -> bool:
    return turn_box_white_share(image) >= TURN_BOX_WHITE_SHARE
