"""The order of the options in a scroll area, and where a target lies from the visible ones."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import IntEnum, StrEnum

from ggge_ai_2.screenmodel.contract import Rect


class Series(StrEnum):
    """The series of the main stages, in the order of the list from left to right."""

    GUNDAM = "gundam"
    ZETA = "zeta"
    SEED = "seed"
    SEED_RECOLLECTION = "seed_recollection"
    SEED_DESTINY = "seed_destiny"
    ZZ = "zz"
    WING = "wing"
    ENDLESS_WALTZ = "endless_waltz"
    X = "x"
    WITCH = "witch"
    ORPHANS = "orphans"
    G_GUNDAM = "g_gundam"
    DOUBLE_O = "double_o"
    CHARS_COUNTERATTACK = "chars_counterattack"
    UNICORN = "unicorn"
    HATHAWAY = "hathaway"
    AGE = "age"
    NARRATIVE = "narrative"
    F91 = "f91"
    VICTORY = "victory"
    G_RECONGUISTA = "g_reconguista"


class Difficulty(IntEnum):
    # The HARD stages follow the last NORMAL stage on the same strip.
    NORMAL = 0
    HARD = 1


@dataclass(frozen=True, order=True)
class Stage:
    difficulty: Difficulty
    number: int

    def __str__(self) -> str:
        return f"{self.difficulty.name.lower()}_{self.number}"

    @classmethod
    def parse(cls, content: str) -> Stage:
        difficulty, _, number = content.rpartition("_")
        return cls(Difficulty[difficulty.upper()], int(number))


class Side(StrEnum):
    VISIBLE = "visible"
    LEFT = "left"
    RIGHT = "right"
    # Between the visible options, for example below another panel or cut at the edge.
    COVERED = "covered"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Place:
    side: Side
    # How many options the target lies past the nearest visible one, or None when not known.
    steps: int | None = None


def place_of_series(target: Series, visible: Sequence[Series]) -> Place:
    order = {series: index for index, series in enumerate(Series)}
    seen = [order[series] for series in visible]
    return _place(order[target], seen)


def place_of_stage(target: Stage, visible: Sequence[Stage]) -> Place:
    if not visible or target in visible:
        return Place(Side.VISIBLE if visible else Side.UNKNOWN)
    if min(visible) < target < max(visible):
        return Place(Side.COVERED)
    near, side = (min(visible), Side.LEFT) if target < min(visible) else (max(visible), Side.RIGHT)
    # The number of NORMAL stages differs between the series, so no count crosses the difficulties.
    same = near.difficulty is target.difficulty
    return Place(side, abs(near.number - target.number) if same else None)


def stands_still(before: Mapping[str, Rect], after: Mapping[str, Rect], tolerance: int = 6) -> bool:
    """Tell whether a swipe moved nothing, which means that the strip is at its end.

    The boxes of the options are the only evidence. The background moves by itself, so a
    difference of the images never settles.
    """
    return (
        bool(before)
        and before.keys() == after.keys()
        and all(abs(before[name][0] - after[name][0]) <= tolerance for name in before)
    )


def _place(target: int, seen: Sequence[int]) -> Place:
    if not seen:
        return Place(Side.UNKNOWN)
    if target in seen:
        return Place(Side.VISIBLE)
    if target < min(seen):
        return Place(Side.LEFT, min(seen) - target)
    if target > max(seen):
        return Place(Side.RIGHT, target - max(seen))
    return Place(Side.COVERED)
