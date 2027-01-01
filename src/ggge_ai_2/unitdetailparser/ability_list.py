from __future__ import annotations

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.contract import (
    AbilityChip,
    AbilityHeader,
    AbilityIcon,
    AbilityList,
    AbilityPanel,
    AbilitySection,
    AbilityTitle,
    ChipKind,
    TextImage,
    slice_by_headers,
)
from ggge_ai_2.unitdetailparser.glyphs import best_match, shows_none, similarity, templates
from ggge_ai_2.unitdetailparser.weapon_list import (
    BAND,
    BAR_EDGE,
    CARD,
    CARD_SHARE,
    CARD_TOLERANCE,
    HEADER_BAR_ROWS,
    HEADER_BAR_X,
    HEADER_BOX,
    HEADER_SCORE,
    LIST_BOTTOM,
    LIST_TOP,
    PANEL,
    PANEL_TOLERANCE,
    SHADOW,
    SHADOW_SHARE,
    SHADOW_TOLERANCE,
    VIEW_COLUMNS,
    bar_rows,
    read_level,
    runs,
    share,
)

# The places are in pixels of a frame without the cutout shift; 'dx' moves them sideways.
# The left column of a card holds the icon. Between two cards it shows the list background.
LEFT_COLUMN = (817, 917)
ICON_COLUMNS = (798, 930)
BACKGROUND_SHARE = 0.9
ICON_SHARE = 0.3
# The description panels stand right of the icon column. Their text lowers the share of the
# panel color in a row, so the floor is low. Card rows hold no panel color.
PANEL_BAND = (967, 2007)
DESCRIPTION_SHARE = 0.3
DESCRIPTION_ROWS = 20
LINES = (935, 2003)
# The name line: from the top of the card to the rule under it.
NAME = (935, 8, 2003)
# A chip stands at the top left of a panel: a saturated emblem and kind box, then the text.
CHIP_MARK = (957, 1051)
CHIP_KIND = (999, 1051)
CHIP_ROWS = (13, 49)
CHIP_BOX = (8, 54)
CHIP_SATURATION = 60
CHIP_SHARE = 0.3
CHIP_SEARCH = 8
CHIP_SCORE = 0.8
# An '&' stands between two chips. It starts 44 px left of the second chip.
CHIP_AND = 50
# The line of two chips covers the panel color of its rows, so the panel falls apart there. The
# card color covers the whole band between two panels, but at most 0.54 of a line with two
# chips (runs 20261224-023002 and 20261224-041940).
PANEL_GAP_SHARE = 0.8
ICON_ROWS = 40
# The rule under a title is a gray line across the panel band, 40 darker than the card in
# luminance. A video stream spreads it over up to 3 rows, and the darkest row is 30 darker.
RULE_CONTRAST = 20
RULE_ROWS = 3
RULE_BLEND = 2
# The height of a title does not depend on its name: the rule ends 56 to 58 rows under the card
# top. Above these rows, the strokes of a long name can look like a rule.
RULE_PLACE = (53, 61)
# The shadow and the blended edge of a card separate its top from the gap above it.
GAP_REACH = 9
# The luminance weights of the blue, green and red channels.
LUMINANCE = np.array([0.114, 0.587, 0.299])
GAP_ROWS = 3
# The icon tile of a regular card starts 12 to 64 rows under the card top. The portrait of a
# group stands lower, centered in the group.
TILE_ROWS = 100
BORDER_ROWS = 1
HEADER_PAD = 4
# The bar of a recording frame is shorter than the bar of a screenshot, so its top row moves.
HEADER_SEARCH = 4
NONE_PAD = 10
NONE_COLUMNS = (817, 1997)


