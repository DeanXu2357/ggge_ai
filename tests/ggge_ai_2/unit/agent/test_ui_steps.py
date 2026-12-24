from __future__ import annotations

from dataclasses import replace

import pytest

from ggge_ai_2.actuator.contract import Swipe, Tap
from ggge_ai_2.agent.ui_steps import operation_step
from ggge_ai_2.belief.contract import Belief, UiBasis, UiSource
from ggge_ai_2.uisim.contract import (
    DangerBand,
    Operation,
    Outcome,
    RatioRect,
    UiGesture,
    UiScreen,
    UiState,
    UiSwipe,
    UiTap,
)
from tests.ggge_ai_2.fakes.domain import FakeDomain
from tests.ggge_ai_2.fakes.uisim import FakeUiSim

LIST = UiState(UiScreen.STORY_STAGE_LIST)
PREP = UiState(UiScreen.SORTIE_PREP)
SKIP = UiState(UiScreen.SKIP_STAGE_OVERLAY)
SCREEN = (2340, 1080)


def belief() -> Belief:
    return Belief(LIST, UiBasis(UiSource.SEEN, 1), FakeDomain())


def open_prep(gesture: UiGesture | None, outcomes: tuple[Outcome, ...]) -> Operation:
    return Operation("open", LIST, gesture, outcomes, 2.0, 1.0)


def sim(operation: Operation) -> FakeUiSim:
    return FakeUiSim(
        bands={UiScreen.STORY_STAGE_LIST: DangerBand()},
        operations={UiScreen.STORY_STAGE_LIST: (operation,)},
    )


def test_operation_without_a_gesture_gives_a_wait_step():
    operation = open_prep(None, (Outcome("prep", PREP),))

    assert operation_step(operation, belief(), sim(operation), SCREEN).gesture is None


def test_operation_with_two_outcomes_expects_both_in_outcome_order():
    operation = open_prep(UiTap((0.5, 0.5)), (Outcome("skip", SKIP), Outcome("prep", PREP)))

    step = operation_step(operation, belief(), sim(operation), SCREEN)

    assert step.expected == (replace(belief(), ui=SKIP), replace(belief(), ui=PREP))


AREA = RatioRect(0.3, 0.2, 0.9, 0.85)


def test_a_point_inside_the_tap_area_gives_a_tap_at_that_point() -> None:
    operation = open_prep(UiTap((0.6, 0.5), AREA), (Outcome("opened", PREP),))

    step = operation_step(operation, belief(), sim(operation), SCREEN, (1400, 405))

    assert step.gesture == Tap((1400, 405))


def test_a_point_outside_the_tap_area_is_refused() -> None:
    operation = open_prep(UiTap((0.6, 0.5), AREA), (Outcome("opened", PREP),))

    with pytest.raises(ValueError, match="outside"):
        operation_step(operation, belief(), sim(operation), SCREEN, (100, 405))


def test_a_point_for_a_fixed_button_is_refused() -> None:
    operation = open_prep(UiTap((0.6, 0.5)), (Outcome("opened", PREP),))

    with pytest.raises(ValueError, match="no tap area"):
        operation_step(operation, belief(), sim(operation), SCREEN, (1400, 405))


SWIPE = UiSwipe((0.5, 0.7), (0.5, 0.5), 2.0)


def test_a_reverse_swipe_goes_from_the_end_to_the_start():
    operation = open_prep(SWIPE, (Outcome("prep", PREP),))

    step = operation_step(operation, belief(), sim(operation), SCREEN, reverse=True)

    assert step.gesture == Swipe((1170, 540), (1170, 756), 2.0)


def test_a_reverse_of_a_tap_is_an_error():
    operation = open_prep(UiTap((0.5, 0.5)), (Outcome("prep", PREP),))

    with pytest.raises(ValueError):
        operation_step(operation, belief(), sim(operation), SCREEN, reverse=True)
