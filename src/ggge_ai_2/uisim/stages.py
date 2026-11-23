from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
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
from ggge_ai_2.uisim.contract import RatioRect, UiScreen

AUTO_SUFFIX = "__auto"
UNIT_LIST_SUFFIX = "__unit_list"
PASS_THROUGH_KINDS = frozenset({"animation", "loading"})
_SCREEN_VALUES = frozenset(screen.value for screen in UiScreen)

Raw = Mapping[str, Any]


def load_chart(path: Path) -> Chart:
    return chart_from_stages(json.loads(path.read_text(encoding="utf-8")))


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
            transitions.append(Transition(name, rect, targets, deadline, gesture))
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
