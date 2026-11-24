from __future__ import annotations

from dataclasses import replace

from ggge_ai_2.agent.belief import Belief, Sensed, UiBasis, UiSource
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.agent.ui_steps import operation_step, screen_changes, screen_history
from ggge_ai_2.uisim.contract import (
    DangerBand,
    Operation,
    Outcome,
    UiGesture,
    UiScreen,
    UiState,
    UiTap,
)
from tests.ggge_ai_2.fakes.domain import FakeDomain
from tests.ggge_ai_2.fakes.uisim import FakeUiSim

LIST = UiState(UiScreen.STORY_STAGE_LIST)
PREP = UiState(UiScreen.SORTIE_PREP)
SKIP = UiState(UiScreen.SKIP_STAGE_OVERLAY)
SCREEN = (2340, 1080)


def belief() -> Belief:
    return Belief(LIST, UiBasis(UiSource.SEEN, 1), FakeDomain(), None)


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


def test_screen_history_leaves_out_the_seen_screen_that_is_the_current_screen():
    history = (
        Sensed(StillWindow(0.5, 1.0, 1), UiScreen.STAGE_CHOSEN),
        Sensed(StillWindow(1.5, 2.0, 2), LIST.screen),
    )

    assert screen_history(replace(belief(), history=history)) == (UiScreen.STAGE_CHOSEN,)
    assert screen_history(replace(belief(), ui=PREP, history=history)) == (
        UiScreen.STAGE_CHOSEN,
        LIST.screen,
    )


def test_screen_changes_keep_the_first_sense_of_each_screen_in_a_row():
    senses = (
        Sensed(StillWindow(0.5, 1.0, 1), LIST.screen),
        Sensed(StillWindow(1.5, 2.0, 2), LIST.screen),
        Sensed(StillWindow(2.5, 3.0, 3), PREP.screen),
        Sensed(StillWindow(3.5, 4.0, 4)),
        Sensed(StillWindow(4.5, 5.0, 5), LIST.screen),
    )

    assert screen_changes(replace(belief(), history=senses)) == (senses[0], senses[2], senses[4])
