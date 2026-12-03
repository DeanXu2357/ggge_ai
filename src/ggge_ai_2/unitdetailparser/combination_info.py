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
    slice_by_headers,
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
# Each tag pill is a ~408 x 41 box standing on the list background. A horizontal opening
# wider than the green up-arrow (~33 px) separates stacked tags when a bonus arrow touches
# the tag above it, while preserving the full pill body.
TAG_LEFT = 788
TAG_PITCH = 418
TAG_COLUMNS = 3
TAG_ROWS = 34
TAG_WIDTH_RANGE = (380, 435)
TAG_HEIGHT_RANGE = (34, 48)
TAG_OPEN_WIDTH = 50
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
# Each series card is a ~260 x 158 logo box standing on the list background. Thresholding
# pixels that differ from the background isolates each card as one 2D component even when
# light artwork near the inner edge matches the background color.
CONTENT_BAND = (780, 2035)
SERIES_LEFT = 787
SERIES_PITCH = 276
SERIES_COLUMNS = 4
SERIES_WIDTH_RANGE = (235, 290)
SERIES_HEIGHT_RANGE = (145, 172)
BORDER_ROWS = 2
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
TAG_SECTIONS = frozenset({CombinationSection.MECH_TAGS, CombinationSection.PILOT_TAGS})
ITEM_SECTIONS = TAG_SECTIONS | frozenset(
    {CombinationSection.MECH_SERIES, CombinationSection.PILOT_SERIES}
)


def read_combination_info(image: np.ndarray, dx: int = 0) -> CombinationInfo:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    view = gray[LIST_TOP:LIST_BOTTOM, VIEW_COLUMNS[0] + dx : VIEW_COLUMNS[1] + dx]
    headers = _headers(image, gray, dx)
    band_left, mask = _foreground_mask(image, dx)
    tags = _tags(image, gray, band_left, mask, dx)
    series = _series(image, band_left, mask, dx)
    items: tuple[CombinationTag | CombinationSeries, ...] = (*tags, *series)
    return CombinationInfo(
        slice_by_headers(
            [(header.section, header.top) for header in headers],
            items,
            lambda item: item.top,
        ),
        _modifier_effects(image, headers, dx),
        np.ascontiguousarray(view),
        _low_confidence(image, headers, tags, series, dx),
    )


def _foreground_mask(image: np.ndarray, dx: int) -> tuple[int, np.ndarray]:
    left = max(0, CONTENT_BAND[0] + dx)
    right = min(image.shape[1], CONTENT_BAND[1] + dx)
    area = image[LIST_TOP:LIST_BOTTOM, left:right].astype(np.int32)
    mask = (np.abs(area - np.array(PANEL)).sum(axis=2) > PANEL_DISTANCE).astype(np.uint8)
    return left, mask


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


def _tags(
    image: np.ndarray, gray: np.ndarray, band_left: int, mask: np.ndarray, dx: int
) -> tuple[CombinationTag, ...]:
    opened = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((1, TAG_OPEN_WIDTH), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=8)
    height = mask.shape[0]
    found: list[CombinationTag] = []
    for index in range(1, count):
        x = int(stats[index, cv2.CC_STAT_LEFT])
        y = int(stats[index, cv2.CC_STAT_TOP])
        w = int(stats[index, cv2.CC_STAT_WIDTH])
        h = int(stats[index, cv2.CC_STAT_HEIGHT])
        if y <= BORDER_ROWS or y + h >= height - BORDER_ROWS:
            continue
        if not (
            TAG_WIDTH_RANGE[0] <= w <= TAG_WIDTH_RANGE[1]
            and TAG_HEIGHT_RANGE[0] <= h <= TAG_HEIGHT_RANGE[1]
        ):
            continue
        left = band_left + x
        column = round((left - (TAG_LEFT + dx)) / TAG_PITCH)
        if not 0 <= column < TAG_COLUMNS:
            continue
        top = LIST_TOP + y
        bottom = top + h - 1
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
    box = image[top + TAG_INSET : bottom + 1 - TAG_INSET, left + TAG_TEXT[0] : left + TAG_TEXT[1]]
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


def _series(
    image: np.ndarray, band_left: int, mask: np.ndarray, dx: int
) -> tuple[CombinationSeries, ...]:
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    height = mask.shape[0]
    found: list[CombinationSeries] = []
    for index in range(1, count):
        x = int(stats[index, cv2.CC_STAT_LEFT])
        y = int(stats[index, cv2.CC_STAT_TOP])
        w = int(stats[index, cv2.CC_STAT_WIDTH])
        h = int(stats[index, cv2.CC_STAT_HEIGHT])
        if y <= BORDER_ROWS or y + h >= height - BORDER_ROWS:
            continue
        if not (
            SERIES_WIDTH_RANGE[0] <= w <= SERIES_WIDTH_RANGE[1]
            and SERIES_HEIGHT_RANGE[0] <= h <= SERIES_HEIGHT_RANGE[1]
        ):
            continue
        card_left = band_left + x
        column = round((card_left - (SERIES_LEFT + dx)) / SERIES_PITCH)
        if not 0 <= column < SERIES_COLUMNS:
            continue
        top = LIST_TOP + y
        logo = image[top : top + h, card_left : card_left + w]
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


def _low_confidence(
    image: np.ndarray,
    headers: tuple[CombinationHeader, ...],
    tags: tuple[CombinationTag, ...],
    series: tuple[CombinationSeries, ...],
    dx: int,
) -> bool:
    """Return True when a section framed by two headers shows neither items nor '無', or both."""
    ordered = sorted(headers, key=lambda header: header.top)
    for index in range(len(ordered) - 1):
        header, following = ordered[index], ordered[index + 1]
        if header.section not in ITEM_SECTIONS:
            continue
        start = header.top + MODIFIER_ROWS[0]
        end = following.top + MODIFIER_ROWS[1]
        if end <= start:
            continue
        items = tags if header.section in TAG_SECTIONS else series
        has_items = any(header.top < item.top < following.top for item in items)
        has_none = shows_none(image[start:end, NONE_COLUMNS[0] + dx : NONE_COLUMNS[1] + dx])
        if has_items == has_none:
            return True
    return False
