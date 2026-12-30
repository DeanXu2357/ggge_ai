from __future__ import annotations

from collections.abc import Sequence

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.contract import (
    Cut,
    EmptyMark,
    ListHeader,
    ListSection,
    SkillCard,
    TextImage,
    WeaponCard,
    WeaponSkillList,
)
from ggge_ai_2.unitdetailparser.glyphs import (
    GLYPH_SCORE,
    Box,
    crop,
    glyph_boxes,
    glyph_image,
    ink_mask,
    ink_score,
    read_glyphs,
    shows_none,
    similarity,
    templates,
)

# The places are in pixels of a frame without the cutout shift; 'dx' moves them sideways.
LIST_TOP, LIST_BOTTOM = 222, 910
# The band across the cards, inside their left and right edges.
BAND = (817, 1997)
PANEL = (214, 199, 193)
CARD = (233, 225, 220)
SHADOW = (181, 165, 158)
# A row is a card row or a shadow row when this share of the band has the color.
CARD_SHARE = 0.5
SHADOW_SHARE = 0.7
PANEL_TOLERANCE = 18
CARD_TOLERANCE = 20
SHADOW_TOLERANCE = 30
# The outer card frame is brighter than both the list background and the card shadow, so
# thresholding isolates each card as one 2D component even across a skill description box.
CARD_COLUMNS = (780, 2035)
CARD_BRIGHT = 215
CARD_MIN_WIDTH = 1000
CARD_MIN_HEIGHT = 100
# A cut card shows at least this many rows; a thinner part is no card.
CUT_MIN_HEIGHT = 20
CARD_EDGE_SHARE = 0.5
BORDER_ROWS = 2
# The blue bar at the left of a header.
HEADER_BAR_X = 790
# The bar differs from the list background by 41 to 68 in luminance; the cards at the
# bar column differ by less.
BAR_CONTRAST = 40
# The rows of 'bar_rows' start up to 3 rows above the bar: the edge rows of the bar blend
# with the background. A header match looks this many more rows down, and the header top is
# the row where its template matches.
BAR_EDGE = 4
# A bar that the list edge cuts is shorter.
HEADER_BAR_ROWS = 25
# The header template holds the bar, the icon and the word, from the top of the bar.
HEADER_BOX = (-3, -4, 117, 33)
HEADER_SCORE = 0.8
# The title of a header can stand a few columns away from 'HEADER_BAR_X'.
HEADER_SLACK = 8
# A dark line across the band lies 35 to 39 rows under the top of each header.
UNDERLINE = (34, 40)
LINE_GRAY = 192
LINE_SHARE = 0.95
# The list frame draws its bottom border from this row with the same gray as the line.
LIST_BORDER = 909
# The '無' of a section without a card stands under the line of the header.
NONE_COLUMNS = (817, 1997)
# The table of a weapon card: a dark band with the white column names, and under it a row
# with one value centered under each name. Closing short white column dividers across the
# dark band recovers its actual horizontal bounds; a header piece is wider than the ~120 px
# weapon icon on the left.
TABLE_BAND = (1117, 1917)
TABLE_DARK = 200
TABLE_SHARE = 0.6
TABLE_BAND_ROWS = 20
TABLE_CLOSE_WIDTH = 15
TABLE_PIECE_MIN_WIDTH = 250
NAME_WHITE = 225
NAME_GAP = 14
VALUE_ROWS = (3, 37)
COLUMNS_WITH_AMMO = ("level", "range", "power", "en", "hit", "critical", "ammo")
COLUMNS = COLUMNS_WITH_AMMO[:-1]
VIEW_COLUMNS = (817, 1997)
# The gap of the dash between the two ranges, in glyph heights. Two digits of one number
# stand closer.
RANGE_GAP = 0.6
# A skill card: the title line from its left end, the round skill icon on the left whose lower
# rim holds the SP cost, and the description under the title.
TITLE = (947, 15, 1700, 52)
# The card edge is this many columns right of 'CARD_COLUMNS' at most.
CARD_EDGE_REACH = 40
ICON_MIN_SIZE = 60
# A plate under the disc holds the SP text, so the icon is taller than wide. A disc as wide as
# the icon covers this share of the icon and the disc together.
ICON_ROUND = 0.9
# A locked skill has a padlock on the rim of its icon. An opening with a disc of this size
# removes the padlock and the ends of the plate, and leaves the disc of the icon. The icon of
# an ability is a square, and stays as tall as it is wide.
PADLOCK_OPENING = 71
OPENED_HEIGHT = (0.8, 0.95)
# The mean of the brightest channel is 60 on a locked icon and at least 136 on another icon
# (labeled frames, runs 20261224-022207 and 20261224-023002).
LOCKED_BRIGHTNESS = 98
# The SP text starts this many radii under the middle of the icon.
SP_BELOW = 0.45
# The SP text is white on the dark rim of the icon. The panel next to the rim is a light
# gray with a low red channel, so only a higher floor keeps the panel out. Some icons leave
# parts of a glyph under that floor (run 20261205-171004, frame 2064); such parts count when
# they touch a part over the floor.
SP_WHITE = 233
SP_LIGHT = 215
DESCRIPTION = (937, 58, 2007, -6)
# The name crop keeps this many columns after the last glyph of the name.
LEVEL_GAP = 12


