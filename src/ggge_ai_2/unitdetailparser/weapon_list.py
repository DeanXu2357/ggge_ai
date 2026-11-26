from __future__ import annotations

from collections.abc import Sequence

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.contract import (
    ListHeader,
    ListSection,
    SkillCard,
    TextImage,
    WeaponCard,
    WeaponSkillList,
)
from ggge_ai_2.unitdetailparser.glyphs import (
    Box,
    crop,
    glyph_boxes,
    glyph_image,
    ink_mask,
    ink_score,
    GLYPH_SCORE,
    read_glyphs,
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
# A row is a panel row, a card row or a shadow row when this share of the band has the color.
PANEL_SHARE = 0.85
CARD_SHARE = 0.5
SHADOW_SHARE = 0.7
PANEL_TOLERANCE = 18
CARD_TOLERANCE = 20
SHADOW_TOLERANCE = 30
SHADOW_ROWS = 3
# The blue bar at the left of a header, and the blue bar at the right of a weapon card.
HEADER_BAR_X = 790
WEAPON_BAR = (2012, 2020)
BLUE_LEAD = 90
WEAPON_BLUE_LEAD = 120
# A bar that the list edge cuts is shorter.
HEADER_BAR_ROWS = 25
# The header template holds the bar, the icon and the word, from the top of the bar.
HEADER_BOX = (-3, -4, 117, 33)
HEADER_SCORE = 0.8
# The table of a weapon card: a dark band with the white column names, and under it a row
# with one value centered under each name.
TABLE_BAND = (1117, 1917)
TABLE_DARK = 200
TABLE_SHARE = 0.6
TABLE_NAMES = (917, 2007)
NAME_WHITE = 225
NAME_GAP = 14
VALUE_ROWS = (3, 37)
COLUMNS_WITH_AMMO = ("level", "range", "power", "en", "hit", "critical", "ammo")
COLUMNS = COLUMNS_WITH_AMMO[:-1]
VIEW_COLUMNS = (817, 1997)
# The gap of the dash between the two ranges, in glyph heights. Two digits of one number
# stand closer.
RANGE_GAP = 0.6
# A skill card: the title line from its left end, the SP cost on the lower rim of the icon,
# and the description under the title. The rows are offsets from the top of the card.
TITLE = (947, 15, 1700, 52)
SP = (834, 146, 892, 178)
# The SP text is white on the dark rim of the icon. The panel next to the rim is a light
# gray with a low red channel, so only a higher floor keeps the panel out.
SP_WHITE = 233
DESCRIPTION = (937, 58, 2007, -6)
# A gap of this many columns ends the name before the level.
LEVEL_GAP = 12


def read_weapon_skill_list(image: np.ndarray, unmatched: list[str], dx: int = 0) -> WeaponSkillList:
    rows = _rows(image, dx)
    headers = _headers(image, dx)
    weapons: list[WeaponCard] = []
    skills: list[SkillCard] = []
    for top, bottom in _whole_cards(rows, headers):
        if _is_weapon(image, top, bottom, dx):
            weapons.append(_weapon(image, top, bottom, dx, unmatched))
        else:
            skills.append(_skill(image, top, bottom, dx, unmatched))
    return WeaponSkillList(
        headers=tuple(header for header, _ in headers),
        weapons=tuple(weapons),
        skills=tuple(skills),
        view=_view(image, dx),
    )


def _share(band: np.ndarray, color: tuple[int, int, int], tolerance: int) -> np.ndarray:
    return (np.abs(band - np.array(color)).sum(axis=2) <= tolerance).mean(axis=1)


class _Rows:
    def __init__(self, image: np.ndarray, dx: int) -> None:
        band = image[LIST_TOP:LIST_BOTTOM, BAND[0] + dx : BAND[1] + dx].astype(np.int32)
        self.panel = _share(band, PANEL, PANEL_TOLERANCE) > PANEL_SHARE
        self.card = _share(band, CARD, CARD_TOLERANCE) > CARD_SHARE
        self.shadow = _share(band, SHADOW, SHADOW_TOLERANCE) > SHADOW_SHARE


def _rows(image: np.ndarray, dx: int) -> _Rows:
    return _Rows(image, dx)


def _runs(mask: np.ndarray, least: int) -> list[tuple[int, int]]:
    """Return the runs of True as (first, last) frame rows."""
    found: list[tuple[int, int]] = []
    start: int | None = None
    for index, value in enumerate([*mask.tolist(), False]):
        if value and start is None:
            start = index
        if not value and start is not None:
            if index - start >= least:
                found.append((LIST_TOP + start, LIST_TOP + index - 1))
            start = None
    return found


def _headers(image: np.ndarray, dx: int) -> list[tuple[ListHeader, int]]:
    """Return each whole header with the last row of its bar."""
    column = image[LIST_TOP:LIST_BOTTOM, HEADER_BAR_X + dx].astype(np.int32)
    bar = (column[:, 0] - column[:, 2] > BLUE_LEAD) & (column[:, 0] > 150)
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    found: list[tuple[ListHeader, int]] = []
    for top, last in _runs(bar, HEADER_BAR_ROWS):
        left, up, right, down = HEADER_BOX
        x = HEADER_BAR_X + dx
        patch = gray[top + up : top + down, x + left : x + right]
        section, score = max(
            (
                (ListSection(name), similarity(patch, template))
                for name, template in templates("header").items()
            ),
            key=lambda item: item[1],
        )
        if score >= HEADER_SCORE:
            found.append((ListHeader(section, top), last))
    return found


def _whole_cards(rows: _Rows, headers: Sequence[tuple[ListHeader, int]]) -> list[tuple[int, int]]:
    """Return the first and the last row of each card that the frame shows whole.

    The bottom of a card is the row above its shadow. Its top is the first card row after
    the shadow of the card above, after a header, or after panel rows at the list top.
    """
    bounds = sorted(
        [(first, last, True) for first, last in _runs(rows.shadow, SHADOW_ROWS)]
        + [(header.top, last, False) for header, last in headers]
    )
    cards: list[tuple[int, int]] = []
    start = LIST_TOP
    # The top of the first card shows when panel rows stand between the list top and it.
    seen = False
    for first, last, is_shadow in bounds:
        if is_shadow:
            top = _first_card_row(rows, start, first)
            if top is not None and (seen or _panel_above(rows, top)):
                cards.append((top, first - 1))
        start, seen = last + 1, True
    return cards


def _first_card_row(rows: _Rows, start: int, stop: int) -> int | None:
    for row in range(start, stop):
        if rows.card[row - LIST_TOP]:
            return row
    return None


def _panel_above(rows: _Rows, top: int) -> bool:
    return bool(rows.panel[: top - LIST_TOP].sum() >= SHADOW_ROWS)


def _is_weapon(image: np.ndarray, top: int, bottom: int, dx: int) -> bool:
    bar = image[top:bottom, WEAPON_BAR[0] + dx : WEAPON_BAR[1] + dx].astype(np.int32)
    return bool(((bar[..., 0] - bar[..., 2]) > WEAPON_BLUE_LEAD).any())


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
    dark = (band.max(axis=2) < TABLE_DARK).mean(axis=1) > TABLE_SHARE
    runs = [(first - LIST_TOP + top, last - LIST_TOP + top) for first, last in _runs(dark, 20)]
    if not runs:
        return None
    first, last = runs[0]
    names = image[first:last, TABLE_NAMES[0] + dx : TABLE_NAMES[1] + dx]
    centers = column_centers((names.min(axis=2) > NAME_WHITE), TABLE_NAMES[0] + dx)
    if len(centers) == len(COLUMNS_WITH_AMMO):
        keys = COLUMNS_WITH_AMMO
    elif len(centers) == len(COLUMNS):
        keys = COLUMNS
    else:
        return None
    edges = [TABLE_NAMES[0] + dx]
    edges += [(a + b) // 2 for a, b in zip(centers, centers[1:])]
    edges.append(TABLE_NAMES[1] + dx)
    up, down = VALUE_ROWS
    return {
        key: (edges[index], last + up, edges[index + 1], last + down)
        for index, key in enumerate(keys)
    }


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


def read_table_value(
    image: np.ndarray, box: Box, name: str, unmatched: list[str], split: bool = True
) -> str | None:
    """Read a weapon table value as text: digits, or digits and '%'. A '%' is wider than a
    digit, so a value with '%' is read with 'split' False."""
    mask = ink_mask(ink_score(crop(image, box)))
    if mask is None:
        return None
    labels = read_glyphs(mask, "weapon", split)
    if labels is None:
        unmatched.append(name)
        return None
    return "".join({"dash": "-", "percent": "%"}.get(label, label) for label in labels)


def read_range(image: np.ndarray, box: Box, name: str, unmatched: list[str]) -> str | None:
    """Read 'MAP', a range such as '1-2', or one range such as '1'.

    The dash is lower than half of a digit, so the glyph boxes drop it. A wide gap between
    two digits marks it.
    """
    mask = ink_mask(ink_score(crop(image, box)))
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
    digits = text.removesuffix("%")
    return int(digits) if digits.isdigit() else None


def _skill(image: np.ndarray, top: int, bottom: int, dx: int, unmatched: list[str]) -> SkillCard:
    left, up, right, down = TITLE
    title_box = (left + dx, top + up, right + dx, top + down)
    level, name_right = _level(image, title_box, unmatched)
    name = image[title_box[1] : title_box[3], title_box[0] : name_right]
    left, up, right, down = DESCRIPTION
    description = image[top + up : bottom + down, left + dx : right + dx]
    return SkillCard(
        top,
        bottom,
        level,
        _sp(image, top, dx, unmatched),
        TextImage(name.copy()),
        TextImage(description.copy()),
    )


def _level(image: np.ndarray, box: Box, unmatched: list[str]) -> tuple[int | None, int]:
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
        return None, _name_right(glyphs, len(glyphs), box)
    digits = labels[start + 2 :]
    if not digits or not all(label is not None and label.isdigit() for label in digits):
        unmatched.append("weapon_skill_list.level")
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


def _sp(image: np.ndarray, top: int, dx: int, unmatched: list[str]) -> int | None:
    """Read 'SP' and the digits after it. A card without the two letters has no SP cost.

    The digit 5 of this font is close to the letter S, so the glyphs after 'SP' are read only
    against the digits.
    """
    left, up, right, down = SP
    area = crop(image, (left + dx, top + up, right + dx, top + down))
    mask = ((area.min(axis=2) >= SP_WHITE) * 255).astype(np.uint8)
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
