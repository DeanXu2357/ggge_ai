"""The parts of the pages from the hall to the sortie preparation.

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
from ggge_ai_2.unitdetailparser.glyphs import crop, ink_mask, read_glyphs, white_score

# On the labeled frames a shape gives 0.93 or more on its own page. The '出擊' button gives 0.89
# on the reward page of a skipped stage, which has a button of the same shape.
SHAPE_SCORE = 0.9
# The light of a button that works. A locked button has the same shape in about a third of it.
BUTTON_LIGHT = 240
MAX_GAIN = 3.0


class PageTitle(StrEnum):
    STAGES = "stages"
    MAIN_STAGES = "main_stages"
    SELECT_STAGE = "select_stage"
    SORTIE_PREP = "sortie_prep"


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


class Squad(StrEnum):
    SERIES = "series"
    FREE = "free"
    SQUAD_1 = "squad_1"


class UnitBlockState(StrEnum):
    FILLED = "filled"
    EMPTY = "empty"
    LOCKED = "locked"


class FormationButton(StrEnum):
    SWAP_POSITION = "swap_position"
    EQUIP_OP = "equip_op"
    EDIT_ALL = "edit_all"
    AUTO_EDIT = "auto_edit"


# The boxes, in pixels of the frames of the run 20261230-143541.
# The page of '關卡' has no back arrow, so its title starts more to the left.
TITLE_BOXES: Mapping[PageTitle, Rect] = {
    PageTitle.STAGES: (175, 18, 305, 89),
    PageTitle.MAIN_STAGES: (351, 18, 614, 88),
    PageTitle.SELECT_STAGE: (351, 18, 614, 89),
    PageTitle.SORTIE_PREP: (353, 18, 614, 89),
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
LOCKED_ENTRANCE_BOXES: Mapping[Entrance, Rect] = {
    Entrance.DOMINATION_BATTLE: (1646, 150, 2104, 494),
    Entrance.MASTER_LEAGUE: (1648, 497, 2100, 712),
}
# Other pictures give 0.8 or less.
ENTRANCE_PADLOCK_SCORE = 0.9
# The condition to unlock covers the end of '大師聯盟', so its locked template has two characters.
ENTRANCE_TEXT_BOXES: Mapping[Entrance, Rect] = {
    Entrance.MAIN_STAGE: (564, 835, 736, 888),
    Entrance.EVENT: (1169, 642, 1233, 677),
    Entrance.UPGRADE_STAGES: (1209, 864, 1389, 899),
    Entrance.ETERNAL_ROAD: (1675, 864, 1797, 899),
    Entrance.MASTER_LEAGUE: (1668, 640, 1790, 675),
    Entrance.DOMINATION_BATTLE: (1658, 450, 1751, 484),
}
SERIES_STRIP_BOX: Rect = (0, 95, 2340, 700)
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
# The selected squad has a blue box. The others have only their text above a row of marks.
SQUAD_AREA: Rect = (250, 370, 480, 800)
SQUAD_SELECTED_BOX: Rect = (253, 378, 477, 521)
SQUAD_MARKS_BOX: Rect = (285, 688, 418, 724)
# The top and the bottom of a squad button and the top of its text, from the top of the shape.
SQUAD_SELECTED_ROWS = (0, 143, 48)
SQUAD_MARKS_ROWS = (-60, 36, -41)
SQUAD_TEXT_SIZE = (135, 38)
UNIT_BLOCK_BOX: Rect = (548, 207, 857, 740)
UNIT_BLOCK_STEP = 315
UNIT_BLOCKS = 5
# The text '無法編制' on a slot that this stage does not allow, and the plus sign on an empty slot.
UNIT_SLOT_TEXT_BOXES: Mapping[UnitBlockState, Rect] = {
    UnitBlockState.LOCKED: (642, 454, 756, 484),
    UnitBlockState.EMPTY: (670, 424, 728, 483),
}
PILOT_BLOCK_BOX: Rect = (688, 581, 850, 738)
SUPPORT_PICTURE_BOX: Rect = (548, 806, 796, 934)
SUPPORT_INFO_BOX: Rect = (806, 794, 1625, 945)
# The text in the panel changes some edges. The three labeled supporters give 0.88 or more.
SUPPORT_INFO_SCORE = 0.82
FORMATION_BUTTON_BOX: Rect = (546, 972, 806, 1049)
FORMATION_BUTTON_STEP = 274
# The lightest pixel of the text gives 245 or more on a button that works and 93 or less on a
# locked one.
LOCKED_TEXT_LIGHT = 160
FORMATION_TEXT_BOXES: Mapping[FormationButton, Rect] = {
    FormationButton.SWAP_POSITION: (636, 992, 773, 1030),
    FormationButton.EQUIP_OP: (921, 991, 1044, 1030),
    FormationButton.EDIT_ALL: (1155, 992, 1292, 1030),
    FormationButton.AUTO_EDIT: (1430, 991, 1566, 1030),
}
SORTIE_BUTTON_BOX: Rect = (1713, 927, 2085, 1061)
# The text is higher when the button shows the AP cost below it.
SORTIE_TEXT_BOX: Rect = (1860, 952, 1931, 990)
SORTIE_TEXT_DROP = 20
SORTIE_COST_BOX: Rect = (1935, 992, 2000, 1032)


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


def locked_entrances(image: np.ndarray) -> Iterator[tuple[Entrance, Rect]]:
    """Return each entrance under a padlock. Its card is dark and has no outline to match."""
    for entrance, box in LOCKED_ENTRANCE_BOXES.items():
        left, top, right, bottom = box
        area = image[top:bottom, left:right].min(axis=2)
        found = cv2.matchTemplate(area, template("entrance_padlock"), cv2.TM_CCOEFF_NORMED)
        _, best, _, _ = cv2.minMaxLoc(found)
        name = f"text_entrance_lock_{entrance.value}"
        if best >= ENTRANCE_PADLOCK_SCORE and has_text(image, ENTRANCE_TEXT_BOXES[entrance], name):
            yield entrance, box


def entrances(image: np.ndarray) -> Iterator[tuple[Entrance | None, Rect]]:
    for name, (entrance, box) in ENTRANCE_BOXES.items():
        found = shape_box(image, box, name)
        if found is None:
            continue
        text = ENTRANCE_TEXT_BOXES[entrance]
        read = has_text(image, text, f"text_entrance_{entrance.value}")
        yield entrance if read else None, found


def button_box(image: np.ndarray, box: Rect, name: str) -> Rect | None:
    """Match the shape of a button in even light, so that a locked button keeps its edges.

    The edge detector has a fixed threshold, and the edges of a dim button lie below it.
    """
    left, top, right, bottom = box
    light = float(np.percentile(image[top:bottom, left:right].max(axis=2), 95))
    gain = min(max(BUTTON_LIGHT / max(light, 1.0), 1.0), MAX_GAIN)
    lit = image.copy()
    rows = slice(top, bottom)
    lit[rows] = cv2.convertScaleAbs(image[rows], alpha=gain)
    return shape_box(lit, box, name)


def page_button(image: np.ndarray) -> Rect | None:
    return button_box(image, PAGE_BUTTON_BOX, "page_button")


def page_button_text(image: np.ndarray) -> PageButton | None:
    return read_text(image, PAGE_BUTTON_TEXT_BOXES, "text_page_button")


def skip_button_text(image: np.ndarray) -> SkipButton | None:
    return read_text(image, SKIP_TEXT_BOXES, "text_skip_button")


def has_stage_nodes(image: np.ndarray) -> bool:
    """Tell whether the strip shows a stage node, at any scroll position."""
    return _strip_shows(image, STAGE_STRIP_BOX, STAGE_NODE_ROWS, "shape_stage_node")


def squads(image: np.ndarray) -> Iterator[tuple[Squad | None, Rect]]:
    left, top, right, bottom = SQUAD_AREA
    area = image[top:bottom, left:right]
    for name, box, (first, last, text_top) in (
        ("shape_squad_selected", SQUAD_SELECTED_BOX, SQUAD_SELECTED_ROWS),
        ("shape_squad_marks", SQUAD_MARKS_BOX, SQUAD_MARKS_ROWS),
    ):
        _, score, _, (_, y) = cv2.minMaxLoc(_shape_map(area, name))
        if score < SHAPE_SCORE:
            continue
        shape_top = top + y
        width, height = SQUAD_TEXT_SIZE
        text = (285, shape_top + text_top, 285 + width, shape_top + text_top + height)
        yield (
            read_text(image, dict.fromkeys(Squad, text), "text_squad"),
            (box[0], shape_top + first, box[2], shape_top + last),
        )


def unit_blocks(image: np.ndarray) -> Iterator[tuple[int, Rect]]:
    """Return each unit block of the layout. A block without a unit has another frame."""
    for index in range(UNIT_BLOCKS):
        box = _step(UNIT_BLOCK_BOX, index * UNIT_BLOCK_STEP)
        found = shape_box(image, box, "unit_block") or shape_box(image, box, "unit_block_locked")
        if found is not None:
            yield index + 1, found


def unit_block_state(image: np.ndarray, number: int) -> UnitBlockState | None:
    shift = (number - 1) * UNIT_BLOCK_STEP
    if shape_box(image, _step(UNIT_BLOCK_BOX, shift), "unit_block"):
        return UnitBlockState.FILLED
    for state, box in UNIT_SLOT_TEXT_BOXES.items():
        if has_text(image, _step(box, shift), f"text_unit_slot_{state.value}"):
            return state
    return None


def support_info(image: np.ndarray) -> Rect | None:
    found = outline(image, SUPPORT_INFO_BOX, "shape_support_info")
    return found.box if found.score >= SUPPORT_INFO_SCORE else None


def pilot_block(unit_block: Rect) -> Rect:
    """Return the box of the pilot picture, which has the same place in each unit block."""
    return _step(PILOT_BLOCK_BOX, unit_block[0] - UNIT_BLOCK_BOX[0])


def formation_buttons(image: np.ndarray) -> Iterator[tuple[FormationButton | None, Rect]]:
    for index, button in enumerate(FormationButton):
        shift = index * FORMATION_BUTTON_STEP
        found = button_box(image, _step(FORMATION_BUTTON_BOX, shift), "formation_button")
        if found is None:
            continue
        text = FORMATION_TEXT_BOXES[button]
        read = has_text(image, text, f"text_formation_{button.value}")
        yield button if read else None, found


def is_locked(image: np.ndarray, button: FormationButton | PageButton) -> bool:
    """Tell whether the text is dim, which means that the account cannot use the button yet."""
    boxes = {**FORMATION_TEXT_BOXES, **PAGE_BUTTON_TEXT_BOXES}
    left, top, right, bottom = boxes[button]
    return int(image[top:bottom, left:right].min(axis=2).max()) < LOCKED_TEXT_LIGHT


def has_sortie_text(image: np.ndarray) -> bool:
    left, top, right, bottom = SORTIE_TEXT_BOX
    lower = (left, top + SORTIE_TEXT_DROP, right, bottom + SORTIE_TEXT_DROP)
    return any(has_text(image, box, "text_sortie") for box in (SORTIE_TEXT_BOX, lower))


def sortie_cost(image: np.ndarray) -> int | None:
    """Return the AP cost on the sortie button, or None when the button shows no cost."""
    mask = ink_mask(white_score(crop(image, SORTIE_COST_BOX)))
    digits = None if mask is None else read_glyphs(mask, "weapon")
    text = "".join(digits or ())
    return int(text) if text.isdigit() else None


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


def _step(box: Rect, dx: int) -> Rect:
    left, top, right, bottom = box
    return (left + dx, top, right + dx, bottom)