def read_ability_list(image: np.ndarray, unmatched: list[str], dx: int = 0) -> AbilityList:
    pixels = image.astype(np.int32)
    headers = section_headers(image, dx)
    card_rows = _card_rows(pixels, dx)
    outside = _outside_rows(pixels, headers, dx)
    elements: list[AbilityTitle | AbilityPanel | AbilityIcon] = [
        *(
            _title(image, pixels, top, bottom, dx, unmatched)
            for top, bottom in _whole_titles(pixels, card_rows, outside, dx)
        ),
        *(
            _panel(image, top, bottom, dx, unmatched)
            for top, bottom in _whole_panels(pixels, outside, dx)
        ),
        *(
            AbilityIcon(top, bottom, image[top : bottom + 1, left:right].copy())
            for top, bottom, left, right in _whole_icons(pixels, outside, dx)
        ),
    ]
    return AbilityList(
        slices=slice_by_headers(
            [(header.section, header.top) for header, _ in headers],
            elements,
            lambda element: element.top,
        ),
        none=_none_sections(image, card_rows, headers, dx),
        view=_view(image, dx),
    )


def _whole(found: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Keep the runs that neither the list top nor the list bottom cuts.

    The first and the last rows of the list area are its border.
    """
    return [
        (top, bottom)
        for top, bottom in found
        if top > LIST_TOP + BORDER_ROWS and bottom < LIST_BOTTOM - 1 - BORDER_ROWS
    ]


def _outside_rows(
    pixels: np.ndarray, headers: list[tuple[AbilityHeader, int]], dx: int
) -> np.ndarray:
    """Mark the rows outside every card: the list background, the headers and the shadows.

    A text gap next to the edge of an icon tile can match the background in one row, so a
    gap must have more rows.

    The header word stands in the left column, so the header rows come from the bar.
    """
    gaps = _background_rows(pixels, dx) | _shadow_rows(pixels, dx)
    outside = np.zeros_like(gaps)
    for first, last in runs(gaps, GAP_ROWS):
        outside[first - LIST_TOP : last - LIST_TOP + 1] = True
    for header, last in headers:
        outside[max(0, header.top - HEADER_PAD - LIST_TOP) : last + HEADER_PAD - LIST_TOP + 1] = (
            True
        )
    return outside


def _whole_titles(
    pixels: np.ndarray, card_rows: np.ndarray, outside: np.ndarray, dx: int
) -> list[tuple[int, int]]:
    """Return the top of the card and the last row of the rule under each whole title.

    A title is the first line of a card, so the search starts at the card top. The list
    background shows above the card top. When the list top cuts a title, no background shows
    above its rows.

    A panel row next to an icon tile edge can match the background in one row, so a title
    cannot cross outside rows between its top and its rule, and the rule must have card rows
    below it.
    """
    gaps = _background_rows(pixels, dx)
    luminance = np.median(_band(pixels, PANEL_BAND, dx) @ LUMINANCE, axis=1)
    rule = float(np.array(CARD) @ LUMINANCE) - luminance > RULE_CONTRAST
    rule_ends = [
        last
        for first, last in runs(rule, 1)
        if last - first + 1 <= RULE_ROWS
        and last + 1 + RULE_BLEND < LIST_BOTTOM
        and card_rows[last + 1 + RULE_BLEND - LIST_TOP]
    ]
    found: list[tuple[int, int]] = []
    for top, _ in runs(card_rows, 1):
        row = top - LIST_TOP
        if top + TILE_ROWS > LIST_BOTTOM or not gaps[max(0, row - GAP_REACH) : row].any():
            continue
        matched = [
            last
            for last in rule_ends
            if top + RULE_PLACE[0] <= last < top + RULE_PLACE[1]
            and not outside[row : last - LIST_TOP + 1].any()
        ]
        if matched:
            found.append((top, matched[-1]))
    return found


def _whole_panels(pixels: np.ndarray, outside: np.ndarray, dx: int) -> list[tuple[int, int]]:
    """Return the rows of each whole description panel.

    The list background has the panel color too, so only rows inside a card count.
    """
    band = _band(pixels, PANEL_BAND, dx)
    panel = share(band, PANEL, PANEL_TOLERANCE) > DESCRIPTION_SHARE
    gap = share(band, CARD, CARD_TOLERANCE) > PANEL_GAP_SHARE
    found: list[tuple[int, int]] = []
    for top, bottom in runs(panel & ~outside, 1):
        if found:
            between = slice(found[-1][1] + 1 - LIST_TOP, top - LIST_TOP)
            if not (gap | outside)[between].any():
                found[-1] = (found[-1][0], bottom)
                continue
        found.append((top, bottom))
    return _whole([(top, bottom) for top, bottom in found if bottom - top + 1 >= DESCRIPTION_ROWS])


def _whole_icons(
    pixels: np.ndarray, outside: np.ndarray, dx: int
) -> list[tuple[int, int, int, int]]:
    left = ICON_COLUMNS[0] + dx
    area = _band(pixels, ICON_COLUMNS, dx)
    ink = np.abs(area - np.array(CARD)).sum(axis=2) > CARD_TOLERANCE
    found: list[tuple[int, int, int, int]] = []
    for top, bottom in _whole(runs((ink.mean(axis=1) > ICON_SHARE) & ~outside, ICON_ROWS)):
        rows = ink[top - LIST_TOP : bottom - LIST_TOP + 1]
        columns = np.nonzero(rows.mean(axis=0) > ICON_SHARE)[0]
        if columns.size:
            found.append((top, bottom, left + int(columns[0]), left + int(columns[-1]) + 1))
    return found


def _title(
    image: np.ndarray, pixels: np.ndarray, top: int, bottom: int, dx: int, unmatched: list[str]
) -> AbilityTitle:
    """Read a title. A group sub-heading has no icon tile in the rows under the card top."""
    box = (NAME[0] + dx, top + NAME[1], NAME[2] + dx, bottom - 1)
    level, _ = read_level(image, box, unmatched, "ability_list.level")
    name = image[box[1] : box[3], box[0] : box[2]]
    tile = pixels[top : top + TILE_ROWS, ICON_COLUMNS[0] + dx : ICON_COLUMNS[1] + dx]
    ink = np.abs(tile - np.array(CARD)).sum(axis=2) > CARD_TOLERANCE
    group = not (ink.mean(axis=1) > ICON_SHARE).any()
    return AbilityTitle(top, bottom, level, group, TextImage(name.copy()))


def _panel(image: np.ndarray, top: int, bottom: int, dx: int, unmatched: list[str]) -> AbilityPanel:
    chips = _chips(image, top, dx, unmatched)
    lines_top = top + CHIP_BOX[1] if chips else top
    lines = image[lines_top : bottom + 1, LINES[0] + dx : LINES[1] + dx]
    return AbilityPanel(top, bottom, chips, TextImage(lines.copy()))


def _band(pixels: np.ndarray, columns: tuple[int, int], dx: int) -> np.ndarray:
    return pixels[LIST_TOP:LIST_BOTTOM, columns[0] + dx : columns[1] + dx]


def _card_rows(pixels: np.ndarray, dx: int) -> np.ndarray:
    return share(_band(pixels, BAND, dx), CARD, CARD_TOLERANCE) > CARD_SHARE


def _background_rows(pixels: np.ndarray, dx: int) -> np.ndarray:
    """An edge row of an icon tile can have the background color in the left column, so
    the whole band must have it too."""
    left = share(_band(pixels, LEFT_COLUMN, dx), PANEL, PANEL_TOLERANCE) > BACKGROUND_SHARE
    return left & (share(_band(pixels, BAND, dx), PANEL, PANEL_TOLERANCE) > BACKGROUND_SHARE)


def _shadow_rows(pixels: np.ndarray, dx: int) -> np.ndarray:
    return share(_band(pixels, BAND, dx), SHADOW, SHADOW_TOLERANCE) > SHADOW_SHARE


def section_headers(image: np.ndarray, dx: int) -> list[tuple[AbilityHeader, int]]:
    """Return each whole header with the last row of its bar.

    The two '能力' headers have the same word. Their icons, a robot and a helmet, tell them
    apart, so a frame that shows only one of them still gives its section.
    """
    bar = bar_rows(image, HEADER_BAR_X + dx, HEADER_BAR_X + dx + 1)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    found: list[tuple[AbilityHeader, int]] = []
    for top, last in runs(bar, HEADER_BAR_ROWS):
        left, up, right, down = HEADER_BOX
        x = HEADER_BAR_X + dx
        patch = gray[
            top + up - HEADER_SEARCH : top + down + HEADER_SEARCH + BAR_EDGE,
            x + left - HEADER_SEARCH : x + right + HEADER_SEARCH,
        ]
        section, (score, row) = max(
            (
                (AbilitySection(name), best_match(patch, template))
                for name, template in templates("abilityheader").items()
            ),
            key=lambda item: item[1][0],
        )
        if score >= HEADER_SCORE:
            found.append((AbilityHeader(section, top - HEADER_SEARCH + row), last))
    return found


def _chips(
    image: np.ndarray, panel_top: int, dx: int, unmatched: list[str]
) -> tuple[AbilityChip, ...]:
    """Return the chips on the first line of a panel, from left to right."""
    up, down = CHIP_ROWS
    mark = image[panel_top + up : panel_top + down, CHIP_MARK[0] + dx : CHIP_MARK[1] + dx]
    saturation = mark.max(axis=2).astype(np.int32) - mark.min(axis=2)
    if (saturation > CHIP_SATURATION).mean() < CHIP_SHARE:
        return ()
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    rows = slice(panel_top + up - CHIP_SEARCH, panel_top + down + CHIP_SEARCH)
    area = gray[rows, CHIP_KIND[0] + dx - CHIP_SEARCH : CHIP_KIND[1] + dx + CHIP_SEARCH]
    kind, score = max(
        (
            (ChipKind(name), similarity(area, template))
            for name, template in templates("chip").items()
        ),
        key=lambda item: item[1],
    )
    if score < CHIP_SCORE:
        unmatched.append("ability_list.chip")
    after = CHIP_KIND[1] + dx + CHIP_SEARCH
    more = _more_chips(gray[rows, after : LINES[1] + dx], after)
    lefts = [LINES[0] + dx, *(left - CHIP_KIND[0] + CHIP_MARK[0] for _, left in more)]
    rights = [*(left - CHIP_AND for left in lefts[1:]), LINES[1] + dx]
    kinds = [kind if score >= CHIP_SCORE else None, *(found for found, _ in more)]
    box_up, box_down = CHIP_BOX
    return tuple(
        AbilityChip(
            found, TextImage(image[panel_top + box_up : panel_top + box_down, left:right].copy())
        )
        for found, left, right in zip(kinds, lefts, rights, strict=True)
    )


def _more_chips(area: np.ndarray, offset: int) -> list[tuple[ChipKind, int]]:
    """Return each further kind box on the line of the first chip, with its left column."""
    found: list[tuple[ChipKind, int]] = []
    for name, template in templates("chip").items():
        scores = cv2.matchTemplate(area, template, cv2.TM_CCOEFF_NORMED)
        while True:
            _, score, _, (x, _) = cv2.minMaxLoc(scores)
            if score < CHIP_SCORE:
                break
            found.append((ChipKind(name), offset + x))
            scores[:, max(0, x - template.shape[1]) : x + template.shape[1]] = -1
    return sorted(found, key=lambda item: item[1])


def _none_sections(
    image: np.ndarray,
    card_rows: np.ndarray,
    headers: list[tuple[AbilityHeader, int]],
    dx: int,
) -> tuple[AbilitySection, ...]:
    """Return the sections whose area under the header holds no card and only one '無'."""
    found: list[AbilitySection] = []
    ends = [header.top for header, _ in headers[1:]] + [LIST_BOTTOM]
    for (header, last), end in zip(headers, ends[: len(headers)], strict=True):
        start = last + NONE_PAD
        cards = np.nonzero(card_rows[start - LIST_TOP : end - LIST_TOP])[0]
        stop = start + int(cards[0]) if cards.size else end
        if cards.size and cards[0] == 0:
            continue
        area = image[start:stop, NONE_COLUMNS[0] + dx : NONE_COLUMNS[1] + dx]
        if area.size and shows_none(area):
            found.append(header.section)
    return tuple(found)


def _view(image: np.ndarray, dx: int) -> np.ndarray:
    gray = cv2.cvtColor(image[LIST_TOP:LIST_BOTTOM], cv2.COLOR_BGR2GRAY)
    return np.ascontiguousarray(gray[:, VIEW_COLUMNS[0] + dx : VIEW_COLUMNS[1] + dx])
