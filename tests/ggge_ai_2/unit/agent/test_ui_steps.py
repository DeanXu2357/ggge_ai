from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from ggge_ai_2.agent.belief import Belief, SeenScreen, UiBasis, UiSource
from ggge_ai_2.agent.ui_steps import first_move, operation_step, screen_history
from ggge_ai_2.uisim.contract import (
    DangerBand,
    Operation,
    Outcome,
    ScreenHistory,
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


@dataclass
class MockUiSim:
    operations: Mapping[UiScreen, tuple[Operation, ...]]
    asked: list[tuple[UiScreen, ScreenHistory]] = field(default_factory=list)

    def successors(self, state: UiState, history: ScreenHistory) -> tuple[Operation, ...]:
        self.asked.append((state.screen, history))
        return self.operations.get(state.screen, ())

    def danger_band(self, state: UiState) -> DangerBand:
        return DangerBand()


def test_first_move_is_the_first_operation_on_the_path_to_the_goal():
    operation = open_prep(UiTap((0.5, 0.5)), (Outcome("prep", PREP),))

    assert first_move(sim(operation), LIST, (), PREP.screen) == (operation, Outcome("prep", PREP))


def test_first_move_without_a_path_is_none():
    operation = open_prep(UiTap((0.5, 0.5)), (Outcome("prep", PREP),))

    assert first_move(sim(operation), LIST, (), SKIP.screen) is None


def test_first_move_gives_each_screen_on_a_path_the_screens_before_it():
    to_prep = open_prep(UiTap((0.5, 0.5)), (Outcome("prep", PREP),))
    to_skip = Operation("skip", PREP, UiTap((0.5, 0.5)), (Outcome("skip", SKIP),), 2.0, 1.0)
    uisim = MockUiSim({LIST.screen: (to_prep,), PREP.screen: (to_skip,)})

    first_move(uisim, LIST, (UiScreen.STAGE_CHOSEN,), SKIP.screen)

    assert uisim.asked == [
        (LIST.screen, (UiScreen.STAGE_CHOSEN,)),
        (PREP.screen, (UiScreen.STAGE_CHOSEN, LIST.screen)),
    ]


def test_screen_history_leaves_out_the_seen_screen_that_is_the_current_screen():
    seen = (SeenScreen(UiScreen.STAGE_CHOSEN, 1), SeenScreen(LIST.screen, 2))

    assert screen_history(replace(belief(), seen=seen)) == (UiScreen.STAGE_CHOSEN,)
    assert screen_history(replace(belief(), ui=PREP, seen=seen)) == (
        UiScreen.STAGE_CHOSEN,
        LIST.screen,
    )
