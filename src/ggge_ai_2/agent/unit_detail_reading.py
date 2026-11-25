from __future__ import annotations

from ggge_ai_2.belief.contract import (
    MechCondition,
    MechParameters,
    Parameter,
    ParameterKind,
    PilotCondition,
    PilotParameters,
    PilotState,
    UnitDetailReading,
)
from ggge_ai_2.interpreter.contract import (
    SeenMechCondition,
    SeenMechParameters,
    SeenParameter,
    SeenPilotCondition,
    SeenPilotParameters,
    SeenUnitDetail,
)


def unit_detail_reading(seen: SeenUnitDetail) -> UnitDetailReading:
    return UnitDetailReading(
        total_power=seen.total_power,
        mech_condition=_mech_condition(seen.mech_condition),
        pilot_condition=_pilot_condition(seen.pilot_condition),
        mech_parameters=_mech_parameters(seen.mech_parameters),
        pilot_parameters=_pilot_parameters(seen.pilot_parameters),
    )


def _mech_condition(seen: SeenMechCondition | None) -> MechCondition | None:
    if seen is None:
        return None
    return MechCondition(seen.level, seen.hp, seen.en, seen.movement, seen.power)


def _pilot_condition(seen: SeenPilotCondition | None) -> PilotCondition | None:
    if seen is None:
        return None
    return PilotCondition(
        level=seen.level,
        sp=seen.sp,
        mp=seen.mp,
        mp_max=seen.mp_max,
        state=None if seen.state is None else PilotState(seen.state.value),
        damage=seen.damage,
        power=seen.power,
        support_attack=seen.support_attack,
        support_defense=seen.support_defense,
        chance_step=seen.chance_step,
    )


def _mech_parameters(seen: SeenMechParameters | None) -> MechParameters | None:
    if seen is None:
        return None
    return MechParameters(
        level=seen.level,
        hp=_parameter(seen.hp),
        en=_parameter(seen.en),
        movement=_parameter(seen.movement),
        attack=_parameter(seen.attack),
        defense=_parameter(seen.defense),
        mobility=_parameter(seen.mobility),
    )


def _pilot_parameters(seen: SeenPilotParameters | None) -> PilotParameters | None:
    if seen is None:
        return None
    return PilotParameters(
        level=seen.level,
        ranged=_parameter(seen.ranged),
        melee=_parameter(seen.melee),
        awaken=_parameter(seen.awaken),
        defense=_parameter(seen.defense),
        reaction=_parameter(seen.reaction),
        sp=_parameter(seen.sp),
    )


def _parameter(seen: SeenParameter | None) -> Parameter | None:
    if seen is None:
        return None
    return Parameter(seen.value, ParameterKind(seen.kind.value))