def read_weapon_skill_list(image: np.ndarray, unmatched: list[str], dx: int = 0) -> WeaponSkillList:
    items: list[ListHeader | WeaponCard | SkillCard | EmptyMark] = [*section_headers(image, dx)]
    for top, bottom, cut in _cards(image, dx):
        # A weapon card shows the table of its values; a skill card shows none.
        weapon = has_table(image, top, bottom, dx)
        if cut is not None:
            nothing = TextImage(np.zeros((0, 0, 3), np.uint8))
            items.append(
                WeaponCard(top, bottom, None, None, None, cut)
                if weapon
                else SkillCard(top, bottom, None, None, nothing, nothing, cut)
            )
        elif weapon:
            items.append(_weapon(image, top, bottom, dx, unmatched))
        else:
            items.append(_skill(image, top, bottom, dx, unmatched))
    items.extend(_empty_marks(image, items, dx))
    return WeaponSkillList(tuple(sorted(items, key=lambda item: item.top)), _view(image, dx))


def share(band: np.ndarray, color: tuple[int, int, int], tolerance: int) -> np.ndarray:
    return (np.abs(band - np.array(color)).sum(axis=2) <= tolerance).mean(axis=1)


def bar_rows(image: np.ndarray, left: int, right: int) -> np.ndarray:
    """Return the rows of the list area where a header bar can stand, from 'LIST_TOP'.

    The median of the columns is the list background.
    """
    # The rows use the luminance only. A video stream keeps the color at half size, so the
    # blue lead of the bar loses the edge rows of the bar.
    area = np.ascontiguousarray(image[LIST_TOP:LIST_BOTTOM, left:right])
    luminance = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY).astype(np.int32)
    return (np.abs(luminance - int(np.median(luminance))) > BAR_CONTRAST).any(axis=1)


def runs(mask: np.ndarray, least: int, start_row: int = LIST_TOP) -> list[tuple[int, int]]:
    """Return the runs of True as (first, last) frame rows; the mask starts at 'start_row'."""
    found: list[tuple[int, int]] = []
    start: int | None = None
    for index, value in enumerate([*mask.tolist(), False]):
        if value and start is None:
            start = index
        if not value and start is not None:
            if index - start >= least:
                found.append((start_row + start, start_row + index - 1))
            start = None
    return found


