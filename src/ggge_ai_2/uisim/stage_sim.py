from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace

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
    UiUnitList,
)
from ggge_ai_2.uisim.chart import Group
from ggge_ai_2.uisim.history import recalled_targets
from ggge_ai_2.uisim.stages import ButtonDef, ScreenDef, Stages

LONG_PRESS_SECONDS = 1.0
SWIPE_SECONDS = 0.4
WAIT_SECONDS = 60.0
AUTO_SUFFIX = "__auto"
UNIT_LIST_SUFFIX = "__unit_list"
PASS_THROUGH_KINDS = frozenset({"animation", "loading"})
_SCREEN_VALUES = frozenset(screen.value for screen in UiScreen)
NEXT_AUTO_MODE = {
    UiAutoMode.FULL: UiAutoMode.SEMI,
    UiAutoMode.SEMI: UiAutoMode.MANUAL,
    UiAutoMode.MANUAL: UiAutoMode.FULL,
}
OTHER_UNIT_LIST = {UiUnitList.OPEN: UiUnitList.CLOSED, UiUnitList.CLOSED: UiUnitList.OPEN}


@dataclass(frozen=True)
class StageUiSim:
    stages: Stages

    def successors(self, state: UiState, history: ScreenHistory) -> Sequence[Operation]:
        screen = self.stages.screens.get(state.screen.value)
        if screen is None:
            return ()
        operations: list[Operation] = []
        for button in screen.buttons:
            operation = self._button_operation(state, history, button)
            if operation is not None:
                operations.append(operation)
        for button in screen.buttons:
            if _is_auto(button) and button.rect is not None and state.auto is not None:
                operations.append(self._auto_toggle(state, state.auto, button, button.rect))
            if _is_unit_list(button) and state.unit_list is not None:
                operation = self._unit_list_toggle(state, state.unit_list, button)
                if operation is not None:
                    operations.append(operation)
        wait = self._wait_operation(state, screen)
        if wait is not None:
            operations.append(wait)
        return tuple(operations)

    def danger_band(self, state: UiState) -> DangerBand:
        screen = self.stages.screens.get(state.screen.value)
        if screen is None:
            return DangerBand()
        return DangerBand(
            tuple(
                button.rect
                for button in screen.buttons
                if button.forbidden and button.rect is not None
            )
        )

    def _button_operation(
        self, state: UiState, history: ScreenHistory, button: ButtonDef
    ) -> Operation | None:
        if button.forbidden or button.rect is None or not button.to:
            return None
        targets = self._resolve_all(button.to)
        if not targets:
            return None
        recalled = recalled_targets(state.screen, targets, history, self._groups())
        return Operation(
            name=button.name,
            precondition=state,
            gesture=_gesture(button.gesture, button.rect),
            outcomes=tuple(self._outcome(state, target) for target in recalled),
            deadline=button.deadline,
            cost=1.0,
        )

    def _auto_toggle(
        self, state: UiState, mode: UiAutoMode, button: ButtonDef, rect: RatioRect
    ) -> Operation:
        then = NEXT_AUTO_MODE[mode]
        outcome = Outcome(f"auto_{then.value}", replace(state, auto=then))
        return Operation(button.name, state, UiTap(_centre(rect)), (outcome,), button.deadline, 1.0)

    def _unit_list_toggle(
        self, state: UiState, unit_list: UiUnitList, button: ButtonDef
    ) -> Operation | None:
        rect = button.rect if unit_list is UiUnitList.OPEN else button.closed_rect
        if rect is None:
            return None
        then = OTHER_UNIT_LIST[unit_list]
        outcome = Outcome(f"unit_list_{then.value}", replace(state, unit_list=then))
        return Operation(button.name, state, UiTap(_centre(rect)), (outcome,), button.deadline, 1.0)

    def _wait_operation(self, state: UiState, screen: ScreenDef) -> Operation | None:
        targets = self._resolve_all(screen.game_to)
        if not targets:
            return None
        if state.screen not in targets:
            targets = (*targets, state.screen)
        outcomes = tuple(self._outcome(state, target) for target in targets)
        return Operation(f"{state.screen.value}__wait", state, None, outcomes, WAIT_SECONDS, 1.0)

    def _outcome(self, state: UiState, target: UiScreen) -> Outcome:
        then = UiState(
            target,
            self._carried_auto(state, target),
            state.unit_list if target == state.screen else None,
        )
        return Outcome(target.value, then)

    def _groups(self) -> tuple[Group, ...]:
        return tuple(
            Group(
                name,
                frozenset(_screens(group.entry)),
                frozenset(_screens((*group.entry, *group.inside))),
            )
            for name, group in self.stages.groups.items()
        )

    def _carried_auto(self, state: UiState, target: UiScreen) -> UiAutoMode | None:
        screen = self.stages.screens.get(target.value)
        if screen is None or not any(_is_auto(button) for button in screen.buttons):
            return None
        return state.auto

    def _resolve_all(self, names: Sequence[str]) -> tuple[UiScreen, ...]:
        resolved: list[UiScreen] = []
        visited: set[str] = set()
        for name in names:
            self._resolve(name, visited, resolved)
        return tuple(resolved)

    def _resolve(self, name: str, visited: set[str], resolved: list[UiScreen]) -> None:
        if name in visited:
            return
        visited.add(name)
        if "@" in name:
            group_name = name.split("@", 1)[0]
            caller_group = self.stages.groups.get(group_name)
            if caller_group is None:
                self._resolve(group_name, visited, resolved)
                return
            for entry in caller_group.entry:
                self._resolve(entry, visited, resolved)
            return
        screen = self.stages.screens.get(name)
        if screen is not None and screen.kind in PASS_THROUGH_KINDS:
            for button in screen.buttons:
                for target in button.to:
                    self._resolve(target, visited, resolved)
            for target in screen.game_to:
                self._resolve(target, visited, resolved)
            return
        if name in _SCREEN_VALUES and UiScreen(name) not in resolved:
            resolved.append(UiScreen(name))


def _screens(names: Sequence[str]) -> tuple[UiScreen, ...]:
    return tuple(UiScreen(name) for name in names if name in _SCREEN_VALUES)


def _is_auto(button: ButtonDef) -> bool:
    return button.name.endswith(AUTO_SUFFIX)


def _is_unit_list(button: ButtonDef) -> bool:
    return button.name.endswith(UNIT_LIST_SUFFIX)


def _centre(rect: RatioRect) -> RatioPoint:
    return ((rect.left + rect.right) / 2, (rect.top + rect.bottom) / 2)


def _gesture(kind: str | None, rect: RatioRect) -> UiGesture:
    centre = _centre(rect)
    if kind == "long_press":
        return UiSwipe(centre, centre, LONG_PRESS_SECONDS)
    if kind == "swipe_x":
        width = rect.right - rect.left
        start = (rect.left + 0.8 * width, centre[1])
        end = (rect.left + 0.2 * width, centre[1])
        return UiSwipe(start, end, SWIPE_SECONDS)
    if kind == "swipe_y":
        height = rect.bottom - rect.top
        start = (centre[0], rect.top + 0.8 * height)
        end = (centre[0], rect.top + 0.2 * height)
        return UiSwipe(start, end, SWIPE_SECONDS)
    if kind is None:
        return UiTap(centre)
    raise ValueError(f"unknown gesture: {kind}")
