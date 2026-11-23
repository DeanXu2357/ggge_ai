from __future__ import annotations

from ggge_ai_2.interpreter.contract import (
    SeenMechCondition,
    SeenMechParameters,
    SeenParameter,
    SeenParameterKind,
    SeenPilotCondition,
    SeenPilotParameters,
    SeenPilotState,
)
from ggge_ai_2.unitdetailparser.contract import (
    MechCondition,
    MechParameters,
    Parameter,
    PilotCondition,
    PilotParameters,
)


def seen_mech_condition(condition: MechCondition | None) -> SeenMechCondition | None:
    if condition is None:
        return None
    return SeenMechCondition(
        condition.level, condition.hp, condition.en, condition.movement, condition.power
    )


def seen_pilot_condition(condition: PilotCondition | None) -> SeenPilotCondition | None:
    if condition is None:
        return None
    return SeenPilotCondition(
        level=condition.level,
        sp=condition.sp,
        mp=condition.mp,
        mp_max=condition.mp_max,
        state=None if condition.state is None else SeenPilotState(condition.state.value),
        damage=condition.damage,
        power=condition.power,
        support_attack=condition.support_attack,
        support_defense=condition.support_defense,
        chance_step=condition.chance_step,
    )


def seen_mech_parameters(parameters: MechParameters | None) -> SeenMechParameters | None:
    if parameters is None:
        return None
    return SeenMechParameters(
        level=parameters.level,
        hp=_seen(parameters.hp),
        en=_seen(parameters.en),
        movement=_seen(parameters.movement),
        attack=_seen(parameters.attack),
        defense=_seen(parameters.defense),
        mobility=_seen(parameters.mobility),
    )


def seen_pilot_parameters(parameters: PilotParameters | None) -> SeenPilotParameters | None:
    if parameters is None:
        return None
    return SeenPilotParameters(
        level=parameters.level,
        ranged=_seen(parameters.ranged),
        melee=_seen(parameters.melee),
        awaken=_seen(parameters.awaken),
        defense=_seen(parameters.defense),
        reaction=_seen(parameters.reaction),
        sp=_seen(parameters.sp),
    )


def _seen(parameter: Parameter | None) -> SeenParameter | None:
    if parameter is None:
        return None
    return SeenParameter(parameter.value, SeenParameterKind(parameter.kind.value))
