from __future__ import annotations

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.contract import (
    DamageType,
    GridCell,
    GridMark,
    RangeGrid,
    TextImage,
    WeaponCategory,
    WeaponInfoReading,
)
from ggge_ai_2.unitdetailparser.glyphs import (
    Box,
    crop,
    glyph_boxes,
    glyph_image,
    ink_mask,
    ink_score,
    similarity,
    templates,
)
from ggge_ai_2.unitdetailparser.weapon_list import (
    best_label,
    column_centers,
    table_int,
    read_range,
    read_table_value,
)

# The places are in pixels of the labeled frame v2tab20261126-info-w1; 'dx' moves them sideways.
NAME = (305, 136, 1060, 178)
DAMAGE = (1060, 140, 1330, 178)
# The table: a dark band with the white column names, and one value centered under each name.
TABLE_NAMES = (460, 1300)
TABLE_BAND_ROWS = (267, 303)
VALUE_ROWS = (306, 356)
NAME_WHITE = 225
COLUMNS_WITH_AMMO = ("range", "power", "en", "hit", "critical", "ammo")
COLUMNS = COLUMNS_WITH_AMMO[:-1]
# The level is white text on the bottom of the weapon icon.
LEVEL = (355, 300, 420, 334)
LEVEL_WHITE = 235
# The EX badge is a purple disc on the top right of the icon.
EX = (355, 205, 450, 265)
EX_PIXELS = 50
# The chip row starts with either '武器類型' (attack categories) or '補給類型' (supply weapon).
CATEGORY_LABEL = (455, 210, 605, 252)
# Each chip holds a colored icon at its left: gold for 射擊, red for 格鬥, purple for 覺醒.
CHIP_ICONS = (611, 788, 963, 1138)
CHIP_ICON_WIDTH = 37
CHIP_ROWS = (212, 248)
CHIP_SATURATION = 60
CHIP_VALUE = 80
CHIP_SHARE = 0.3
GOLD, RED_LOW, RED_HIGH, PURPLE = (10, 35), 10, 165, (100, 150)
# The 目標 row shows on a map weapon only: the label at the left and the value at the right.
TARGET_LABEL = (460, 376, 570, 420)
TARGET_VALUE = (1200, 376, 1300, 420)
# The section headers stand in the left column. 武裝效果 has a fixed place.
HEADERS = (300, 430, 480, 930)
HEADER_SCORE = 0.8
TEXT = (305, 1325)
TEXT_PAD = 10
TEXT_BOTTOM = 925
WORD_SCORE = 0.8
# The ink of a '無' area is one glyph: an area with more ink is text.
NONE_SIZE = 1.5
# A thin or a long part of the ink is a rule of the page, not a glyph.
RULE_HEIGHT = 4
RULE_WIDTH = 120
# The two labeled '無' score 0.74 against each other, and the other sections at most 0.18.
NONE_SCORE = 0.6
# Ink wider than this outside the brackets and the known words is an unknown damage type.
UNKNOWN_WORD = 15
# A wider gap ends the damage text; other ink of the page can stand further right.
TEXT_GAP = 40
GRID = (1392, 187, 1985, 780)
GRID_SIZES = (5, 7, 9, 11, 13, 15, 17, 19)
# A cell inside this share of its side is the fill; the grid lines and the borders stay out.
CELL_INSET = 0.15
# The icons on unfilled cells are dark navy, about (128, 64, 32) in BGR; on a filled cell
# (such as a self-centered map weapon's cyan EFFECT origin) the same icon is drawn in white.
ICON_DARK = 160
ICON_WHITE = 240
FILL_LIGHT = 170
# The 效果範圍 fill is cyan, about (250, 240, 125). An empty cell has a red channel above 200.
EFFECT_RED = 200
# The chevrons of a move path are a lighter cyan, about (251, 245, 188), on the 效果範圍 fill.
# They cover about half of a path cell.
MOVE_RED = 160
MOVE_SHARE = 0.2
ICON_SHARE = 0.04
ICON_SIZE = 24
ICON_SCORE = 0.5


