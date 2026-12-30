"""The parts of the battle menu, the game title and the download progress screen."""

from __future__ import annotations

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.region import template
from ggge_ai_2.interpreter.elements.weapon_info import search
from ggge_ai_2.screenmodel.contract import Rect

SESSION_SCORE = 0.8
# The box of each text, in pixels of the key frames of the run 20261230-131219.
BATTLE_MENU_TITLE_BOX: Rect = (1095, 70, 1266, 116)
BATTLE_MENU_GIVE_UP_BOX: Rect = (417, 826, 536, 872)
BATTLE_MENU_RETRY_BOX: Rect = (693, 826, 812, 872)
GAME_TITLE_MENU_BOX: Rect = (253, 40, 331, 82)
GAME_TITLE_DATA_SYNC_BOX: Rect = (492, 40, 636, 82)
# The dots after 'Downloading' move, so the box ends before them.
DOWNLOAD_LABEL_BOX: Rect = (629, 914, 850, 964)
DOWNLOAD_NOTE_BOX: Rect = (675, 1012, 1657, 1052)
# The art behind the text changes and can be white, which lowers the score. In that run the
# lowest scores on the download screen were 0.46 and 0.68. No labeled frame of another screen
# gave more than 0.16 and 0.10.
DOWNLOAD_LABEL_SCORE = 0.3
DOWNLOAD_NOTE_SCORE = 0.4


def white_text(image: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    return ((hsv[..., 2] > 225) & (hsv[..., 1] < 30)).astype(np.float32)


def white_text_score(image: np.ndarray, box: Rect, name: str) -> float:
    left, top, right, bottom = search(box)
    ink = (template(name) > 0).astype(np.float32)
    found = cv2.matchTemplate(white_text(image[top:bottom, left:right]), ink, cv2.TM_CCOEFF_NORMED)
    _, best, _, _ = cv2.minMaxLoc(found)
    return float(best)


def has_download_label(image: np.ndarray) -> bool:
    return white_text_score(image, DOWNLOAD_LABEL_BOX, "download_label") >= DOWNLOAD_LABEL_SCORE


def has_download_note(image: np.ndarray) -> bool:
    return white_text_score(image, DOWNLOAD_NOTE_BOX, "download_note") >= DOWNLOAD_NOTE_SCORE
