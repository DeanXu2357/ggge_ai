"""Settle a parameter row from the readings of several frames.

A blinking row shows its patterns in turn and passes through dim frames, so one frame can
read a wrong value. The value of a blinking row is the value that the frames agree on.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from ggge_ai_2.belief.contract import Parameter, ParameterKind
from ggge_ai_2.screenmodel.contract import ModelReadingBlock
from ggge_ai_2.screenmodel.screens import blinking_blocks

MIN_AGREEING = 2


@dataclass(frozen=True)
class Settled:
    total: int | None
    bonus: int | None
    # True when frames read a value that has no agreement.
    disputed: bool


def blinking(block: str) -> bool:
    return ModelReadingBlock(block) in blinking_blocks()


def agreed(values: Sequence[int]) -> int | None:
    """Return the value that two frames or more read, more often than any other value."""
    ranked = Counter(values).most_common(2)
    if not ranked or ranked[0][1] < MIN_AGREEING:
        return None
    if len(ranked) == 2 and ranked[1][1] == ranked[0][1]:
        return None
    return ranked[0][0]


def settle(seen: Sequence[Parameter | None], blinking: bool) -> Settled:
    """Settle the total and the bonus of one row from its readings in frame order."""
    totals = [p.value for p in seen if p is not None and p.kind is not ParameterKind.BONUS]
    bonuses = [
        0 if p.kind is ParameterKind.TOTAL else p.value
        for p in seen
        if p is not None and p.kind is not ParameterKind.RAISED_TOTAL
    ]
    if not blinking:
        return Settled(_last(totals), _last(bonuses), disputed=False)
    total, bonus = agreed(totals), agreed(bonuses)
    disputed = (total is None and bool(totals)) or (bonus is None and bool(bonuses))
    return Settled(total, bonus, disputed)


def _last(values: Sequence[int]) -> int | None:
    return values[-1] if values else None