def read_weapon_info(image: np.ndarray, unmatched: list[str], dx: int = 0) -> WeaponInfoReading:
    values = _table(image, dx, unmatched)
    headers = _headers(image, dx)
    effect_top = headers.get("effect")
    core_top = headers.get("core")
    limit_top = headers.get("limit")
    effect_end = core_top if core_top is not None else limit_top
    return WeaponInfoReading(
        level=_level(image, dx, unmatched),
        ex=_ex(image, dx),
        categories=_categories(image, dx),
        range=values.get("range"),
        power=table_int(values.get("power")),
        en=table_int(values.get("en")),
        hit=table_int(values.get("hit")),
        critical=table_int(values.get("critical")),
        ammo=table_int(values.get("ammo")),
        damage_types=_damage_types(image, dx, unmatched),
        target=_target(image, dx, unmatched),
        grid=read_grid(image, dx),
        name=TextImage(crop(image, _shift(NAME, dx)).copy()),
        effect=_text(image, dx, effect_top, effect_end),
        core=None if core_top is None else _text(image, dx, core_top, limit_top),
        limit=None if limit_top is None else _text(image, dx, limit_top, None),
    )


def _shift(box: Box, dx: int) -> Box:
    left, top, right, bottom = box
    return (left + dx, top, right + dx, bottom)


