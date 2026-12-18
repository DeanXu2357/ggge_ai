from __future__ import annotations

import pytest

from ggge_ai_2.belief.contract import Parameter, ParameterKind
from ggge_ai_2.planner.blink import Settled, agreed, blinking, settle

RAISED = ParameterKind.RAISED_TOTAL
BONUS = ParameterKind.BONUS
TOTAL = ParameterKind.TOTAL


@pytest.mark.parametrize(
    ("values", "expected"),
    [
        ([2767, 2767], 2767),
        ([2767, 2787, 2767], 2767),
        ([2767], None),
        ([2767, 2787], None),
        ([2767, 2767, 2787, 2787], None),
        ([], None),
    ],
)
def test_a_value_is_agreed_when_two_frames_read_it_more_often_than_any_other(
    values: list[int], expected: int | None
) -> None:
    assert agreed(values) == expected


def test_a_blinking_row_settles_each_pattern_by_agreement() -> None:
    seen = [
        Parameter(855, RAISED),
        Parameter(400, BONUS),
        None,
        Parameter(55, RAISED),
        Parameter(855, RAISED),
        Parameter(400, BONUS),
    ]

    assert settle(seen, blinking=True) == Settled(855, 400, disputed=False)


def test_a_blinking_row_without_agreement_is_disputed() -> None:
    seen = [Parameter(855, RAISED), Parameter(400, BONUS), Parameter(400, BONUS)]

    assert settle(seen, blinking=True) == Settled(None, 400, disputed=True)


def test_a_blinking_row_read_on_no_frame_is_not_disputed() -> None:
    assert settle([None, None], blinking=True) == Settled(None, None, disputed=False)


def test_a_row_without_a_bonus_settles_the_bonus_as_zero() -> None:
    seen = [Parameter(510, TOTAL), Parameter(510, TOTAL)]

    assert settle(seen, blinking=True) == Settled(510, 0, disputed=False)


def test_a_steady_row_takes_the_last_reading_of_each_pattern() -> None:
    seen = [Parameter(855, RAISED), Parameter(400, BONUS), Parameter(55, RAISED)]

    assert settle(seen, blinking=False) == Settled(55, 400, disputed=False)


def test_the_parameter_blocks_blink() -> None:
    assert blinking("mech_parameters")
    assert blinking("pilot_parameters")
    assert not blinking("total_power")