def section_headers(image: np.ndarray, dx: int) -> list[ListHeader]:
    """Return each header that the list area shows.

    A whole header shows its title and the line under the title. The bottom border of the
    list can hide the line of a header whose title shows; the top border can hide the title
    of a header whose line shows.
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    left, up, right, down = HEADER_BOX
    x = HEADER_BAR_X + dx
    strip = gray[LIST_TOP : LIST_BORDER + down, x + left - HEADER_SLACK : x + right + HEADER_SLACK]
    sections = [ListSection(name) for name in templates("header")]
    # One score for each section and each row of the strip where a title can start.
    scores = np.stack(
        [
            cv2.matchTemplate(strip, template, cv2.TM_CCOEFF_NORMED).max(axis=1)
            for template in templates("header").values()
        ]
    )
    best = scores.max(axis=0)
    band = gray[:, BAND[0] + dx : BAND[1] + dx]
    line_rows = (band <= LINE_GRAY).mean(axis=1) >= LINE_SHARE
    first, last = UNDERLINE
    found: list[ListHeader] = []
    for row in np.argsort(-best):
        if best[row] < HEADER_SCORE:
            break
        top = LIST_TOP + int(row) - up
        if any(abs(header.top - top) < down - up for header in found):
            continue
        section = sections[int(scores[:, row].argmax())]
        if line_rows[top + first : min(top + last + 1, LIST_BORDER)].any():
            found.append(ListHeader(section, top))
        elif top + last >= LIST_BORDER:
            found.append(ListHeader(section, top, Cut.BOTTOM))
    shown = LIST_TOP + 1
    if not any(header.top - shown < first for header in found):
        cards = (gray[:, CARD_COLUMNS[0] + dx : CARD_COLUMNS[1] + dx] >= CARD_BRIGHT).mean(axis=1)
        for row in range(shown + 1, shown + last):
            # A card that the top border cuts also ends in a dark row: its shadow.
            if line_rows[row] and not (cards[shown:row] >= CARD_EDGE_SHARE).any():
                found.append(ListHeader(None, shown, Cut.TOP))
                break
    return sorted(found, key=lambda header: header.top)


def _cards(image: np.ndarray, dx: int) -> list[tuple[int, int, Cut | None]]:
    """Return the first row, the last row and the cut side of each card in the list area."""
    left = max(0, CARD_COLUMNS[0] + dx)
    right = min(image.shape[1], CARD_COLUMNS[1] + dx)
    gray = cv2.cvtColor(image[LIST_TOP:LIST_BOTTOM, left:right], cv2.COLOR_BGR2GRAY)
    bright = (gray >= CARD_BRIGHT).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(bright, connectivity=8)
    cards: list[tuple[int, int, Cut | None]] = []
    height = gray.shape[0]
    for label in range(1, count):
        x = int(stats[label, cv2.CC_STAT_LEFT])
        y = int(stats[label, cv2.CC_STAT_TOP])
        w = int(stats[label, cv2.CC_STAT_WIDTH])
        h = int(stats[label, cv2.CC_STAT_HEIGHT])
        if w < CARD_MIN_WIDTH or h < CUT_MIN_HEIGHT:
            continue
        cut = Cut.TOP if y <= BORDER_ROWS else Cut.BOTTOM if y + h >= height - BORDER_ROWS else None
        # A tap effect can leave a narrow bright tail past the card edge.
        component = labels[y : y + h, x : x + w] == label
        edge_rows = np.nonzero(component.mean(axis=1) >= CARD_EDGE_SHARE)[0]
        if edge_rows.size == 0:
            continue
        top = LIST_TOP + y + int(edge_rows[0])
        bottom = LIST_TOP + y + int(edge_rows[-1])
        if bottom - top + 1 >= (CARD_MIN_HEIGHT if cut is None else CUT_MIN_HEIGHT):
            cards.append((top, bottom, cut))
    return sorted(cards)


def has_table(image: np.ndarray, top: int, bottom: int, dx: int) -> bool:
    band = image[top:bottom, TABLE_BAND[0] + dx : TABLE_BAND[1] + dx]
    dark_rows = (band.max(axis=2) < TABLE_DARK).mean(axis=1) > TABLE_SHARE
    return bool(runs(dark_rows, TABLE_BAND_ROWS, top))


def _empty_marks(
    image: np.ndarray, items: Sequence[ListHeader | WeaponCard | SkillCard | EmptyMark], dx: int
) -> list[EmptyMark]:
    """Return the '無' under each whole header that has no card before the next item."""
    _, up, _, _ = HEADER_BOX
    starts = sorted(item.top + (up if isinstance(item, ListHeader) else 0) for item in items)
    found: list[EmptyMark] = []
    for header in items:
        if not isinstance(header, ListHeader) or header.cut is not None:
            continue
        start = header.top + UNDERLINE[1] + 1
        end = min([top for top in starts if top > header.top + up], default=LIST_BORDER)
        if any(
            isinstance(item, WeaponCard | SkillCard) and start <= item.top < end for item in items
        ):
            continue
        area = image[start:end, NONE_COLUMNS[0] + dx : NONE_COLUMNS[1] + dx]
        if area.shape[0] == 0 or not shows_none(area):
            continue
        mask = ink_mask(ink_score(area))
        rows = np.nonzero(mask.any(axis=1))[0] if mask is not None else np.zeros(0, int)
        if rows.size:
            found.append(EmptyMark(start + int(rows[0]), start + int(rows[-1])))
    return found


def _weapon(image: np.ndarray, top: int, bottom: int, dx: int, unmatched: list[str]) -> WeaponCard:
    columns = table_columns(image, top, bottom, dx)
    if columns is None:
        unmatched.extend(f"weapon_skill_list.{name}" for name in ("range", "power", "en"))
        return WeaponCard(top, bottom, None, None, None)
    return WeaponCard(
        top,
        bottom,
        read_range(image, columns["range"], "weapon_skill_list.range", unmatched),
        table_int(read_table_value(image, columns["power"], "weapon_skill_list.power", unmatched)),
        table_int(read_table_value(image, columns["en"], "weapon_skill_list.en", unmatched)),
    )


def table_columns(image: np.ndarray, top: int, bottom: int, dx: int) -> dict[str, Box] | None:
    """Return the value box of each column of the card table, or None when the card shows
    no table with a known count of columns."""
    band = image[top:bottom, TABLE_BAND[0] + dx : TABLE_BAND[1] + dx]
    dark_rows = (band.max(axis=2) < TABLE_DARK).mean(axis=1) > TABLE_SHARE
    left = max(0, CARD_COLUMNS[0] + dx)
    right = min(image.shape[1], CARD_COLUMNS[1] + dx)
    kernel = np.ones((1, TABLE_CLOSE_WIDTH), np.uint8)
    for first, last in runs(dark_rows, TABLE_BAND_ROWS, top):
        strip = image[first : last + 1, left:right]
        dark = (strip.max(axis=2) < TABLE_DARK).astype(np.uint8)
        closed = cv2.morphologyEx(dark, cv2.MORPH_CLOSE, kernel)
        count, _, stats, _ = cv2.connectedComponentsWithStats(closed, connectivity=8)
        pieces = [
            (
                left + int(stats[index, cv2.CC_STAT_LEFT]),
                left + int(stats[index, cv2.CC_STAT_LEFT] + stats[index, cv2.CC_STAT_WIDTH]),
            )
            for index in range(1, count)
            if int(stats[index, cv2.CC_STAT_WIDTH]) >= TABLE_PIECE_MIN_WIDTH
            and int(stats[index, cv2.CC_STAT_HEIGHT]) >= TABLE_BAND_ROWS
        ]
        if not pieces:
            continue
        bar_left = min(piece[0] for piece in pieces)
        bar_right = max(piece[1] for piece in pieces)
        names = image[first : last + 1, bar_left:bar_right]
        centers = column_centers((names.min(axis=2) > NAME_WHITE), bar_left)
        if len(centers) == len(COLUMNS_WITH_AMMO):
            keys = COLUMNS_WITH_AMMO
        elif len(centers) == len(COLUMNS):
            keys = COLUMNS
        else:
            continue
        edges = [bar_left]
        edges += [(a + b) // 2 for a, b in zip(centers, centers[1:])]
        edges.append(bar_right)
        up, down = VALUE_ROWS
        return {
            key: (edges[index], last + up, edges[index + 1], last + down)
            for index, key in enumerate(keys)
        }
    return None


def column_centers(mask: np.ndarray, x0: int) -> list[int]:
    """Return the center column of each group of marked columns."""
    columns = np.nonzero(mask.any(axis=0))[0]
    centers: list[int] = []
    start = previous = None
    for column in columns.tolist():
        if start is None or previous is None:
            start = previous = column
            continue
        if column - previous > NAME_GAP:
            centers.append(x0 + (start + previous) // 2)
            start = column
        previous = column
    if start is not None and previous is not None:
        centers.append(x0 + (start + previous) // 2)
    return centers


# A horizontal dash ('-') in a weapon table cell (such as a supply weapon's POWER) is too
# short to match digit templates, so read_table_value recognizes its single bar shape first.
DASH_MIN_AREA = 6
DASH_MIN_WIDTH = 5
DASH_MAX_WIDTH = 18
DASH_MIN_HEIGHT = 2
DASH_MAX_HEIGHT = 6
DASH_FILL = 0.7
# The line between two columns can stand inside the edge of a cell (run 20261224-022207). It
# goes through the bottom of the cell, and a digit is at least 7 pixels wide.
COLUMN_LINE_WIDTH = 3


def _cell_mask(image: np.ndarray, box: Box) -> np.ndarray | None:
    """Return the ink of a table cell without the line between two columns, or None."""
    mask = ink_mask(ink_score(crop(image, box)))
    if mask is None:
        return None
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    for index in range(1, count):
        _, top, width, height = (int(value) for value in stats[index, :4])
        if width <= COLUMN_LINE_WIDTH and top + height == mask.shape[0]:
            mask[labels == index] = 0
    return mask if mask.any() else None


def read_table_value(
    image: np.ndarray, box: Box, name: str, unmatched: list[str], split: bool = True
) -> str | None:
    """Read a weapon table value as text: digits, '-', or digits and '%'. A '%' is wider than a
    digit, so a value with '%' is read with 'split' False."""
    mask = _cell_mask(image, box)
    if mask is None:
        return None
    if _is_dash(mask):
        return "-"
    labels = read_glyphs(mask, "weapon", split)
    if labels is None:
        unmatched.append(name)
        return None
    return "".join({"dash": "-", "percent": "%"}.get(label, label) for label in labels)


def _is_dash(mask: np.ndarray) -> bool:
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    parts = [
        (int(width), int(height), int(area))
        for _, _, width, height, area in stats[1:count]
        if area >= DASH_MIN_AREA
    ]
    if len(parts) != 1:
        return False
    width, height, area = parts[0]
    return (
        width >= 2 * height
        and DASH_MIN_HEIGHT <= height <= DASH_MAX_HEIGHT
        and DASH_MIN_WIDTH <= width <= DASH_MAX_WIDTH
        and area / (width * height) >= DASH_FILL
    )


def read_range(image: np.ndarray, box: Box, name: str, unmatched: list[str]) -> str | None:
    """Read 'MAP', a range such as '1-2', or one range such as '1'.

    The dash is lower than half of a digit, so the glyph boxes drop it. A wide gap between
    two digits marks it.
    """
    mask = _cell_mask(image, box)
    if mask is None:
        return None
    glyphs = glyph_boxes(mask, split=False)
    labels = [_label(glyph_image(mask, glyph), "weapon") for glyph in glyphs]
    if labels == ["M", "A", "P"]:
        return "MAP"
    if not labels or not all(label is not None and label.isdigit() for label in labels):
        unmatched.append(name)
        return None
    tallest = max(bottom - top for _, top, _, bottom in glyphs)
    text = str(labels[0])
    for previous, glyph, label in zip(glyphs, glyphs[1:], labels[1:], strict=False):
        text += ("-" if glyph[0] - previous[2] > RANGE_GAP * tallest else "") + str(label)
    return text


def table_int(text: str | None) -> int | None:
    if text is None:
        return None
    # Non-attack supply weapons display '-' for power and carry power 0 in battle data.
    if text == "-":
        return 0
    digits = text.removesuffix("%")
    return int(digits) if digits.isdigit() else None


def _skill(image: np.ndarray, top: int, bottom: int, dx: int, unmatched: list[str]) -> SkillCard:
    left, up, right, down = TITLE
    title_box = (left + dx, top + up, right + dx, top + down)
    level, name_right = read_level(image, title_box, unmatched)
    name = image[title_box[1] : title_box[3], title_box[0] : name_right]
    left, up, right, down = DESCRIPTION
    description = image[top + up : bottom + down, left + dx : right + dx]
    return SkillCard(
        top,
        bottom,
        level,
        _sp(image, top, bottom, dx, unmatched),
        TextImage(name.copy()),
        TextImage(description.copy()),
        locked=_is_locked(image, skill_icon(image, top, bottom, dx)),
    )


def read_level(
    image: np.ndarray, box: Box, unmatched: list[str], field: str = "weapon_skill_list.level"
) -> tuple[int | None, int]:
    """Read 'LV' and the digits at the end of the title. Return the level and the right edge
    of the name; the name is the whole title when the title has no level."""
    mask = ink_mask(ink_score(crop(image, box)))
    if mask is None:
        return None, box[2]
    glyphs = glyph_boxes(mask, split=False)
    labels = [_label(glyph_image(mask, glyph), "skill") for glyph in glyphs]
    try:
        start = max(
            index for index in range(len(labels) - 1) if labels[index : index + 2] == ["L", "V"]
        )
    except ValueError:
        return None, box[2]
    digits = labels[start + 2 :]
    if not digits or not all(label is not None and label.isdigit() for label in digits):
        unmatched.append(field)
        return None, _name_right(glyphs, start, box)
    return int("".join(label for label in digits if label is not None)), _name_right(
        glyphs, start, box
    )


def _name_right(glyphs: Sequence[Box], end: int, box: Box) -> int:
    if end == 0:
        return box[0]
    return box[0] + glyphs[end - 1][2] + LEVEL_GAP


def _label(glyph: np.ndarray, font: str) -> str | None:
    return best_label(glyph, templates(font))


def skill_icon(image: np.ndarray, top: int, bottom: int, dx: int) -> Box | None:
    """Return the box of the round skill icon between the card edge and the title, or None."""
    start = max(0, CARD_COLUMNS[0] + dx)
    card = np.abs(image[top:bottom].astype(np.int32) - np.array(CARD)).sum(axis=2)
    edge = next(
        (
            x
            for x in range(start, start + CARD_EDGE_REACH)
            if (card[:, x] <= CARD_TOLERANCE).mean() > CARD_SHARE
        ),
        None,
    )
    if edge is None:
        return None
    not_card = (card[:, edge : TITLE[0] + dx] > CARD_TOLERANCE).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(not_card, connectivity=8)
    best: tuple[float, Box] | None = None
    for index in range(1, count):
        x, y, width, height = (int(value) for value in stats[index, :4])
        if width < ICON_MIN_SIZE or height < ICON_MIN_SIZE:
            continue
        shape = (labels[y : y + height, x : x + width] == index).astype(np.uint8)
        found = _disc(shape) or _disc_under_padlock(shape)
        if found is None:
            continue
        share, (left, up, right, down) = found
        if best is None or share > best[0]:
            best = (share, (edge + x + left, top + y + up, edge + x + right, top + y + down))
    return None if best is None else best[1]


def _round_share(shape: np.ndarray, width: int) -> float:
    """Return how well the rows of the shape match a disc that starts at the first row."""
    radius = width / 2
    rows, columns = np.mgrid[0 : min(width, shape.shape[0]), 0:width]
    disc = (columns + 0.5 - radius) ** 2 + (rows + 0.5 - radius) ** 2 <= radius**2
    inside = shape[:width] > 0
    return float((inside & disc).sum() / (inside | disc).sum())


def _disc(shape: np.ndarray) -> tuple[float, Box] | None:
    height, width = shape.shape
    if height < width:
        return None
    share = _round_share(shape, width)
    return (share, (0, 0, width, height)) if share >= ICON_ROUND else None


def _disc_under_padlock(shape: np.ndarray) -> tuple[float, Box] | None:
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (PADLOCK_OPENING, PADLOCK_OPENING))
    pad = PADLOCK_OPENING
    bordered = cv2.copyMakeBorder(shape, pad, pad, pad, pad, cv2.BORDER_CONSTANT)
    opened = cv2.morphologyEx(bordered, cv2.MORPH_OPEN, kernel)
    left, up, width, height = cv2.boundingRect(opened)
    if width == 0 or not OPENED_HEIGHT[0] * width <= height <= OPENED_HEIGHT[1] * width:
        return None
    share = _round_share(opened[up : up + height, left : left + width], width)
    if share < ICON_ROUND:
        return None
    left, up = left - pad, up - pad
    return share, (left, up, left + width, shape.shape[0])


def _is_locked(image: np.ndarray, icon: Box | None) -> bool | None:
    if icon is None:
        return None
    left, top, right, _ = icon
    # The corners of the box show the light card, so only the inside of the disc counts.
    inset = (right - left) // 6
    inside = crop(image, (left + inset, top + inset, right - inset, top + right - left - inset))
    return float(inside.max(axis=2).mean()) < LOCKED_BRIGHTNESS


def _sp(image: np.ndarray, top: int, bottom: int, dx: int, unmatched: list[str]) -> int | None:
    """Read 'SP' and the digits on the lower rim of the skill icon.

    The digit 5 of this font is close to the letter S, so the glyphs after 'SP' are read only
    against the digits.
    """
    icon = skill_icon(image, top, bottom, dx)
    if icon is None:
        return None
    ix0, iy0, ix1, iy1 = icon
    radius = (ix1 - ix0) / 2
    area = crop(image, (ix0, round(iy0 + radius + SP_BELOW * radius), ix1, iy1 + BORDER_ROWS))
    brightness = area.min(axis=2)
    _, labels, _, _ = cv2.connectedComponentsWithStats(
        (brightness >= SP_LIGHT).astype(np.uint8), connectivity=8
    )
    white = np.unique(labels[brightness >= SP_WHITE])
    mask = (np.isin(labels, white[white > 0]) * 255).astype(np.uint8)
    glyphs = glyph_boxes(mask)
    font = templates("sp")
    letters = {label: font[label] for label in ("S", "P")}
    digits = {label: image for label, image in font.items() if label.isdigit()}
    if len(glyphs) < 3:
        return None
    if [best_label(glyph_image(mask, glyph), letters) for glyph in glyphs[:2]] != ["S", "P"]:
        return None
    read = [best_label(glyph_image(mask, glyph), digits) for glyph in glyphs[2:]]
    if not all(label is not None for label in read):
        unmatched.append("weapon_skill_list.sp")
        return None
    return int("".join(label for label in read if label is not None))


def best_label(glyph: np.ndarray, choices: dict[str, np.ndarray]) -> str | None:
    label, score = max(
        ((label, similarity(glyph, template)) for label, template in choices.items()),
        key=lambda item: item[1],
    )
    return label if score >= GLYPH_SCORE else None


def _view(image: np.ndarray, dx: int) -> np.ndarray:
    gray = cv2.cvtColor(image[LIST_TOP:LIST_BOTTOM], cv2.COLOR_BGR2GRAY)
    return np.ascontiguousarray(gray[:, VIEW_COLUMNS[0] + dx : VIEW_COLUMNS[1] + dx])
