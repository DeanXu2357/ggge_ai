from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from ggge_ai_2.uisim.contract import RatioRect, UiScreen


class Gesture(StrEnum):
    TAP = "tap"
    LONG_PRESS = "long_press"
    SWIPE_X = "swipe_x"
    SWIPE_Y = "swipe_y"


@dataclass(frozen=True)
class Transition:
    button: str
    rect: RatioRect | None
    targets: tuple[UiScreen, ...]
    deadline: float
    gesture: Gesture = Gesture.TAP
    # True when the screen content gives the place of the button, so the rect is an area.
    dynamic: bool = False
    # The swipe time in seconds. None uses the default swipe time.
    duration: float | None = None


@dataclass(frozen=True)
class AutoButton:
    button: str
    rect: RatioRect | None
    deadline: float


@dataclass(frozen=True)
class UnitListButton:
    button: str
    open_rect: RatioRect | None
    closed_rect: RatioRect | None
    deadline: float


@dataclass(frozen=True)
class ScreenChart:
    transitions: tuple[Transition, ...] = ()
    auto: AutoButton | None = None
    unit_list: UnitListButton | None = None
    waits: tuple[UiScreen, ...] = ()
    danger: tuple[RatioRect, ...] = ()


@dataclass(frozen=True)
class Group:
    name: str
    entry: frozenset[UiScreen]
    members: frozenset[UiScreen]
    recall_entry: bool = False


@dataclass(frozen=True)
class Chart:
    screens: Mapping[UiScreen, ScreenChart]
    groups: tuple[Group, ...]
