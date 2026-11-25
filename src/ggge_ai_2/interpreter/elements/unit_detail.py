from __future__ import annotations

from enum import StrEnum

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.region import Region, crop, match
from ggge_ai_2.interpreter.elements.shape import shape_score

WIDTH, HEIGHT = 2340, 1080


def _pixels(left: int, top: int, right: int, bottom: int) -> Region:
    return left / WIDTH, top / HEIGHT, right / WIDTH, bottom / HEIGHT


class UnitDetailTab(StrEnum):
    STATE = "state"
    ACTION = "action"
    ABILITY = "ability"
    ABSENT = "absent"


class UnitDetailBottom(StrEnum):
    CLOSE = "close"
    ROSTER = "roster"
    ABSENT = "absent"


BUTTON_REGIONS: dict[str, Region] = {
    "detail_button": (0.7701, 0.0602, 0.8902, 0.1231),
    "close_button": (0.4256, 0.8444, 0.5833, 0.9852),
}
TITLE_REGION: Region = (0.4444, 0.0611, 0.5684, 0.113)
BLOCK_REGIONS: dict[str, Region] = {
    "mech_panel": (0.1303, 0.1204, 0.5718, 0.5741),
    "pilot_panel": (0.5782, 0.1204, 0.8769, 0.5741),
    "box_weapons": (0.1338, 0.7037, 0.3303, 0.8278),
    "box_abilities": (0.3316, 0.7037, 0.4611, 0.8278),
    "box_parts": (0.462, 0.7037, 0.5697, 0.8278),
    "box_pilot_skills": (0.5808, 0.7037, 0.7432, 0.8278),
    "box_pilot_abilities": (0.7444, 0.7037, 0.8752, 0.8278),
}
# Each outline region of the three tabs holds the outline and 10 px around it.
CARD_REGIONS: dict[str, Region] = {
    "mech_card": _pixels(308, 212, 488, 555),
    "pilot_card": _pixels(308, 565, 488, 905),
}
TAB_BAR_REGION: Region = _pixels(758, 130, 2058, 232)
TAB_LABEL_REGIONS: dict[UnitDetailTab, Region] = {
    UnitDetailTab.STATE: _pixels(905, 148, 1060, 202),
    UnitDetailTab.ACTION: _pixels(1315, 148, 1500, 202),
    UnitDetailTab.ABILITY: _pixels(1748, 148, 1918, 202),
}
TAB_CELL_REGIONS: dict[UnitDetailTab, Region] = {
    UnitDetailTab.STATE: _pixels(774, 146, 1189, 203),
    UnitDetailTab.ACTION: _pixels(1200, 146, 1615, 203),
    UnitDetailTab.ABILITY: _pixels(1626, 146, 2041, 203),
}
# A unit opened from the roster has the close button at the left and a blue select button at
# the right. The select button goes back to the map and selects the unit.
ROSTER_REGIONS: dict[str, Region] = {
    "roster_close": _pixels(805, 925, 1180, 1065),
    "roster_select": _pixels(1180, 925, 1555, 1065),
}
SELECT_FILL_REGION: Region = _pixels(1250, 950, 1490, 1040)
BOTTOM_REGION: Region = _pixels(805, 912, 1555, 1065)
SHAPE_REGIONS: dict[str, Region] = {
    **BUTTON_REGIONS,
    **BLOCK_REGIONS,
    **CARD_REGIONS,
    **ROSTER_REGIONS,
    "tab_bar": TAB_BAR_REGION,
    **{f"tab_{tab}": region for tab, region in TAB_LABEL_REGIONS.items()},
}
# Display cutout insets shift centered modals horizontally between landscape orientations.
SHAPE_MARGIN = (48, 8)
SHAPE_SCORE = 0.85
TITLE_MARGIN = (48, 8)
TITLE_SCORE = 0.8
TAB_BLUE = 0.5
SELECT_BLUE = 0.3


def unit_detail_shape_score(image: np.ndarray, name: str) -> float:
    return shape_score(image, SHAPE_REGIONS[name], f"unit_detail_{name}", SHAPE_MARGIN)


def has_unit_detail_shape(image: np.ndarray, name: str) -> bool:
    return unit_detail_shape_score(image, name) >= SHAPE_SCORE


def has_unit_detail_title(image: np.ndarray) -> bool:
    return match(image, TITLE_REGION, "unit_detail_title", TITLE_MARGIN) >= TITLE_SCORE


def blue_share(image: np.ndarray, region: Region) -> float:
    hsv = cv2.cvtColor(crop(image, region), cv2.COLOR_BGR2HSV)
    hue, saturation, brightness = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    return float(((hue > 100) & (hue < 125) & (saturation > 150) & (brightness > 150)).mean())


def unit_detail_tab(image: np.ndarray) -> UnitDetailTab:
    shapes = ["tab_bar", *(f"tab_{tab}" for tab in TAB_LABEL_REGIONS)]
    if not all(has_unit_detail_shape(image, name) for name in shapes):
        return UnitDetailTab.ABSENT
    blue = [
        tab for tab, region in TAB_CELL_REGIONS.items() if blue_share(image, region) >= TAB_BLUE
    ]
    return blue[0] if len(blue) == 1 else UnitDetailTab.ABSENT


def unit_detail_bottom(image: np.ndarray) -> UnitDetailBottom:
    if (
        has_unit_detail_shape(image, "roster_close")
        and has_unit_detail_shape(image, "roster_select")
        and blue_share(image, SELECT_FILL_REGION) >= SELECT_BLUE
    ):
        return UnitDetailBottom.ROSTER
    if has_unit_detail_shape(image, "close_button"):
        return UnitDetailBottom.CLOSE
    return UnitDetailBottom.ABSENT
