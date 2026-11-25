from __future__ import annotations

import numpy as np

from ggge_ai_2.unitdetailparser.contract import (
    MechParameters,
    Parameter,
    ParameterKind,
    PilotParameters,
)
from ggge_ai_2.unitdetailparser.glyphs import (
    Box,
    crop,
    ink_mask,
    ink_score,
    read_glyphs,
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
    mask = ink_mask(ink_score(crop(image, box)))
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


def read_total_power(image: np.ndarray, unmatched: list[str], dx: int = 0) -> int | None:
    return read_number(image, _shift(TOTAL_POWER, dx), "power", "total_power", unmatched)


def read_mech_parameters(image: np.ndarray, unmatched: list[str], dx: int = 0) -> MechParameters:
    read = {
        name: read_parameter(
            image, row_box(MECH_ROWS, name, dx), f"mech_parameters.{name}", unmatched
        )
        for name in MECH_ROWS
    }
    level = read_number(image, _shift(MECH_LEVEL, dx), "card", "mech_parameters.level", unmatched)
    return MechParameters(level=level, **read)


def read_pilot_parameters(image: np.ndarray, unmatched: list[str], dx: int = 0) -> PilotParameters:
    read = {
        name: read_parameter(
            image, row_box(PILOT_ROWS, name, dx), f"pilot_parameters.{name}", unmatched
        )
        for name in PILOT_ROWS
    }
    level = read_number(image, _shift(PILOT_LEVEL, dx), "card", "pilot_parameters.level", unmatched)
    return PilotParameters(level=level, **read)
