from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from ggge_ai_2.stream.contract import Frame


class ReadingBlock(StrEnum):
    TOTAL_POWER = "total_power"
    MECH_CONDITION = "mech_condition"
    PILOT_CONDITION = "pilot_condition"
    MECH_PARAMETERS = "mech_parameters"
    PILOT_PARAMETERS = "pilot_parameters"


class ParameterKind(StrEnum):
    # No mark: the number has no bonus.
    TOTAL = "total"
    # The ▲ mark: the total with the bonus.
    RAISED_TOTAL = "raised_total"
    # The + mark: the bonus only.
    BONUS = "bonus"


@dataclass(frozen=True)
class Parameter:
    value: int
    kind: ParameterKind


class PilotState(StrEnum):
    NORMAL = "一般"
    STRONG = "強勢"
    SUPER_STRONG = "超強勢"
    SUPER_STRIKE = "超一擊"


@dataclass(frozen=True)
class MechCondition:
    level: int | None
    hp: int | None
    en: int | None
    movement: int | None
    power: int | None


@dataclass(frozen=True)
class PilotCondition:
    level: int | None
    sp: int | None
    mp: int | None
    mp_max: int | None
    state: PilotState | None
    damage: int | None
    power: int | None
    # One icon is one count. A page without the support row has 0 for both.
    support_attack: int | None
    support_defense: int | None
    chance_step: int | None


@dataclass(frozen=True)
class MechParameters:
    level: int | None
    hp: Parameter | None
    en: Parameter | None
    movement: Parameter | None
    attack: Parameter | None
    defense: Parameter | None
    mobility: Parameter | None


@dataclass(frozen=True)
class PilotParameters:
    level: int | None
    ranged: Parameter | None
    melee: Parameter | None
    awaken: Parameter | None
    defense: Parameter | None
    reaction: Parameter | None
    sp: Parameter | None


@dataclass(frozen=True)
class UnitDetailReading:
    total_power: int | None
    mech_condition: MechCondition | None
    pilot_condition: PilotCondition | None
    mech_parameters: MechParameters | None
    pilot_parameters: PilotParameters | None
    # Each field, as 'block.field', whose box holds ink that gives no value: a glyph matches
    # no template, or the glyphs do not form a number. These fields are None.
    unmatched: tuple[str, ...] = ()


class BlocksNotShown(Exception):
    """The frame does not show these blocks at the places that the parser reads."""

    def __init__(self, blocks: frozenset[ReadingBlock]) -> None:
        super().__init__(", ".join(sorted(blocks)))
        self.blocks = blocks


class UnitDetailParser(Protocol):
    def parse(self, frame: Frame, blocks: frozenset[ReadingBlock]) -> UnitDetailReading:
        """Read the given blocks of a unit detail page. A block that is not given is None.

        Raise 'BlocksNotShown' when the frame does not show a given block. A field is None
        when the frame does not show it, or when it is in 'unmatched'. Do not guess a number:
        the planner writes it into the stage data.
        """
        ...
