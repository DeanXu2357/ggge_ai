from ggge_ai_2.agent.unit_detail_reading import unit_detail_reading
from ggge_ai_2.belief import contract as belief
from ggge_ai_2.interpreter.seen_unit_detail import seen_unit_detail
from ggge_ai_2.unitdetailparser import contract as parsed


def test_a_unit_detail_reading_comes_back_whole_from_the_interpreter() -> None:
    reading = parsed.UnitDetailReading(
        total_power=91016,
        mech_condition=parsed.MechCondition(None, 20000, 271, 5, 40000),
        pilot_condition=parsed.PilotCondition(
            None, 80, 0, 12, parsed.PilotState.STRONG, 0, 30000, 2, 1, 3
        ),
        mech_parameters=parsed.MechParameters(
            10,
            parsed.Parameter(21000, parsed.ParameterKind.RAISED_TOTAL),
            parsed.Parameter(271, parsed.ParameterKind.TOTAL),
            None,
            parsed.Parameter(775, parsed.ParameterKind.BONUS),
            None,
            None,
        ),
        pilot_parameters=parsed.PilotParameters(
            9, None, None, None, None, None, parsed.Parameter(80, parsed.ParameterKind.TOTAL)
        ),
    )
    expected = belief.UnitDetailReading(
        total_power=91016,
        mech_condition=belief.MechCondition(None, 20000, 271, 5, 40000),
        pilot_condition=belief.PilotCondition(
            None, 80, 0, 12, belief.PilotState.STRONG, 0, 30000, 2, 1, 3
        ),
        mech_parameters=belief.MechParameters(
            10,
            belief.Parameter(21000, belief.ParameterKind.RAISED_TOTAL),
            belief.Parameter(271, belief.ParameterKind.TOTAL),
            None,
            belief.Parameter(775, belief.ParameterKind.BONUS),
            None,
            None,
        ),
        pilot_parameters=belief.PilotParameters(
            9, None, None, None, None, None, belief.Parameter(80, belief.ParameterKind.TOTAL)
        ),
    )

    assert unit_detail_reading(seen_unit_detail(reading)) == expected
