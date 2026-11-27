from __future__ import annotations

from collections.abc import Sequence

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.contract import (
    AbilityCard,
    AbilityChip,
    AbilityEntry,
    AbilityHeader,
    AbilityIcon,
    AbilityPanel,
    AbilityTitle,
    AbilityList,
    AbilitySection,
    ChipKind,
    TextImage,
)
from ggge_ai_2.unitdetailparser.glyphs import similarity, templates
from ggge_ai_2.unitdetailparser.weapon_info import shows_none
from ggge_ai_2.unitdetailparser.weapon_list import (
    BAND,
    BLUE_LEAD,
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
ICON_ROWS = 40
# The rule under a title is a gray line across the panel band.
RULE = (190, 180, 174)
RULE_TOLERANCE = 12
RULE_SHARE = 0.8
RULE_BLEND = 2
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
    headers = _headers(image, dx)
    card_rows = _card_rows(pixels, dx)
    outside = _outside_rows(pixels, headers, dx)
    return AbilityList(
        headers=tuple(header for header, _ in headers),
        none=_none_sections(image, card_rows, headers, dx),
        titles=tuple(
            _title(image, pixels, top, bottom, dx, unmatched)
            for top, bottom in _whole_titles(pixels, card_rows, dx)
        ),
        panels=tuple(
            _panel(image, top, bottom, dx, unmatched)
            for top, bottom in _whole_panels(pixels, outside, dx)
        ),
        icons=tuple(
            AbilityIcon(top, bottom, image[top : bottom + 1, left:right].copy())
            for top, bottom, left, right in _whole_icons(pixels, outside, dx)
        ),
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


def _whole_titles(pixels: np.ndarray, card_rows: np.ndarray, dx: int) -> list[tuple[int, int]]:
    """Return the top of the card and the last row of the rule under each whole title.

    The top edge of a shadow has the rule color too, but a rule has card rows on both
    sides. A rule can blend into the card rows next to it.
    """
    band = _band(pixels, PANEL_BAND, dx)
    rule = share(band, RULE, RULE_TOLERANCE) > RULE_SHARE
    found: list[tuple[int, int]] = []
    for first, last in runs(rule, 1):
        below = last + 1 + RULE_BLEND
        row = first - 1 - RULE_BLEND
        if below >= LIST_BOTTOM or row < LIST_TOP or not card_rows[below - LIST_TOP]:
            continue
        if not card_rows[row - LIST_TOP]:
            continue
        while row >= LIST_TOP and card_rows[row - LIST_TOP]:
            row -= 1
        if row > LIST_TOP and row + 1 + TILE_ROWS <= LIST_BOTTOM:
            found.append((row + 1, last))
    return found


def _whole_panels(pixels: np.ndarray, outside: np.ndarray, dx: int) -> list[tuple[int, int]]:
    """Return the rows of each whole description panel.

    The list background has the panel color too, so only rows inside a card count.
    """
    band = share(_band(pixels, PANEL_BAND, dx), PANEL, PANEL_TOLERANCE) > DESCRIPTION_SHARE
    return _whole(runs(band & ~outside, DESCRIPTION_ROWS))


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
    level, name_right = read_level(image, box, unmatched, "ability_list.level")
    name = image[box[1] : box[3], box[0] : name_right]
    tile = pixels[top : top + TILE_ROWS, ICON_COLUMNS[0] + dx : ICON_COLUMNS[1] + dx]
    ink = np.abs(tile - np.array(CARD)).sum(axis=2) > CARD_TOLERANCE
    group = not (ink.mean(axis=1) > ICON_SHARE).any()
    return AbilityTitle(top, bottom, level, group, TextImage(name.copy()))


def _panel(image: np.ndarray, top: int, bottom: int, dx: int, unmatched: list[str]) -> AbilityPanel:
    chip = _chip(image, top, dx, unmatched)
    lines_top = top + CHIP_BOX[1] if chip is not None else top
    lines = image[lines_top : bottom + 1, LINES[0] + dx : LINES[1] + dx]
    return AbilityPanel(top, bottom, chip, TextImage(lines.copy()))


def ability_cards(
    headers: Sequence[AbilityHeader],
    none: Sequence[AbilitySection],
    titles: Sequence[AbilityTitle],
    panels: Sequence[AbilityPanel],
    icons: Sequence[AbilityIcon],
) -> dict[AbilitySection | None, tuple[AbilityCard, ...]]:
    """Assemble the cards from elements in one row system.

    Each title starts a card. The panels after a title and before the next title or header
    belong to it. An icon belongs to the card whose rows hold the top of the icon. The
    section of a card is the last header above it, or None.
    """
    cards: dict[AbilitySection | None, list[AbilityCard]] = {section: [] for section in none}
    stops = sorted([title.top for title in titles] + [header.top for header in headers])
    for title in sorted(titles, key=lambda title: title.top):
        stop = next((row for row in stops if row > title.top), None)
        own = [
            panel
            for panel in sorted(panels, key=lambda panel: panel.top)
            if panel.top > title.top and (stop is None or panel.top < stop)
        ]
        bottom = max([title.bottom, *(panel.bottom for panel in own)])
        icon = next((icon.image for icon in icons if title.top <= icon.top <= bottom), None)
        above = [header for header in headers if header.top < title.top]
        section = max(above, key=lambda header: header.top).section if above else None
        cards.setdefault(section, []).append(
            AbilityCard(
                section=section,
                top=title.top,
                bottom=bottom,
                level=title.level,
                group=title.group,
                name=title.name,
                icon=icon,
                entries=tuple(AbilityEntry(panel.chip, panel.lines) for panel in own),
            )
        )
    return {section: tuple(found) for section, found in cards.items()}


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


def _headers(image: np.ndarray, dx: int) -> list[tuple[AbilityHeader, int]]:
    """Return each whole header with the last row of its bar.

    The two '能力' headers have the same word. Their icons, a robot and a helmet, tell them
    apart, so a frame that shows only one of them still gives its section.
    """
    column = image[LIST_TOP:LIST_BOTTOM, HEADER_BAR_X + dx].astype(np.int32)
    bar = (column[:, 0] - column[:, 2] > BLUE_LEAD) & (column[:, 0] > 150)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    found: list[tuple[AbilityHeader, int]] = []
    for top, last in runs(bar, HEADER_BAR_ROWS):
        left, up, right, down = HEADER_BOX
        x = HEADER_BAR_X + dx
        patch = gray[
            top + up - HEADER_SEARCH : top + down + HEADER_SEARCH,
            x + left - HEADER_SEARCH : x + right + HEADER_SEARCH,
        ]
        section, score = max(
            (
                (AbilitySection(name), similarity(patch, template))
                for name, template in templates("abilityheader").items()
            ),
            key=lambda item: item[1],
        )
        if score >= HEADER_SCORE:
            found.append((AbilityHeader(section, top), last))
    return found


def _chip(image: np.ndarray, panel_top: int, dx: int, unmatched: list[str]) -> AbilityChip | None:
    up, down = CHIP_ROWS
    mark = image[panel_top + up : panel_top + down, CHIP_MARK[0] + dx : CHIP_MARK[1] + dx]
    saturation = mark.max(axis=2).astype(np.int32) - mark.min(axis=2)
    if (saturation > CHIP_SATURATION).mean() < CHIP_SHARE:
        return None
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    area = gray[
        panel_top + up - CHIP_SEARCH : panel_top + down + CHIP_SEARCH,
        CHIP_KIND[0] + dx - CHIP_SEARCH : CHIP_KIND[1] + dx + CHIP_SEARCH,
    ]
    kind, score = max(
        (
            (ChipKind(name), similarity(area, template))
            for name, template in templates("chip").items()
        ),
        key=lambda item: item[1],
    )
    if score < CHIP_SCORE:
        unmatched.append("ability_list.chip")
    box_up, box_down = CHIP_BOX
    crop = image[panel_top + box_up : panel_top + box_down, LINES[0] + dx : LINES[1] + dx]
    return AbilityChip(kind if score >= CHIP_SCORE else None, TextImage(crop.copy()))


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
