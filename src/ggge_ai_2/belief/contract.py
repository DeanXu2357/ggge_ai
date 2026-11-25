from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol, Self

import numpy as np

from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisim.contract import (
    Outcome,
    ScreenHistory,
    UiAutoMode,
    UiScreen,
    UiState,
    UiUnitList,
)

ScreenPoint = tuple[int, int]
# A cell is (column, row) of a map cell that the frame shows whole and that no element
# covers. (0, 0) is the top-left corner of the box around these cells.
ViewCell = tuple[int, int]


class Phase(StrEnum):
    PLAYER = "player"
    NON_PLAYER = "non_player"


class CellReading(StrEnum):
    OCCUPIED = "occupied"
    EMPTY = "empty"
    UNREADABLE = "unreadable"


class Edge(StrEnum):
    TOP = "top"
    BOTTOM = "bottom"
    LEFT = "left"
    RIGHT = "right"


class Marker(StrEnum):
    MOVE_RANGE = "move_range"
    THREAT = "threat"
    WEAPON_RANGE = "weapon_range"
    ENEMY_MOVE_RANGE = "enemy_move_range"


@dataclass(frozen=True)
class UnitReading:
    pos: ViewCell
    size: tuple[int, int]
    controllable: bool | None
    selected: bool
    enemy_selected: bool
    cropped: bool = False


class PanelIcon(StrEnum):
    RED = "red"
    BLUE = "blue"
    YELLOW = "yellow"
    GRAY = "gray"


class PilotState(StrEnum):
    NORMAL = "一般"
    STRONG = "強勢"
    SUPER_STRONG = "超強勢"
    SUPER_STRIKE = "超一擊"


# Two crops of one name differ in some pixels, so compare two templates by their similarity.
# Equality is identity.
@dataclass(frozen=True, eq=False)
class NameTemplate:
    mask: np.ndarray


@dataclass(frozen=True)
class MechPanel:
    icon: PanelIcon | None
    name: NameTemplate | None
    hp: int | None
    en: int | None
    hp_change: int | None
    en_change: int | None
    overlay: str | None


@dataclass(frozen=True)
class PilotPanel:
    icon: PanelIcon | None
    name: NameTemplate | None
    mp: int | None
    mp_max: int | None
    state: PilotState | None
    damage: int | None
    chance_step: int | None


@dataclass(frozen=True)
class UnitPanel:
    mech: MechPanel
    pilot: PilotPanel


class Terrain(StrEnum):
    AIR = "air"
    GROUND = "ground"
    SPACE = "space"
    SURFACE = "surface"
    UNDERWATER = "underwater"


@dataclass(frozen=True)
class TapMarkReading:
    cell: ViewCell
    terrain: tuple[Terrain, ...] | None


@dataclass(frozen=True)
class CellPlace:
    center: ScreenPoint
    corners: tuple[ScreenPoint, ScreenPoint, ScreenPoint, ScreenPoint]


@dataclass(frozen=True)
class MapReading:
    cells: Mapping[ViewCell, CellReading]
    borders: frozenset[Edge]
    units: tuple[UnitReading, ...]
    markers: Mapping[ViewCell, frozenset[Marker]]
    places: Mapping[ViewCell, CellPlace]
    panel: UnitPanel | None
    enemy_panel: UnitPanel | None
    tap_mark: TapMarkReading | None = None


class ParameterKind(StrEnum):
    # No mark: the number has no bonus.
    TOTAL = "total"
    # The ▲ mark: the total with the bonus.
    RAISED_TOTAL = "raised_total"
    # The + mark: the bonus only.
    BONUS = "bonus"


@dataclass(frozen=True)
class Parameter:
    value: int
    kind: ParameterKind


@dataclass(frozen=True)
class MechCondition:
    level: int | None
    hp: int | None
    en: int | None
    movement: int | None
    power: int | None


@dataclass(frozen=True)
class PilotCondition:
    level: int | None
    sp: int | None
    mp: int | None
    mp_max: int | None
    state: PilotState | None
    damage: int | None
    power: int | None
    support_attack: int | None
    support_defense: int | None
    chance_step: int | None


@dataclass(frozen=True)
class MechParameters:
    level: int | None
    hp: Parameter | None
    en: Parameter | None
    movement: Parameter | None
    attack: Parameter | None
    defense: Parameter | None
    mobility: Parameter | None


@dataclass(frozen=True)
class PilotParameters:
    level: int | None
    ranged: Parameter | None
    melee: Parameter | None
    awaken: Parameter | None
    defense: Parameter | None
    reaction: Parameter | None
    sp: Parameter | None


@dataclass(frozen=True)
class UnitDetailReading:
    total_power: int | None
    mech_condition: MechCondition | None
    pilot_condition: PilotCondition | None
    mech_parameters: MechParameters | None
    pilot_parameters: PilotParameters | None


class DomainState(Protocol):
    def absorb(self, intent: object, outcome: Outcome | None) -> Self: ...


class ScreenLock(StrEnum):
    ICON = "icon"
    DIM = "dim"


class Passing(StrEnum):
    WAIT = "wait"
    TAP_TO_CONTINUE = "tap_to_continue"


class UiSource(StrEnum):
    ASSUMED = "assumed"
    SEEN = "seen"
    LOST = "lost"


@dataclass(frozen=True)
class UiBasis:
    source: UiSource
    frame_seq: int | None = None


@dataclass(frozen=True)
class Sensed:
    still: StillWindow
    # None on a lock, on a passing screen, and on a frame that the interpreter does not know.
    screen: UiScreen | None = None
    screen_lock: ScreenLock | None = None
    passing: Passing | None = None
    auto: UiAutoMode | None = None
    unit_list: UiUnitList | None = None
    phase: Phase | None = None
    turn: int | None = None
    map: MapReading | None = None
    detail: UnitDetailReading | None = None


@dataclass(frozen=True)
class Belief:
    ui: UiState | None
    ui_basis: UiBasis
    domain: DomainState
    screen_lock: ScreenLock | None = None
    passing: Passing | None = None
    # Every sense of the run, in time order.
    history: tuple[Sensed, ...] = ()

    @property
    def current_still(self) -> StillWindow | None:
        """The still window of the current sense, or None before the first sense."""
        return self.history[-1].still if self.history else None

    def update(self, sensed: Sensed) -> Belief:
        ui = (
            None
            if sensed.screen is None
            else UiState(sensed.screen, sensed.auto, sensed.unit_list)
        )
        return replace(
            self,
            ui=ui,
            ui_basis=UiBasis(
                UiSource.LOST if ui is None else UiSource.SEEN, sensed.still.frame_seq
            ),
            screen_lock=sensed.screen_lock,
            passing=sensed.passing,
            history=(*self.history, sensed),
        )


def screen_changes(belief: Belief) -> tuple[Sensed, ...]:
    """Return the senses of the history that show a screen other than the screen before."""
    changes: list[Sensed] = []
    for sensed in belief.history:
        if sensed.screen is not None and (not changes or changes[-1].screen is not sensed.screen):
            changes.append(sensed)
    return tuple(changes)


def screen_history(belief: Belief) -> ScreenHistory:
    screens = tuple(sensed.screen for sensed in screen_changes(belief) if sensed.screen is not None)
    if screens and belief.ui is not None and screens[-1] is belief.ui.screen:
        return screens[:-1]
    return screens
