from __future__ import annotations

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.contract import (
    CombinationHeader,
    CombinationInfo,
    CombinationSection,
    CombinationSeries,
    CombinationTag,
    ModifierEffects,
    ModifierEffectState,
    TextImage,
)
from ggge_ai_2.unitdetailparser.glyphs import similarity, templates
from ggge_ai_2.unitdetailparser.weapon_info import shows_none
from ggge_ai_2.unitdetailparser.weapon_list import (
    BLUE_LEAD,
    HEADER_BAR_X,
    HEADER_BOX,
    LIST_BOTTOM,
    LIST_TOP,
    PANEL,
    VIEW_COLUMNS,
    runs,
)

# The bar of '修正效果' has no icon next to it and is shorter than the other bars: 21 to 25
# rows on the draft frames.
BAR_ROWS = 18
# The bar is wider on a JPG recording frame than on a PNG screenshot. The PNG bar ends left
# of 'HEADER_BAR_X', so one column of this band is enough.
BAR_COLUMNS = (-4, 3)
BAR_BLUE = 150
SEARCH = 4
# The mech header and the pilot header of one word differ only in the icon, and one scores
# up to 0.81 on the template of the other. The right template scores at least 0.97.
HEADER_SCORE = 0.9
# The left edge of each tag. The other places of a tag are offsets from its left edge or from
# its top row.
TAG_COLUMNS = (790, 1210, 1628)
TAG_LABEL = (35, 94)
TAG_ROWS = 34
TAG_LABEL_SATURATION = 60
TAG_LABEL_SHARE = 0.3
TAG_PATCH = (20, 110)
TAG_PATCH_ROWS = 8
# A whole tag scores at least 0.91. A tag that a tap effect covers scores at most 0.60.
TAG_SCORE = 0.8
TAG_TEXT = (96, 398)
# The shares of the whole text box, because a long text covers most of the box. A green tag
# has at least 0.77 green. The other tags have no green and at least 0.22 of the plain color.
TAG_INSET = 6
TAG_GREEN_SHARE = 0.4
TAG_NO_GREEN_SHARE = 0.05
TAG_PLAIN = (235, 227, 220)
TAG_PLAIN_TOLERANCE = 24
TAG_PLAIN_SHARE = 0.15
# The up arrow stands on the top edge of the tag, near its right end. It has 170 to 185 green
# pixels on the draft frames, and a tag without the mark has none.
ARROW = (360, 402)
ARROW_ROWS = (-14, -1)
ARROW_PIXELS = 80
# The series cards. The draft frames show only the first two columns. That the other two
# have the same distance is a hypothesis.
SERIES_LEFT = 787
SERIES_WIDTH = 260
SERIES_PITCH = 276
SERIES_COLUMNS = 4
# A whole card has 157 to 159 rows. A card that the list edge cuts has fewer.
SERIES_ROWS = (150, 168)
SERIES_EDGE = (3, 9)
SERIES_EDGE_SHARE = 0.8
# The panel color between two cards. A wide row, such as a mech property, has none.
SERIES_GAP = (4, 12)
SERIES_GAP_SHARE = 0.8
PANEL_DISTANCE = 30
# The section of '修正效果' is from under its header to above the header of the mech tags.
MODIFIER_ROWS = (30, -6)
MODIFIER_COLUMNS = (783, 2035)
NONE_COLUMNS = (817, 1997)
# The effect icons of the one draft frame with effects have 78 rows in this band. The 'i'
# button stands right of the band.
ICON_BAND = (783, 1950)
ICON_SHARE = 0.02
ICON_ROWS = 50
GREEN_HUE = (40, 85)
GREEN_SATURATION = 90


def read_combination_info(image: np.ndarray, dx: int = 0) -> CombinationInfo:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    view = gray[LIST_TOP:LIST_BOTTOM, VIEW_COLUMNS[0] + dx : VIEW_COLUMNS[1] + dx]
    headers = _headers(image, gray, dx)
    return CombinationInfo(
        headers,
        _tags(image, gray, dx),
        _series(image, dx),
        _modifier_effects(image, headers, dx),
        np.ascontiguousarray(view),
    )


def _headers(image: np.ndarray, gray: np.ndarray, dx: int) -> tuple[CombinationHeader, ...]:
    x = HEADER_BAR_X + dx
    band = image[LIST_TOP:LIST_BOTTOM, x + BAR_COLUMNS[0] : x + BAR_COLUMNS[1]].astype(np.int32)
    blue = (band[..., 0] - band[..., 2] > BLUE_LEAD) & (band[..., 0] > BAR_BLUE)
    bar = blue.any(axis=1)
    left, up, right, down = HEADER_BOX
    found: list[CombinationHeader] = []
    for top, _ in runs(bar, BAR_ROWS):
        if top + down > LIST_BOTTOM:
            continue
        patch = gray[
            top + up - SEARCH : top + down + SEARCH,
            x + left - SEARCH : x + right + SEARCH,
        ]
        section, score = max(
            (
                (CombinationSection(name), similarity(patch, template))
                for name, template in templates("combinationheader").items()
            ),
            key=lambda item: item[1],
        )
        if score >= HEADER_SCORE:
            found.append(CombinationHeader(section, top))
    return tuple(found)


