"""Find the required values that the screen visits of one unit did not read.

docs/spec/battle-input-data.md lists the required values. The text of the crops is not here,
because the text reader runs after the planner.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, fields
from enum import StrEnum

from ggge_ai_2.belief.contract import (
    MechParameters,
    MechPropertyRow,
    ModifierEffectState,
    ParameterKind,
    PilotParameters,
    Terrain,
    UnitDetailReading,
    UnitPanel,
)
from ggge_ai_2.planner.ability_survey import SurveyedAbilities
from ggge_ai_2.planner.combination_survey import SurveyedCombination
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList, SurveyedWeapon


class Part(StrEnum):
    """A part of the unit detail that a visit can read again alone."""

    SUMMARY = "summary"
    PARAMETERS = "parameters"
    WEAPONS = "weapons"
    ABILITIES = "abilities"
    COMBINATION = "combination"
    PROPERTIES = "properties"
    # The panel in the command menu. Only a unit that the player controls has this part.
    PANEL = "panel"


@dataclass(frozen=True)
class Gap:
    part: Part
    field: str
    reason: str
    # The last frame of the visit, or None when the visit read no page.
    frame_seq: int | None
    # False when the survey has no reader for the content, so another visit does not help.
    can_read_again: bool = True


@dataclass(frozen=True)
class SurveyedUnit:
    details: Sequence[UnitDetailReading]
    # A list is None when it is unread.
    weapons: SurveyedList | None
    abilities: SurveyedAbilities | None
    combination: SurveyedCombination | None
    properties: tuple[MechPropertyRow, ...] | None
    # Why a list is unread.
    reasons: Mapping[Part, str]
    frame_seq: int | None


MECH_CONDITION = ("hp", "en", "movement")
PILOT_CONDITION = ("sp", "mp", "support_attack", "support_defense", "chance_step")
MECH_PARAMETERS = tuple(item.name for item in fields(MechParameters) if item.name != "level")
PILOT_PARAMETERS = tuple(item.name for item in fields(PilotParameters) if item.name != "level")
RAISED_AND_BONUS = frozenset({ParameterKind.RAISED_TOTAL, ParameterKind.BONUS})
WEAPON = ("range", "power", "en", "hit", "critical", "categories", "damage_types")
# Only a map weapon needs these values. A direct weapon has no ammunition, and its range and
# its target need no grid.
MAP_WEAPON = ("ammo", "grid", "target")
MAP_RANGE = "MAP"
UNREAD = "the reader gave no value"


def unit_gaps(unit: SurveyedUnit) -> tuple[Gap, ...]:
    return tuple(
        Gap(part, name, reason, unit.frame_seq, can_read_again)
        for part, name, reason, can_read_again in _gaps(unit)
    )


def panel_gaps(panel: UnitPanel | None, frame_seq: int | None) -> tuple[Gap, ...]:
    values = {
        "panel.mech_role": None if panel is None else panel.mech.icon,
        "panel.pilot_role": None if panel is None else panel.pilot.icon,
        "panel.state": None if panel is None else panel.pilot.state,
    }
    return tuple(
        Gap(Part.PANEL, name, UNREAD, frame_seq) for name, value in values.items() if value is None
    )


def weapon_gaps(surveyed: SurveyedList) -> int:
    return sum(1 for _ in _weapons(surveyed))


def _gaps(unit: SurveyedUnit) -> Iterator[tuple[Part, str, str, bool]]:
    for name in _summary(unit.details):
        yield Part.SUMMARY, name, UNREAD, True
    for name in _parameters(unit.details):
        yield Part.PARAMETERS, name, "the total or the bonus is unread", True
    lists = (
        (Part.WEAPONS, unit.weapons),
        (Part.ABILITIES, unit.abilities),
        (Part.COMBINATION, unit.combination),
        (Part.PROPERTIES, unit.properties),
    )
    for part, surveyed in lists:
        if surveyed is None:
            yield part, part.value, unit.reasons.get(part, "the visit did not read it"), True
    if unit.weapons is not None:
        for name in _weapons(unit.weapons):
            yield Part.WEAPONS, name, UNREAD, True
    effects = None if unit.combination is None else unit.combination.modifier_effects
    if effects is not None and effects.state is ModifierEffectState.PRESENT:
        reason = "the survey has no reader for the modifier effects"
        yield Part.COMBINATION, "combination.modifier_effects", reason, False


def _summary(details: Sequence[UnitDetailReading]) -> Iterator[str]:
    def read(block: str, name: str) -> bool:
        return any(getattr(getattr(page, block), name, None) is not None for page in details)

    for block, names in (
        ("mech_condition", MECH_CONDITION),
        ("pilot_condition", PILOT_CONDITION),
    ):
        yield from (f"{block}.{name}" for name in names if not read(block, name))
    grades = [page.terrain_adaptability for page in details]
    for terrain in Terrain:
        if all(seen is None or seen.grades.get(terrain) is None for seen in grades):
            yield f"terrain_adaptability.{terrain.value}"
    if all(seen is None or seen.current is None for seen in grades):
        yield "terrain_adaptability.current"
    for name in ("faction_label", "unit_names"):
        if all(getattr(page, name) is None for page in details):
            yield name


def _parameters(details: Sequence[UnitDetailReading]) -> Iterator[str]:
    for block, names in (
        ("mech_parameters", MECH_PARAMETERS),
        ("pilot_parameters", PILOT_PARAMETERS),
    ):
        for name in names:
            seen = [getattr(getattr(page, block), name, None) for page in details]
            kinds = {parameter.kind for parameter in seen if parameter is not None}
            if ParameterKind.TOTAL not in kinds and not RAISED_AND_BONUS <= kinds:
                yield f"{block}.{name}"


def _weapons(surveyed: SurveyedList) -> Iterator[str]:
    for index, weapon in enumerate(surveyed.weapons):
        yield from (f"weapons[{index}].{name}" for name in _weapon(weapon))
    for index, skill in enumerate(surveyed.pilot_skills):
        if skill.card.sp is None:
            yield f"pilot_skills[{index}].sp"


def _weapon(weapon: SurveyedWeapon) -> Iterator[str]:
    info = weapon.info
    if info is None:
        yield "info"
        return
    names = (*WEAPON, *MAP_WEAPON) if info.range == MAP_RANGE else WEAPON
    yield from (name for name in names if getattr(info, name) is None)
