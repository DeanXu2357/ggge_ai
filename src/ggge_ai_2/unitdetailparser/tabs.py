from __future__ import annotations

import numpy as np

from ggge_ai_2.unitdetailparser.contract import (
    MechParameters,
    Parameter,
    ParameterKind,
    PilotParameters,
)
from ggge_ai_2.unitdetailparser.glyphs import (
    GLYPH_SCORE,
    Box,
    contrast_score,
    crop,
    glyph_boxes,
    glyph_image,
    ink_mask,
    read_glyphs,
    similarity,
    templates,
    white_score,
)

# The left column of the three tabs. The numbers end at the right edge of the column.
COLUMN = (612, 744)
MECH_ROWS = {
    "hp": (250, 288),
    "en": (300, 335),
    "movement": (348, 383),
    "attack": (394, 432),
    "defense": (442, 480),
    "mobility": (490, 528),
}
PILOT_ROWS = {
    "ranged": (596, 634),
    "melee": (646, 682),
    "awaken": (693, 730),
    "defense": (741, 778),
    "reaction": (789, 826),
    "sp": (838, 874),
}
TOTAL_POWER: Box = (560, 150, 750, 210)
# The LV line at the bottom of each card. The cards of an enemy have no LV line.
MECH_LEVEL: Box = (340, 498, 476, 532)
PILOT_LEVEL: Box = (340, 852, 476, 886)

MARKS = {"raise": ParameterKind.RAISED_TOTAL, "plus": ParameterKind.BONUS}


def _shift(box: Box, dx: int) -> Box:
    left, top, right, bottom = box
    return (left + dx, top, right + dx, bottom)


def row_box(rows: dict[str, tuple[int, int]], name: str, dx: int = 0) -> Box:
    top, bottom = rows[name]
    return (COLUMN[0] + dx, top, COLUMN[1] + dx, bottom)


def read_parameter(
    image: np.ndarray, box: Box, name: str, unmatched: list[str]
) -> Parameter | None:
    mask = ink_mask(contrast_score(crop(image, box)))
    if mask is None:
        return None
    parameter = _parameter(read_glyphs(mask, "column"))
    if parameter is None:
        unmatched.append(name)
    return parameter


def _parameter(labels: list[str] | None) -> Parameter | None:
    if not labels:
        return None
    kind = MARKS.get(labels[0], ParameterKind.TOTAL)
    digits = labels[1:] if labels[0] in MARKS else labels
    if not digits or not all(label.isdigit() for label in digits):
        return None
    return Parameter(int("".join(digits)), kind)


def read_number(
    image: np.ndarray, box: Box, font: str, name: str, unmatched: list[str]
) -> int | None:
    mask = ink_mask(white_score(crop(image, box)))
    if mask is None:
        return None
    number = _number(read_glyphs(mask, font))
    if number is None:
        unmatched.append(name)
    return number


def _number(labels: list[str] | None) -> int | None:
    if not labels:
        return None
    digits = labels[2:] if labels[:2] == ["L", "V"] else labels
    if not digits or not all(label.isdigit() for label in digits):
        return None
    return int("".join(digits))


def read_card_level(image: np.ndarray, box: Box, name: str, unmatched: list[str]) -> int | None:
    """Locate the white 'LV' prefix inside the card level strip and read the digits after it.

    White highlights of the mech or pilot portrait can leak into the left edge of the strip, so
    we anchor on the matched 'L' and 'V' glyphs instead of assuming every white component in the
    box belongs to the level text. Enemy cards have no 'LV' line and return None without error.
    """
    mask = ink_mask(white_score(crop(image, box)))
    if mask is None:
        return None
    glyphs = glyph_boxes(mask, split=False)
    if len(glyphs) < 3:
        return None
    font = templates("card")
    digits = {label: patch for label, patch in font.items() if label.isdigit()}
    for index in range(len(glyphs) - 2):
        left_glyph, right_glyph = glyphs[index], glyphs[index + 1]
        lv_height = max(left_glyph[3] - left_glyph[1], right_glyph[3] - right_glyph[1])
        if right_glyph[0] - left_glyph[2] > lv_height:
            continue
        if (
            _best_label(glyph_image(mask, left_glyph), font) != "L"
            or _best_label(glyph_image(mask, right_glyph), font) != "V"
        ):
            continue
        tail_mask = mask[:, right_glyph[2] :]
        tail: list[Box] = []
        previous_right = 0
        for glyph in glyph_boxes(tail_mask):
            if glyph[0] - previous_right > lv_height:
                break
            tail.append(glyph)
            previous_right = glyph[2]
        if not tail:
            unmatched.append(name)
            return None
        read = [_best_label(glyph_image(tail_mask, glyph), digits) for glyph in tail]
        if not all(label is not None for label in read):
            unmatched.append(name)
            return None
        return int("".join(label for label in read if label is not None))
    return None


def _best_label(glyph: np.ndarray, bank: dict[str, np.ndarray]) -> str | None:
    label, score = max(
        ((name, similarity(glyph, patch)) for name, patch in bank.items()),
        key=lambda item: item[1],
        default=(None, -1.0),
    )
    return label if score >= GLYPH_SCORE else None


def read_total_power(image: np.ndarray, unmatched: list[str], dx: int = 0) -> int | None:
    return read_number(image, _shift(TOTAL_POWER, dx), "power", "total_power", unmatched)


def read_mech_parameters(image: np.ndarray, unmatched: list[str], dx: int = 0) -> MechParameters:
    read = {
        name: read_parameter(
            image, row_box(MECH_ROWS, name, dx), f"mech_parameters.{name}", unmatched
        )
        for name in MECH_ROWS
    }
    level = read_card_level(image, _shift(MECH_LEVEL, dx), "mech_parameters.level", unmatched)
    return MechParameters(level=level, **read)


def read_pilot_parameters(image: np.ndarray, unmatched: list[str], dx: int = 0) -> PilotParameters:
    read = {
        name: read_parameter(
            image, row_box(PILOT_ROWS, name, dx), f"pilot_parameters.{name}", unmatched
        )
        for name in PILOT_ROWS
    }
    level = read_card_level(image, _shift(PILOT_LEVEL, dx), "pilot_parameters.level", unmatched)
    return PilotParameters(level=level, **read)
