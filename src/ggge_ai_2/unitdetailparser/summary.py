from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from ggge_ai_2.unitdetailparser.contract import (
    MechCondition,
    PilotCondition,
    PilotState,
    TextImage,
    UnitNames,
)
from ggge_ai_2.unitdetailparser.glyphs import (
    GLYPH_MIN_AREA,
    Box,
    crop,
    ink_mask,
    ink_score,
    read_glyphs,
    similarity,
    templates,
    white_score,
)


@dataclass(frozen=True)
class SummaryLayout:
    mech_level: Box | None
    hp: Box
    en: Box
    movement: Box
    pilot_level: Box | None
    sp: Box
    support: Box


# A unit of the player has an LV line at the top of the mech block and of the pilot block,
# so the lines below move down. An enemy unit has no LV line.
ENEMY = SummaryLayout(
    mech_level=None,
    hp=(1205, 152, 1330, 183),
    en=(1205, 215, 1330, 245),
    movement=(1280, 286, 1330, 319),
    pilot_level=None,
    sp=(1960, 215, 2045, 245),
    support=(1830, 283, 2045, 325),
)
PLAYER = SummaryLayout(
    mech_level=(1205, 162, 1330, 192),
    hp=(1205, 219, 1330, 249),
    en=(1205, 282, 1330, 312),
    movement=(1280, 353, 1330, 386),
    pilot_level=(1960, 224, 2045, 255),
    sp=(1960, 282, 2045, 312),
    support=(1830, 348, 2045, 397),
)
# Without the LV line, the blue HP bar fills this strip.
HP_BAR_STRIP: Box = (1130, 188, 1320, 200)
HP_BAR_HUES = (95, 125)
BAR_SATURATION = 120
BAR_VALUE = 150
HP_BAR_SHARE = 0.5

MECH_POWER: Box = (340, 660, 560, 736)
PILOT_POWER: Box = (1385, 660, 1700, 736)
MP: Box = (1780, 610, 1870, 650)
STATE: Box = (1880, 612, 2000, 648)
DAMAGE: Box = (1726, 692, 1984, 725)
CHANCE_STEP: Box = (1830, 180, 2045, 212)

# A name starts 457 to 460 columns (mech) or 1512 to 1514 columns (pilot) from the left
# edge of the frame, and the badges before the mech name end at column 434. The magnifier
# button of a unit of the player stands right of each box.
MECH_NAME: Box = (450, 545, 1235, 592)
PILOT_NAME: Box = (1505, 545, 1950, 592)

# OpenCV hues (0 to 179) of the icons. The support attack icon has a red ring, the support
# defense icon a blue ring, and the chance step icon is an orange disc.
SUPPORT_ATTACK_HUES = ((170, 179), (0, 10))
SUPPORT_DEFENSE_HUES = ((95, 125),)
CHANCE_STEP_HUES = ((8, 22),)
ICON_SATURATION = 120
ICON_VALUE = 120
SUPPORT_ICON_HEIGHT = 30
CHANCE_ICON_HEIGHT = 15
STATE_HUES = (40, 80)
STATE_SATURATION = 100
STATE_VALUE = 120
STATE_SCORE = 0.6
# The damage text is a light gray on a darker gray box: brighter than the middle of the box.
DAMAGE_LIFT = 12


def _shift(box: Box, dx: int) -> Box:
    left, top, right, bottom = box
    return (left + dx, top, right + dx, bottom)


def layout(image: np.ndarray, dx: int = 0) -> SummaryLayout:
    hsv = cv2.cvtColor(crop(image, _shift(HP_BAR_STRIP, dx)), cv2.COLOR_BGR2HSV)
    bar = (
        (hsv[:, :, 0] >= HP_BAR_HUES[0])
        & (hsv[:, :, 0] <= HP_BAR_HUES[1])
        & (hsv[:, :, 1] >= BAR_SATURATION)
        & (hsv[:, :, 2] >= BAR_VALUE)
    )
    return ENEMY if bar.mean() >= HP_BAR_SHARE else PLAYER


def read_unit_names(image: np.ndarray, dx: int = 0) -> UnitNames:
    mech, pilot = (crop(image, _shift(box, dx)).copy() for box in (MECH_NAME, PILOT_NAME))
    return UnitNames(TextImage(mech), TextImage(pilot))


def _digits(labels: list[str] | None) -> int | None:
    if not labels or not all(label.isdigit() for label in labels):
        return None
    return int("".join(labels))


def _dark_number(
    image: np.ndarray, box: Box | None, name: str, unmatched: list[str], dx: int = 0
) -> int | None:
    if box is None:
        return None
    mask = ink_mask(ink_score(crop(image, _shift(box, dx))))
    return None if mask is None else _matched(_digits(read_glyphs(mask, "column")), name, unmatched)


def _power(image: np.ndarray, box: Box, name: str, unmatched: list[str], dx: int = 0) -> int | None:
    mask = ink_mask(white_score(crop(image, _shift(box, dx))))
    return None if mask is None else _matched(_digits(read_glyphs(mask, "power")), name, unmatched)


