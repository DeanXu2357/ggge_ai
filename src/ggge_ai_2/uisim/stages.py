from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any

from ggge_ai_2.uisim.chart import (
    AutoButton,
    Chart,
    Gesture,
    Group,
    ScreenChart,
    Transition,
    UnitListButton,
)
from ggge_ai_2.uisim.contract import RatioRect, UiOperation, UiScreen

AUTO_SUFFIX = "__auto"
UNIT_LIST_SUFFIX = "__unit_list"
PASS_THROUGH_KINDS = frozenset({"animation", "loading"})
_SCREEN_VALUES = frozenset(screen.value for screen in UiScreen)

Raw = Mapping[str, Any]


class InvalidStages(Exception):
    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = tuple(problems)


class InvalidModel(Exception):
    def __init__(self, problems: Sequence[str]) -> None:
        super().__init__("\n".join(problems))
        self.problems = tuple(problems)


def load_chart(path: Path) -> Chart:
    data = json.loads(path.read_text(encoding="utf-8"))
    check_stages(data)
    check_model(data)
    return chart_from_stages(data)


def check_stages(data: Raw) -> None:
    names = [raw["name"] for raw in data["screens"]]
    screens = set(names)
    groups: Mapping[str, Raw] = data["caller_groups"]
    gestures = {gesture.value for gesture in Gesture}
    problems = [
        f"'{name}' names more than one screen" for name in sorted(screens) if names.count(name) > 1
    ]
    for raw in data["screens"]:
        for button in raw["buttons"]:
            name = button["name"]
            if ("to" in button) == ("to_group" in button):
                problems.append(f"{name}: needs exactly one of 'to' and 'to_group'")
            problems += [
                f"{name}: 'to' names the unknown screen '{target}'"
                for target in button.get("to", ())
                if target not in screens
            ]
            if "to_group" in button and button["to_group"] not in groups:
                problems.append(
                    f"{name}: 'to_group' names the unknown group '{button['to_group']}'"
                )
            if button.get("gesture", Gesture.TAP.value) not in gestures:
                problems.append(f"{name}: unknown gesture '{button['gesture']}'")
        problems += [
            f"{raw['name']}: 'game_to' names the unknown screen '{target}'"
            for target in raw.get("game_to", ())
            if target not in screens
        ]
    owners: dict[str, list[str]] = {}
    for group, raw in groups.items():
        for member in dict.fromkeys((*raw["entry"], *raw["inside"])):
            if member not in screens:
                problems.append(f"group '{group}' names the unknown screen '{member}'")
            owners.setdefault(member, []).append(group)
    problems += [
        f"'{member}' is in more than one group: {', '.join(names)}"
        for member, names in owners.items()
        if len(names) > 1
    ]
    if problems:
        raise InvalidStages(problems)


def check_model(data: Raw) -> None:
    screens: dict[str, Raw] = {raw["name"]: raw for raw in data["screens"]}
    groups: Mapping[str, Raw] = data["caller_groups"]
    problems = [
        f"'{screen.value}' is a UiScreen without a screen in the file"
        for screen in UiScreen
        if screen.value not in screens
    ]
    for name in sorted(_SCREEN_VALUES & screens.keys()):
        raw = screens[name]
        for button in raw["buttons"]:
            problems += [
                f"{button['name']}: leads to '{target}', which is not a UiScreen"
                for target in _resolve(_button_targets(button, groups), screens, groups)
                if target not in _SCREEN_VALUES
            ]
        problems += [
            f"{name}: the game leads to '{target}', which is not a UiScreen"
            for target in _resolve(raw.get("game_to", ()), screens, groups)
            if target not in _SCREEN_VALUES
        ]
    problems += [
        f"group '{group}' holds '{member}', which is not a UiScreen"
        for group, raw in groups.items()
        for member in (*raw["entry"], *raw["inside"])
        if member not in _SCREEN_VALUES
    ]
    buttons = {button["name"] for raw in screens.values() for button in raw["buttons"]}
    problems += [
        f"'{operation.value}' is a UiOperation without a button in the file"
        for operation in UiOperation
        if operation.value not in buttons
    ]
    if problems:
        raise InvalidModel(problems)


def chart_from_stages(data: Raw) -> Chart:
    screens: dict[str, Raw] = {raw["name"]: raw for raw in data["screens"]}
    groups: Mapping[str, Raw] = data["caller_groups"]
    return Chart(
        screens={
            UiScreen(name): _screen_chart(raw, screens, groups)
            for name, raw in screens.items()
            if name in _SCREEN_VALUES
        },
        groups=tuple(_group(name, raw) for name, raw in groups.items()),
    )


def _screen_chart(raw: Raw, screens: Mapping[str, Raw], groups: Mapping[str, Raw]) -> ScreenChart:
    transitions: list[Transition] = []
    auto: AutoButton | None = None
    unit_list: UnitListButton | None = None
    danger: list[RatioRect] = []
    for button in raw["buttons"]:
        name: str = button["name"]
        rect = _rect(button.get("rect"))
        deadline = float(button["deadline"])
        if button.get("forbidden", False):
            danger.extend(() if rect is None else (rect,))
        elif name.endswith(AUTO_SUFFIX):
            auto = AutoButton(name, rect, deadline)
        elif name.endswith(UNIT_LIST_SUFFIX):
            unit_list = UnitListButton(name, rect, _rect(button.get("closed_rect")), deadline)
        elif targets := _screens(_button_targets(button, groups), screens, groups):
            gesture = Gesture(button.get("gesture", Gesture.TAP.value))
            duration = button.get("duration")
            transitions.append(
                Transition(
                    name,
                    rect,
                    targets,
                    deadline,
                    gesture,
                    bool(button.get("dynamic", False)),
                    None if duration is None else float(duration),
                )
            )
    waits = _screens(raw.get("game_to", ()), screens, groups)
    return ScreenChart(tuple(transitions), auto, unit_list, waits, tuple(danger))


def _button_targets(button: Raw, groups: Mapping[str, Raw]) -> Iterable[str]:
    if "to_group" in button:
        return groups[button["to_group"]]["entry"]
    return button["to"]


def _screens(
    names: Iterable[str], screens: Mapping[str, Raw], groups: Mapping[str, Raw]
) -> tuple[UiScreen, ...]:
    return tuple(UiScreen(name) for name in _resolve(names, screens, groups))


def _resolve(
    names: Iterable[str], screens: Mapping[str, Raw], groups: Mapping[str, Raw]
) -> tuple[str, ...]:
    resolved: list[str] = []
    visited: set[str] = set()
    for name in names:
        _visit(name, screens, groups, visited, resolved)
    return tuple(resolved)


def _visit(
    name: str,
    screens: Mapping[str, Raw],
    groups: Mapping[str, Raw],
    visited: set[str],
    resolved: list[str],
) -> None:
    if name in visited:
        return
    visited.add(name)
    raw = screens[name]
    if raw["kind"] not in PASS_THROUGH_KINDS:
        resolved.append(name)
        return
    afters = [target for button in raw["buttons"] for target in _button_targets(button, groups)]
    for after in (*afters, *raw.get("game_to", ())):
        _visit(after, screens, groups, visited, resolved)


def _group(name: str, raw: Raw) -> Group:
    entry = frozenset(UiScreen(screen) for screen in raw["entry"])
    inside = frozenset(UiScreen(screen) for screen in raw["inside"])
    return Group(name, entry, entry | inside, bool(raw.get("recall_entry", False)))


def _rect(raw: Any) -> RatioRect | None:
    return None if raw is None else RatioRect(*raw)