def _tags(image: np.ndarray, gray: np.ndarray, dx: int) -> tuple[CombinationTag, ...]:
    found: list[CombinationTag] = []
    for column, start in enumerate(TAG_COLUMNS):
        left = start + dx
        label = image[LIST_TOP:LIST_BOTTOM, left + TAG_LABEL[0] : left + TAG_LABEL[1]]
        saturation = label.max(axis=2).astype(np.int32) - label.min(axis=2)
        rows = (saturation > TAG_LABEL_SATURATION).mean(axis=1) > TAG_LABEL_SHARE
        for top, bottom in runs(rows, TAG_ROWS):
            if not _is_tag(gray, left, top, bottom):
                continue
            text = image[top : bottom + 1, left + TAG_TEXT[0] : left + TAG_TEXT[1]]
            found.append(
                CombinationTag(
                    top, column, TextImage(text.copy()), _applied_bonus(image, left, top, bottom)
                )
            )
    return tuple(_reading_order(found))


def _reading_order[Item: (CombinationTag, CombinationSeries)](items: list[Item]) -> list[Item]:
    """Sort the items by row, then by column. The tops of one row can differ by a pixel."""
    rows: list[list[Item]] = []
    for item in sorted(items, key=lambda item: item.top):
        if rows and item.top - rows[-1][0].top < TAG_ROWS:
            rows[-1].append(item)
        else:
            rows.append([item])
    return [item for row in rows for item in sorted(row, key=lambda item: item.column)]


def _is_tag(gray: np.ndarray, left: int, top: int, bottom: int) -> bool:
    patch = gray[
        top - TAG_PATCH_ROWS : bottom + 1 + TAG_PATCH_ROWS,
        left + TAG_PATCH[0] : left + TAG_PATCH[1],
    ]
    return similarity(patch, templates("chip")["tag"]) >= TAG_SCORE


def _applied_bonus(image: np.ndarray, left: int, top: int, bottom: int) -> bool | None:
    box = image[
        top + TAG_INSET : bottom + 1 - TAG_INSET, left + TAG_TEXT[0] : left + TAG_TEXT[1]
    ]
    above = image[top + ARROW_ROWS[0] : top + ARROW_ROWS[1], left + ARROW[0] : left + ARROW[1]]
    arrow = int(_green(above).sum()) >= ARROW_PIXELS
    green = float(_green(box).mean())
    if green > TAG_GREEN_SHARE:
        return True if arrow else None
    distance = np.abs(box.astype(np.int32) - np.array(TAG_PLAIN)).sum(axis=2)
    plain = float((distance <= TAG_PLAIN_TOLERANCE).mean()) > TAG_PLAIN_SHARE
    return False if plain and green < TAG_NO_GREEN_SHARE and not arrow else None


def _green(area: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(area, cv2.COLOR_BGR2HSV)
    hue = (hsv[..., 0] > GREEN_HUE[0]) & (hsv[..., 0] < GREEN_HUE[1])
    return hue & (hsv[..., 1] > GREEN_SATURATION)


def _series(image: np.ndarray, dx: int) -> tuple[CombinationSeries, ...]:
    area = image[LIST_TOP:LIST_BOTTOM].astype(np.int32)
    ink = np.abs(area - np.array(PANEL)).sum(axis=2) > PANEL_DISTANCE
    found: list[CombinationSeries] = []
    for column in range(SERIES_COLUMNS):
        left = SERIES_LEFT + SERIES_PITCH * column + dx
        right = left + SERIES_WIDTH
        near, far = SERIES_EDGE
        edges = np.minimum(
            ink[:, left + near : left + far].mean(axis=1),
            ink[:, right - far : right - near].mean(axis=1),
        )
        gap = ink[:, right + SERIES_GAP[0] : right + SERIES_GAP[1]].mean(axis=1)
        rows = (edges > SERIES_EDGE_SHARE) & (1 - gap > SERIES_GAP_SHARE)
        for top, bottom in runs(rows, SERIES_ROWS[0]):
            if bottom - top + 1 <= SERIES_ROWS[1]:
                logo = image[top : bottom + 1, left:right]
                found.append(CombinationSeries(top, column, TextImage(logo.copy())))
    return tuple(_reading_order(found))


def _modifier_effects(
    image: np.ndarray, headers: tuple[CombinationHeader, ...], dx: int
) -> ModifierEffects | None:
    tops = {header.section: header.top for header in headers}
    start = tops.get(CombinationSection.MODIFIER_EFFECTS)
    end = tops.get(CombinationSection.MECH_TAGS)
    if start is None or end is None:
        return None
    rows = image[start + MODIFIER_ROWS[0] : end + MODIFIER_ROWS[1]]
    section = rows[:, MODIFIER_COLUMNS[0] + dx : MODIFIER_COLUMNS[1] + dx].copy()
    if shows_none(rows[:, NONE_COLUMNS[0] + dx : NONE_COLUMNS[1] + dx]):
        return ModifierEffects(ModifierEffectState.NONE, section)
    band = rows[:, ICON_BAND[0] + dx : ICON_BAND[1] + dx].astype(np.int32)
    ink = np.abs(band - np.array(PANEL)).sum(axis=2) > PANEL_DISTANCE
    if runs(ink.mean(axis=1) > ICON_SHARE, ICON_ROWS):
        return ModifierEffects(ModifierEffectState.PRESENT, section)
    return None
