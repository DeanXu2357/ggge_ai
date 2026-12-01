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
MECH_PANEL_REGION: Region = (0.1303, 0.1204, 0.5718, 0.5741)
BLOCK_REGIONS: dict[str, Region] = {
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
# The mech panel is a rectangle on a flat background: left, top, right and bottom in pixels.
# The decoration on and below its outline is not a part of the check. The bottom strips lost
# their weak edges on a slightly brighter background (run 20261201-123714, frame 943).
MECH_PANEL_SIDES = (314, 140, 1330, 600)
# A side point counts when a color channel changes by PANEL_STEP between the pixels that lie
# PANEL_REACH before and after it. The check skips PANEL_CORNER pixels at each corner.
PANEL_STEP = 3
PANEL_REACH = 3
PANEL_CORNER = 12
# A frame full of detail has a color change on every side. A point of the left or right side
# counts only when PANEL_FLAT_WIDTH pixels outside it, PANEL_FLAT_GAP away, have almost one
# color.
PANEL_FLAT_GAP = 5
PANEL_FLAT_WIDTH = 6
PANEL_FLAT = 2
# The lowest score of the summary frames is 0.87: the mech art crosses the top side. The
# highest score of the other labeled frames is 0.40.
PANEL_SCORE = 0.7
TITLE_MARGIN = (48, 8)
TITLE_SCORE = 0.8
TAB_BLUE = 0.5
SELECT_BLUE = 0.3


def unit_detail_shape_score(image: np.ndarray, name: str) -> float:
    return shape_score(image, SHAPE_REGIONS[name], f"unit_detail_{name}", SHAPE_MARGIN)


def has_unit_detail_shape(image: np.ndarray, name: str) -> bool:
    return unit_detail_shape_score(image, name) >= SHAPE_SCORE


def mech_panel_score(image: np.ndarray) -> float:
    """Return the share of the weakest side of the panel, at the best shift of all four sides."""
    left, top, right, bottom = MECH_PANEL_SIDES
    margin_x, margin_y = SHAPE_MARGIN
    # The blur changes the outermost pixel of the crop, so the crop has one more pixel.
    pad_x = margin_x + PANEL_FLAT_GAP + PANEL_FLAT_WIDTH + 1
    pad_y = margin_y + PANEL_REACH + 1
    view = cv2.GaussianBlur(
        image[top - pad_y : bottom + pad_y + 1, left - pad_x : right + pad_x + 1], (3, 3), 0
    )
    reach = PANEL_REACH
    vertical = np.zeros(view.shape[:2], bool)
    vertical[:, reach:-reach] = _color_step(view[:, 2 * reach :], view[:, : -2 * reach])
    horizontal = np.zeros(view.shape[:2], bool)
    horizontal[reach:-reach] = _color_step(view[2 * reach :], view[: -2 * reach])

    # 'flat' is True at the first of PANEL_FLAT_WIDTH pixels with almost one color.
    window = np.ones((1, PANEL_FLAT_WIDTH), np.uint8)
    spread = cv2.subtract(
        cv2.dilate(view, window, anchor=(0, 0)), cv2.erode(view, window, anchor=(0, 0))
    )
    flat = spread.max(axis=2) <= PANEL_FLAT
    outside = PANEL_FLAT_GAP + PANEL_FLAT_WIDTH - 1
    left_side = np.zeros_like(vertical)
    left_side[:, outside:] = vertical[:, outside:] & flat[:, :-outside]
    right_side = np.zeros_like(vertical)
    right_side[:, :-PANEL_FLAT_GAP] = vertical[:, :-PANEL_FLAT_GAP] & flat[:, PANEL_FLAT_GAP:]

    x0, x1 = pad_x, pad_x + right - left
    y0, y1 = pad_y, pad_y + bottom - top
    rows = (y0 + PANEL_CORNER, y1 - PANEL_CORNER)
    columns = (x0 + PANEL_CORNER, x1 - PANEL_CORNER)
    # Each side gives one value for each shift: rows are vertical shifts, columns horizontal.
    weakest = np.minimum.reduce(
        [
            _side_shares(left_side.T, x0, rows, margin_x, margin_y).T,
            _side_shares(right_side.T, x1, rows, margin_x, margin_y).T,
            _side_shares(horizontal, y0, columns, margin_y, margin_x),
            _side_shares(horizontal, y1, columns, margin_y, margin_x),
        ]
    )
    return float(weakest.max())


def has_mech_panel(image: np.ndarray) -> bool:
    return mech_panel_score(image) >= PANEL_SCORE


def _color_step(after: np.ndarray, before: np.ndarray) -> np.ndarray:
    return cv2.absdiff(after, before).max(axis=2) >= PANEL_STEP


def _side_shares(
    hits: np.ndarray, line: int, span: tuple[int, int], across: int, along: int
) -> np.ndarray:
    """Return the share of hits on a side along the rows of 'hits', for each shift of the side."""
    start, end = span
    lines = hits[line - across : line + across + 1].astype(np.int32)
    sums = np.pad(np.cumsum(lines, axis=1), ((0, 0), (1, 0)))
    shifts = np.arange(-along, along + 1)
    return (sums[:, end + shifts] - sums[:, start + shifts]) / (end - start)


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
