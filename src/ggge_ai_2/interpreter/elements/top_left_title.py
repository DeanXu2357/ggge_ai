from __future__ import annotations

from enum import StrEnum

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.region import Region, crop, template

TITLE_REGION: Region = (0.035, 0.012, 0.20, 0.068)
# Safe-area insets shift left-edge HUD elements by ~33 px between landscape orientations
# on the test phone (run 20261125-154426).
TITLE_SHIFT = 48
TITLE_MIN_IOU = 0.5


class TopLeftTitle(StrEnum):
    PLAYER_PHASE = "player_phase"
    UNIT_MOVE = "unit_move"
    SELECT_WEAPON = "select_weapon"
    BATTLE_PREP_ATTACK = "battle_prep_attack"
    BATTLE_PREP_RESPONSE = "battle_prep_response"
    ENEMY_PHASE = "enemy_phase"
    SKILL = "skill"


def title_mask(image: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(crop(image, TITLE_REGION), cv2.COLOR_BGR2HSV)
    return (hsv[..., 2] > 225) & (hsv[..., 1] < 30)


def _title_matches(image: np.ndarray) -> dict[TopLeftTitle, tuple[float, int]]:
    h, w = image.shape[:2]
    left, top, right, bottom = TITLE_REGION
    y0, y1 = int(top * h), int(bottom * h)
    x0, x1 = int(left * w), int(right * w)
    tw = x1 - x0
    sx0, sx1 = max(0, x0 - TITLE_SHIFT), min(w, x1 + TITLE_SHIFT)
    hsv = cv2.cvtColor(image[y0:y1, sx0:sx1], cv2.COLOR_BGR2HSV)
    mask = ((hsv[..., 2] > 225) & (hsv[..., 1] < 30)).astype(np.float32)
    prefix = np.concatenate(([0.0], np.cumsum(mask.sum(axis=0))))
    window_sums = prefix[tw:] - prefix[:-tw]
    found: dict[TopLeftTitle, tuple[float, int]] = {}
    for title in TopLeftTitle:
        tpl = (template(f"title_{title.value}") > 0).astype(np.float32)
        inter = cv2.matchTemplate(mask, tpl, cv2.TM_CCORR)[0]
        union = window_sums + float(tpl.sum()) - inter
        scores = np.where(union > 0, inter / union, 0.0)
        offset = int(np.argmax(scores))
        found[title] = (float(scores[offset]), sx0 + offset - x0)
    return found


def title_ious(image: np.ndarray) -> dict[TopLeftTitle, float]:
    return {title: score for title, (score, _) in _title_matches(image).items()}


def top_left_title_match(image: np.ndarray) -> tuple[TopLeftTitle, int] | None:
    """Return the matched title and its horizontal pixel shift from 'TITLE_REGION', or None."""
    matches = _title_matches(image)
    best = max(matches, key=lambda title: matches[title][0])
    score, dx = matches[best]
    return (best, dx) if score > TITLE_MIN_IOU else None


def top_left_title(image: np.ndarray) -> TopLeftTitle | None:
    found = top_left_title_match(image)
    return None if found is None else found[0]
