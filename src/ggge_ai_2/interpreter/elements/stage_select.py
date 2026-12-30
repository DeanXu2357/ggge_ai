"""The parts of the hall.

The shape of a part comes first, then the text in it. A shape template holds only the edges that
stay the same between frames, so the pictures and the badges in a part do not change its score.
"""

from __future__ import annotations

from collections.abc import Iterator
from enum import StrEnum

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.notice import outline
from ggge_ai_2.screenmodel.contract import Rect

# On the labeled frames a shape gives 0.93 or more on its own page.
SHAPE_SCORE = 0.9


class NavTab(StrEnum):
    HOME = "home"
    ENHANCE = "enhance"
    DEVELOP = "develop"
    STAGE = "stage"
    BASE = "base"
    SUPPLY = "supply"
    MENU = "menu"


class SideButton(StrEnum):
    NOTICE = "notice"
    REWARD = "reward"
    MISSION = "mission"
    SHOP = "shop"


NAV_BAR_BOX: Rect = (158, 980, 2200, 1072)
NAV_TAB_EDGES = (158, 441, 721, 1005, 1352, 1635, 1918, 2200)
# The rows below the labels and the icons of the tabs.
NAV_TAB_ROWS = (1035, 1048)
NAV_TAB_SATURATION = 140
HALL_SIDE_BAR_BOX: Rect = (157, 370, 328, 915)
HALL_SIDE_EDGES = (370, 506, 640, 773, 915)
HALL_SORTIE_BOX: Rect = (1636, 705, 2182, 912)
HALL_SORTIE_TEXT_BOX: Rect = (1661, 682, 1859, 782)


def shape_box(image: np.ndarray, box: Rect, name: str) -> Rect | None:
    found = outline(image, box, f"shape_{name}")
    return found.box if found.score >= SHAPE_SCORE else None


def nav_tab(image: np.ndarray) -> NavTab | None:
    """Return the selected tab, which has a fuller blue than the others."""
    top, bottom = NAV_TAB_ROWS
    row = cv2.cvtColor(image[top:bottom], cv2.COLOR_BGR2HSV)[..., 1]
    full = [
        tab
        for tab, left, right in zip(NavTab, NAV_TAB_EDGES, NAV_TAB_EDGES[1:], strict=False)
        if row[:, left + 12 : right - 12].mean() >= NAV_TAB_SATURATION
    ]
    return full[0] if len(full) == 1 else None


def nav_buttons(image: np.ndarray) -> Iterator[tuple[NavTab, Rect]]:
    _, top, _, bottom = NAV_BAR_BOX
    for tab, left, right in zip(NavTab, NAV_TAB_EDGES, NAV_TAB_EDGES[1:], strict=False):
        found = shape_box(image, (left, top, right, bottom), f"nav_{tab.value}")
        if found is not None:
            yield tab, found


def side_buttons(image: np.ndarray) -> Iterator[tuple[SideButton, Rect]]:
    left, _, right, _ = HALL_SIDE_BAR_BOX
    for button, top, bottom in zip(SideButton, HALL_SIDE_EDGES, HALL_SIDE_EDGES[1:], strict=False):
        found = shape_box(image, (left, top, right, bottom), f"hall_side_{button.value}")
        if found is not None:
            yield button, found
