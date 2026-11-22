from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from ggge_ai_2.uisim.chart import AutoButton, Chart, Gesture, ScreenChart, Target, Transition
from ggge_ai_2.uisim.contract import (
    DangerBand,
    Operation,
    Outcome,
    RatioPoint,
    RatioRect,
    ScreenHistory,
    UiAutoMode,
    UiGesture,
    UiScreen,
    UiState,
    UiSwipe,
    UiTap,
)
from ggge_ai_2.uisim.history import recalled_targets

LONG_PRESS_SECONDS = 1.0
SWIPE_SECONDS = 0.4
WAIT_SECONDS = 60.0
NEXT_AUTO_MODE = {
    UiAutoMode.FULL: UiAutoMode.SEMI,
    UiAutoMode.SEMI: UiAutoMode.MANUAL,
    UiAutoMode.MANUAL: UiAutoMode.FULL,
}
NO_SCREEN = ScreenChart()


@dataclass(frozen=True)
class ChartUiSim:
    chart: Chart

    def successors(self, state: UiState, history: ScreenHistory) -> Sequence[Operation]:
        screen = self._screen(state.screen)
        operations = [
            self._transition_operation(state, history, transition, transition.rect)
            for transition in screen.transitions
            if transition.rect is not None
        ]
        if screen.auto is not None and state.auto is not None:
            operations.append(self._auto_toggle(state, state.auto, screen.auto))
        if screen.waits:
            operations.append(self._wait_operation(state, screen.waits))
        return tuple(operations)

    def danger_band(self, state: UiState) -> DangerBand:
        return DangerBand(self._screen(state.screen).danger)

    def _transition_operation(
        self, state: UiState, history: ScreenHistory, transition: Transition, rect: RatioRect
    ) -> Operation:
        targets = tuple(target.screen for target in transition.targets)
        recalled = recalled_targets(state.screen, targets, history, self.chart.groups)
        return Operation(
            name=transition.button,
            precondition=state,
            gesture=_gesture(transition.gesture, rect),
            outcomes=tuple(self._outcome(state, target) for target in recalled),
            deadline=transition.deadline,
            cost=1.0,
        )

    def _auto_toggle(self, state: UiState, mode: UiAutoMode, button: AutoButton) -> Operation:
        then = NEXT_AUTO_MODE[mode]
        outcome = Outcome(f"auto_{then.value}", UiState(state.screen, then))
        gesture = UiTap(_centre(button.rect))
        return Operation(button.button, state, gesture, (outcome,), button.deadline, 1.0)

    def _wait_operation(self, state: UiState, waits: tuple[Target, ...]) -> Operation:
        targets = tuple(target.screen for target in waits)
        if state.screen not in targets:
            targets = (*targets, state.screen)
        outcomes = tuple(self._outcome(state, target) for target in targets)
        return Operation(f"{state.screen.value}__wait", state, None, outcomes, WAIT_SECONDS, 1.0)

    def _outcome(self, state: UiState, target: UiScreen) -> Outcome:
        return Outcome(target.value, UiState(target, self._carried_auto(state, target)))

    def _carried_auto(self, state: UiState, screen: UiScreen) -> UiAutoMode | None:
        return state.auto if self._screen(screen).auto is not None else None

    def _screen(self, screen: UiScreen) -> ScreenChart:
        return self.chart.screens.get(screen, NO_SCREEN)


def _centre(rect: RatioRect) -> RatioPoint:
    return ((rect.left + rect.right) / 2, (rect.top + rect.bottom) / 2)


def _gesture(kind: Gesture, rect: RatioRect) -> UiGesture:
    centre = _centre(rect)
    match kind:
        case Gesture.TAP:
            return UiTap(centre)
        case Gesture.LONG_PRESS:
            return UiSwipe(centre, centre, LONG_PRESS_SECONDS)
        case Gesture.SWIPE_X:
            width = rect.right - rect.left
            start = (rect.left + 0.8 * width, centre[1])
            end = (rect.left + 0.2 * width, centre[1])
            return UiSwipe(start, end, SWIPE_SECONDS)
        case Gesture.SWIPE_Y:
            height = rect.bottom - rect.top
            start = (centre[0], rect.top + 0.8 * height)
            end = (centre[0], rect.top + 0.2 * height)
            return UiSwipe(start, end, SWIPE_SECONDS)
