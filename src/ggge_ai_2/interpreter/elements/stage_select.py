"""The parts of the hall and the stage pages.

The shape of a part comes first, then the text in it. A shape template holds only the edges that
stay the same between frames, so the pictures and the badges in a part do not change its score.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from enum import StrEnum

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.notice import outline
from ggge_ai_2.interpreter.elements.region import template
from ggge_ai_2.interpreter.elements.shape import SHAPE_DIRECTIONS, direction_edges, edge_near
from ggge_ai_2.interpreter.elements.text import has_text, read_text
from ggge_ai_2.screenmodel.contract import Rect

# On the labeled frames a shape gives 0.93 or more on its own page.
SHAPE_SCORE = 0.9


class PageTitle(StrEnum):
    STAGES = "stages"
    MAIN_STAGES = "main_stages"
    SELECT_STAGE = "select_stage"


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


class PageButton(StrEnum):
    SELECT = "select"
    SORTIE_PREPARE = "sortie_prepare"


class SkipButton(StrEnum):
    SKIP = "skip"
    LIMIT_REACHED = "limit_reached"


class Entrance(StrEnum):
    MAIN_STAGE = "main_stage"
    EVENT = "event"
    UPGRADE_STAGES = "upgrade_stages"
    ETERNAL_ROAD = "eternal_road"
    MASTER_LEAGUE = "master_league"
    DOMINATION_BATTLE = "domination_battle"


# The boxes, in pixels of the frames of the run 20261230-143541.
# The page of '關卡' has no back arrow, so its title starts more to the left.
TITLE_BOXES: Mapping[PageTitle, Rect] = {
    PageTitle.STAGES: (175, 18, 305, 89),
    PageTitle.MAIN_STAGES: (351, 18, 614, 88),
    PageTitle.SELECT_STAGE: (351, 18, 614, 89),
}
NAV_BAR_BOX: Rect = (158, 980, 2200, 1072)
NAV_TAB_EDGES = (158, 441, 721, 1005, 1352, 1635, 1918, 2200)
# The rows below the labels and the icons of the tabs.
NAV_TAB_ROWS = (1035, 1048)
NAV_TAB_SATURATION = 140
HALL_SIDE_BAR_BOX: Rect = (157, 370, 328, 915)
HALL_SIDE_EDGES = (370, 506, 640, 773, 915)
HALL_SORTIE_BOX: Rect = (1636, 705, 2182, 912)
HALL_SORTIE_TEXT_BOX: Rect = (1661, 682, 1859, 782)
# '大師聯盟' is lower while '壓制戰' is above it, and taller in a season without '壓制戰'.
ENTRANCE_BOXES: Mapping[str, tuple[Entrance, Rect]] = {
    "entrance_main_stage": (Entrance.MAIN_STAGE, (356, 720, 1106, 884)),
    "entrance_event": (Entrance.EVENT, (1150, 150, 1650, 712)),
    "entrance_upgrade_stages": (Entrance.UPGRADE_STAGES, (1164, 722, 1640, 952)),
    "entrance_eternal_road": (Entrance.ETERNAL_ROAD, (1655, 722, 2100, 952)),
    "entrance_master_league": (Entrance.MASTER_LEAGUE, (1648, 497, 2100, 712)),
    "entrance_master_league_tall": (Entrance.MASTER_LEAGUE, (1640, 165, 2106, 712)),
    "entrance_domination_battle": (Entrance.DOMINATION_BATTLE, (1646, 150, 2104, 494)),
}
ENTRANCE_TEXT_BOXES: Mapping[Entrance, Rect] = {
    Entrance.MAIN_STAGE: (564, 835, 736, 888),
    Entrance.EVENT: (1169, 642, 1233, 677),
    Entrance.UPGRADE_STAGES: (1209, 864, 1389, 899),
    Entrance.ETERNAL_ROAD: (1675, 864, 1797, 899),
    Entrance.MASTER_LEAGUE: (1668, 640, 1790, 675),
    Entrance.DOMINATION_BATTLE: (1658, 450, 1751, 484),
}
SERIES_STRIP_BOX: Rect = (0, 95, 2340, 700)
# The rows of the 'COMPLETE' tag. It is the only shape that all the tiles of the series share.
SERIES_TAG_ROWS = (420, 470)
CHALLENGE_BOX: Rect = (182, 837, 403, 882)
HISTORY_STAGE_BOX: Rect = (543, 894, 665, 929)
ROADMAP_BOX: Rect = (1552, 895, 1722, 934)
PAGE_BUTTON_BOX: Rect = (1804, 831, 2170, 954)
PAGE_BUTTON_TEXT_BOXES: Mapping[PageButton, Rect] = {
    PageButton.SELECT: (1948, 872, 2020, 912),
    PageButton.SORTIE_PREPARE: (1917, 874, 2055, 912),
}
STAGE_STRIP_BOX: Rect = (0, 600, 1325, 960)
STAGE_NODE_ROWS = (760, 850)
STAGE_INFO_BOX: Rect = (1350, 150, 2168, 792)
SKIP_BUTTON_BOX: Rect = (1856, 671, 2109, 748)
SKIP_TEXT_BOXES: Mapping[SkipButton, Rect] = {
    SkipButton.SKIP: (1948, 691, 2019, 729),
    SkipButton.LIMIT_REACHED: (1915, 691, 2052, 729),
}


def shape_box(image: np.ndarray, box: Rect, name: str) -> Rect | None:
    found = outline(image, box, f"shape_{name}")
    return found.box if found.score >= SHAPE_SCORE else None


def page_title(image: np.ndarray) -> tuple[PageTitle, Rect] | None:
    title = read_text(image, TITLE_BOXES, "page_title")
    return None if title is None else (title, TITLE_BOXES[title])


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


def entrances(image: np.ndarray) -> Iterator[tuple[Entrance | None, Rect]]:
    for name, (entrance, box) in ENTRANCE_BOXES.items():
        found = shape_box(image, box, name)
        if found is None:
            continue
        text = ENTRANCE_TEXT_BOXES[entrance]
        read = has_text(image, text, f"text_entrance_{entrance.value}")
        yield entrance if read else None, found


def page_button_text(image: np.ndarray) -> PageButton | None:
    return read_text(image, PAGE_BUTTON_TEXT_BOXES, "text_page_button")


def skip_button_text(image: np.ndarray) -> SkipButton | None:
    return read_text(image, SKIP_TEXT_BOXES, "text_skip_button")


def has_stage_nodes(image: np.ndarray) -> bool:
    """Tell whether the strip shows a stage node, at any scroll position."""
    return _strip_shows(image, STAGE_STRIP_BOX, STAGE_NODE_ROWS, "shape_stage_node")


def has_series_tags(image: np.ndarray) -> bool:
    """Tell whether the strip shows a completed series, at any scroll position."""
    return _strip_shows(image, SERIES_STRIP_BOX, SERIES_TAG_ROWS, "shape_series_tag")


def _strip_shows(image: np.ndarray, strip: Rect, rows: tuple[int, int], name: str) -> bool:
    left, _, right, _ = strip
    top, bottom = rows
    return float(_shape_map(image[top:bottom, left:right], name).max()) >= SHAPE_SCORE


def _shape_map(image: np.ndarray, name: str) -> np.ndarray:
    """Return the share of the template edges that fit, for each place of the template."""
    labels = direction_edges(image)
    shape = template(name)
    hits = np.zeros(np.subtract(labels.shape, shape.shape) + 1, np.float32)
    for direction in range(1, SHAPE_DIRECTIONS + 1):
        edges = (shape == direction).astype(np.float32)
        near = edge_near(labels, direction).astype(np.float32)
        hits += cv2.matchTemplate(near, edges, cv2.TM_CCORR)
    return hits / np.count_nonzero(shape)