def _matched[T](value: T | None, name: str, unmatched: list[str]) -> T | None:
    if value is None:
        unmatched.append(name)
    return value


def icon_count(
    image: np.ndarray, box: Box, hues: tuple[tuple[int, int], ...], height: int, dx: int = 0
) -> int:
    """Count the icons of one color. Icons side by side touch, so a wide shape is several
    icons: each icon is about as wide as it is tall."""
    hsv = cv2.cvtColor(crop(image, _shift(box, dx)), cv2.COLOR_BGR2HSV)
    hue = hsv[:, :, 0]
    inside = np.zeros(hue.shape, bool)
    for low, high in hues:
        inside |= (hue >= low) & (hue <= high)
    mask = (inside & (hsv[:, :, 1] >= ICON_SATURATION) & (hsv[:, :, 2] >= ICON_VALUE)).astype(
        np.uint8
    )
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    return sum(round(w / h) for _, _, w, h, _ in stats[1:count] if h >= height)


def read_mp(image: np.ndarray, unmatched: list[str], dx: int = 0) -> tuple[int | None, int | None]:
    mask = ink_mask(white_score(crop(image, _shift(MP, dx))))
    if mask is None:
        return None, None
    labels = read_glyphs(mask, "mp")
    if not labels or labels.count("slash") != 1:
        unmatched.extend(("pilot_condition.mp", "pilot_condition.mp_max"))
        return None, None
    split = labels.index("slash")
    return (
        _matched(_digits(labels[:split]), "pilot_condition.mp", unmatched),
        _matched(_digits(labels[split + 1 :]), "pilot_condition.mp_max", unmatched),
    )


def state_mask(image: np.ndarray, dx: int = 0) -> np.ndarray:
    hsv = cv2.cvtColor(crop(image, _shift(STATE, dx)), cv2.COLOR_BGR2HSV)
    mask = (
        (hsv[:, :, 0] >= STATE_HUES[0])
        & (hsv[:, :, 0] <= STATE_HUES[1])
        & (hsv[:, :, 1] >= STATE_SATURATION)
        & (hsv[:, :, 2] >= STATE_VALUE)
    )
    return (mask * 255).astype(np.uint8)


def read_state(image: np.ndarray, unmatched: list[str], dx: int = 0) -> PilotState | None:
    found = state_mask(image, dx)
    if np.count_nonzero(found) < GLYPH_MIN_AREA:
        return None
    scores = {
        state: similarity(found, template)
        for state in PilotState
        if (template := templates("state").get(state.name.lower())) is not None
    }
    best = max(scores, key=lambda state: scores[state], default=None)
    state = best if best is not None and scores[best] >= STATE_SCORE else None
    return _matched(state, "pilot_condition.state", unmatched)


def damage_mask(image: np.ndarray, dx: int = 0) -> np.ndarray | None:
    value = crop(image, _shift(DAMAGE, dx)).max(axis=2).astype(np.int32)
    return ink_mask(np.clip(value - int(np.median(value)) - DAMAGE_LIFT, 0, None))


def read_damage(image: np.ndarray, unmatched: list[str], dx: int = 0) -> int | None:
    mask = damage_mask(image, dx)
    if mask is None:
        return None
    labels = read_glyphs(mask, "damage", split=False)
    damage = (
        None
        if not labels or "plus" not in labels or labels[-1] != "percent"
        else _digits(labels[labels.index("plus") + 1 : -1])
    )
    return _matched(damage, "pilot_condition.damage", unmatched)


def read_mech_condition(image: np.ndarray, unmatched: list[str], dx: int = 0) -> MechCondition:
    found = layout(image, dx)
    return MechCondition(
        level=_dark_number(image, found.mech_level, "mech_condition.level", unmatched, dx),
        hp=_dark_number(image, found.hp, "mech_condition.hp", unmatched, dx),
        en=_dark_number(image, found.en, "mech_condition.en", unmatched, dx),
        movement=_dark_number(image, found.movement, "mech_condition.movement", unmatched, dx),
        power=_power(image, MECH_POWER, "mech_condition.power", unmatched, dx),
    )


def read_pilot_condition(image: np.ndarray, unmatched: list[str], dx: int = 0) -> PilotCondition:
    found = layout(image, dx)
    mp, mp_max = read_mp(image, unmatched, dx)
    return PilotCondition(
        level=_dark_number(image, found.pilot_level, "pilot_condition.level", unmatched, dx),
        sp=_dark_number(image, found.sp, "pilot_condition.sp", unmatched, dx),
        mp=mp,
        mp_max=mp_max,
        state=read_state(image, unmatched, dx),
        damage=read_damage(image, unmatched, dx),
        power=_power(image, PILOT_POWER, "pilot_condition.power", unmatched, dx),
        support_attack=icon_count(
            image, found.support, SUPPORT_ATTACK_HUES, SUPPORT_ICON_HEIGHT, dx
        ),
        support_defense=icon_count(
            image, found.support, SUPPORT_DEFENSE_HUES, SUPPORT_ICON_HEIGHT, dx
        ),
        chance_step=icon_count(image, CHANCE_STEP, CHANCE_STEP_HUES, CHANCE_ICON_HEIGHT, dx),
    )