def _table(image: np.ndarray, dx: int, unmatched: list[str]) -> dict[str, str | None]:
    left, right = TABLE_NAMES[0] + dx, TABLE_NAMES[1] + dx
    names = image[TABLE_BAND_ROWS[0] : TABLE_BAND_ROWS[1], left:right]
    centers = column_centers(names.min(axis=2) > NAME_WHITE, left)
    if len(centers) == len(COLUMNS_WITH_AMMO):
        keys = COLUMNS_WITH_AMMO
    elif len(centers) == len(COLUMNS):
        keys = COLUMNS
    else:
        unmatched.append("weapon_info.table")
        return {}
    edges = [left, *((a + b) // 2 for a, b in zip(centers, centers[1:])), right]
    top, bottom = VALUE_ROWS
    values: dict[str, str | None] = {}
    for index, key in enumerate(keys):
        box = (edges[index], top, edges[index + 1], bottom)
        name = f"weapon_info.{key}"
        if key == "range":
            values[key] = read_range(image, box, name, unmatched)
        elif key in ("hit", "critical"):
            values[key] = read_table_value(image, box, name, unmatched, split=False)
        else:
            values[key] = read_table_value(image, box, name, unmatched)
    return values


def _level(image: np.ndarray, dx: int, unmatched: list[str]) -> int | None:
    area = crop(image, _shift(LEVEL, dx))
    mask = ((area.min(axis=2) >= LEVEL_WHITE) * 255).astype(np.uint8)
    if not mask.any():
        return None
    glyphs = glyph_boxes(mask, split=False)
    font = templates("info")
    letters = {label: font[label] for label in ("L", "V")}
    digits = {label: image for label, image in font.items() if label.isdigit()}
    if len(glyphs) < 3:
        return None
    if [best_label(glyph_image(mask, glyph), letters) for glyph in glyphs[:2]] != ["L", "V"]:
        return None
    read = [best_label(glyph_image(mask, glyph), digits) for glyph in glyphs[2:]]
    if not all(label is not None for label in read):
        unmatched.append("weapon_info.level")
        return None
    return int("".join(label for label in read if label is not None))


def _ex(image: np.ndarray, dx: int) -> bool:
    area = crop(image, _shift(EX, dx)).astype(np.int32)
    purple = (area[..., 0] > 150) & (area[..., 2] > 120) & (area[..., 1] < 100)
    return bool(purple.sum() >= EX_PIXELS)


def _categories(image: np.ndarray, dx: int) -> frozenset[WeaponCategory] | None:
    label = ink_mask(ink_score(crop(image, _shift(CATEGORY_LABEL, dx))))
    if label is None:
        return None
    hits = _word_hits(label, "categorylabel")
    if any(word == "補給類型" for word, _, _ in hits):
        return frozenset()
    if not any(word == "武器類型" for word, _, _ in hits):
        return None
    found: set[WeaponCategory] = set()
    for left in CHIP_ICONS:
        box = (left + dx, CHIP_ROWS[0], left + dx + CHIP_ICON_WIDTH, CHIP_ROWS[1])
        hsv = cv2.cvtColor(crop(image, box), cv2.COLOR_BGR2HSV)
        colored = (hsv[..., 1] > CHIP_SATURATION) & (hsv[..., 2] > CHIP_VALUE)
        if colored.mean() < CHIP_SHARE:
            break
        hue = int(np.median(hsv[..., 0][colored]))
        if GOLD[0] <= hue <= GOLD[1]:
            found.add(WeaponCategory.RANGED)
        elif hue < RED_LOW or hue > RED_HIGH:
            found.add(WeaponCategory.MELEE)
        elif PURPLE[0] <= hue <= PURPLE[1]:
            found.add(WeaponCategory.AWAKEN)
        else:
            return None
    return frozenset(found) if found else None


def _word_hits(mask: np.ndarray, font: str) -> list[tuple[str, int, int]]:
    """Return each word of the font that the mask holds, with its left and right column."""
    hits: list[tuple[str, int, int]] = []
    for word, template in templates(font).items():
        if template.shape[0] > mask.shape[0] or template.shape[1] > mask.shape[1]:
            continue
        scores = cv2.matchTemplate(mask, template, cv2.TM_CCOEFF_NORMED)
        while True:
            _, score, _, (x, _) = cv2.minMaxLoc(scores)
            if score < WORD_SCORE:
                break
            hits.append((word, x, x + template.shape[1]))
            scores[:, max(0, x - template.shape[1] // 2) : x + template.shape[1] // 2 + 1] = -1
    return hits


def _damage_types(image: np.ndarray, dx: int, unmatched: list[str]) -> frozenset[DamageType] | None:
    area = crop(image, _shift(DAMAGE, dx))
    if text_ink(area) is None:
        return frozenset()
    mask = ink_mask(ink_score(area))
    if mask is None:
        return frozenset()
    hits = _word_hits(mask, "dmgword")
    glyphs = glyph_boxes(mask, split=False)
    text = glyphs[:1]
    for glyph in glyphs[1:]:
        if glyph[0] - text[-1][2] > TEXT_GAP:
            break
        text.append(glyph)
    # The brackets are the first and the last glyph. The commas between the words drop out
    # of the glyph boxes.
    covered = np.zeros(mask.shape[1], bool)
    for _, left, right in hits:
        covered[left:right] = True
    inner = [glyph for glyph in text[1:-1] if not covered[glyph[0] : glyph[2]].all()]
    if not hits or sum(glyph[2] - glyph[0] for glyph in inner) > UNKNOWN_WORD:
        unmatched.append("weapon_info.damage_types")
        return None
    return frozenset(DamageType(word) for word, _, _ in hits)


def _target(image: np.ndarray, dx: int, unmatched: list[str]) -> str | None:
    label = ink_mask(ink_score(crop(image, _shift(TARGET_LABEL, dx))))
    if label is None or not any(word == "目標" for word, _, _ in _word_hits(label, "targetlabel")):
        return None
    mask = ink_mask(ink_score(crop(image, _shift(TARGET_VALUE, dx))))
    hits = [] if mask is None else _word_hits(mask, "target")
    if len(hits) != 1:
        unmatched.append("weapon_info.target")
        return None
    return hits[0][0]


def _headers(image: np.ndarray, dx: int) -> dict[str, int]:
    """Return the top row of each section header that the page shows."""
    left, top, right, bottom = _shift(HEADERS, dx)
    mask = ink_mask(ink_score(crop(image, (left, top, right, bottom))))
    if mask is None:
        return {}
    found: dict[str, int] = {}
    for name, template in templates("section").items():
        scores = cv2.matchTemplate(mask, template, cv2.TM_CCOEFF_NORMED)
        _, score, _, (_, y) = cv2.minMaxLoc(scores)
        if score >= HEADER_SCORE:
            found[name] = top + y
    return found


def _text(image: np.ndarray, dx: int, header: int | None, end: int | None) -> TextImage:
    """Return the rows between a header and the next header, or the page bottom."""
    section = templates("section")
    height = next(iter(section.values())).shape[0]
    top = (VALUE_ROWS[1] if header is None else header + height) + TEXT_PAD
    bottom = TEXT_BOTTOM if end is None else end - TEXT_PAD
    left, right = TEXT[0] + dx, TEXT[1] + dx
    area = image[top : max(bottom, top + 1), left:right].copy()
    return TextImage(area, shows_none(area))


def shows_none(area: np.ndarray) -> bool:
    """True when the only text of the area is one '無'."""
    template = templates("none").get("無")
    word = text_ink(area)
    if template is None or word is None:
        return False
    height, width = template.shape
    if word.shape[0] > NONE_SIZE * height or word.shape[1] > NONE_SIZE * width:
        return False
    resized = cv2.resize(word, (width, height), interpolation=cv2.INTER_AREA)
    return similarity(resized, template) >= NONE_SCORE


def text_ink(area: np.ndarray) -> np.ndarray | None:
    """Return the ink mask cut to the box around the text, without the rules of the page."""
    mask = ink_mask(ink_score(area))
    if mask is None:
        return None
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    kept = np.zeros_like(mask)
    for index in range(1, count):
        width, height = stats[index, cv2.CC_STAT_WIDTH], stats[index, cv2.CC_STAT_HEIGHT]
        if height >= RULE_HEIGHT and width <= RULE_WIDTH:
            kept[labels == index] = 255
    rows, columns = np.nonzero(kept)
    if rows.size == 0:
        return None
    return kept[rows.min() : rows.max() + 1, columns.min() : columns.max() + 1]


def read_grid(image: np.ndarray, dx: int) -> RangeGrid | None:
    left, top, right, bottom = _shift(GRID, dx)
    area = image[top:bottom, left:right]
    gray = cv2.cvtColor(area, cv2.COLOR_BGR2GRAY).astype(np.float32)
    size = grid_size(gray)
    side = gray.shape[1] / size
    cells: dict[GridCell, frozenset[GridMark]] = {}
    icons = templates("grid")
    for row in range(size):
        for column in range(size):
            inset = CELL_INSET * side
            x0, x1 = round(column * side + inset), round((column + 1) * side - inset)
            y0, y1 = round(row * side + inset), round((row + 1) * side - inset)
            cell = area[y0:y1, x0:x1].astype(np.int32)
            marks = set[GridMark]()
            fill = _fill(cell)
            if fill is not None:
                marks.add(fill)
            if fill is GridMark.EFFECT and _moves(cell):
                marks.add(GridMark.MOVE)
            icon = _icon(cell, icons, fill)
            if icon is not None:
                marks.add(icon)
            if marks:
                cells[(column, row)] = frozenset(marks)
    return RangeGrid(size, cells, _origin(cells))


def grid_size(gray: np.ndarray) -> int:
    """The grid lines are darker than the cells. Pick the size whose lines are darkest."""
    profile = (gray.mean(axis=0) + gray.mean(axis=1)) / 2
    width = profile.shape[0]

    def contrast(size: int) -> float:
        lines = [round(k * width / size) for k in range(1, size)]
        at = [profile[max(0, x - 1) : x + 2].min() for x in lines]
        return float(profile.mean() - np.mean(at))

    return max(GRID_SIZES, key=contrast)


def _fill(cell: np.ndarray) -> GridMark | None:
    light = (cell.max(axis=2) >= FILL_LIGHT) & (cell.min(axis=2) < ICON_WHITE)
    pixels = cell[light]
    if pixels.size == 0:
        return None
    blue, green, red = np.median(pixels, axis=0)
    if blue > 200 and green > 200 and red < EFFECT_RED:
        return GridMark.EFFECT
    if blue - red > 70 and green < 170:
        return GridMark.RANGE
    return None


def _moves(cell: np.ndarray) -> bool:
    blue, green, red = cell[..., 0], cell[..., 1], cell[..., 2]
    path = (blue > 200) & (green > 200) & (red >= MOVE_RED) & (red < EFFECT_RED)
    return bool(path.mean() >= MOVE_SHARE)


def _icon(cell: np.ndarray, icons: dict[str, np.ndarray], fill: GridMark | None) -> GridMark | None:
    candidates = [cell.max(axis=2) < ICON_DARK]
    if fill is not None:
        candidates.append(cell.min(axis=2) >= ICON_WHITE)
    for pixels in candidates:
        if pixels.mean() < ICON_SHARE:
            continue
        mask = cv2.resize(
            (pixels * 255).astype(np.uint8), (ICON_SIZE, ICON_SIZE), interpolation=cv2.INTER_AREA
        )
        label = best_label(mask, icons)
        if label is not None:
            return GridMark.SELECT if label == "select" else GridMark.USE
    return None


def _origin(cells: dict[GridCell, frozenset[GridMark]]) -> GridCell | None:
    uses = [cell for cell, marks in cells.items() if GridMark.USE in marks]
    filled = [cell for cell in uses if cells[cell] & {GridMark.RANGE, GridMark.EFFECT}]
    if len(filled) == 1:
        return filled[0]
    if len(uses) == 1:
        return uses[0]
    return None
