"""The actions on the map and the moves of the map view that the planners share."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from ggge_ai_2.belief.contract import Edge, MapReading, ScreenPoint
from ggge_ai_2.cells import ScreenCell, WorldCell
from ggge_ai_2.mapgeom.contract import MapJudgment, UnitId
from ggge_ai_2.uisearch.contract import Allowed
from ggge_ai_2.uisim.contract import Operation, UiOperation, UiScreen

OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW
MENU = UiScreen.SELECT_ACTION_IN_BATTLE

SUMMARY = UiScreen.UNIT_DETAIL_SUMMARY
# Every tab shows the same left column. The '武裝、技能' tab also holds the list.
DETAIL_TAB = UiScreen.UNIT_DETAIL_ACTION
WEAPON_INFO = UiScreen.WEAPON_INFO_IN_UNIT_DETAIL
ABILITY_TAB = UiScreen.UNIT_DETAIL_ABILITY
COMBINATION_TAB = UiScreen.UNIT_DETAIL_STATE
MECH_PROPERTY = UiScreen.MECH_PROPERTY_LIST_IN_UNIT_DETAIL
DETAIL_PAGES = frozenset(
    {
        SUMMARY,
        DETAIL_TAB,
        COMBINATION_TAB,
        ABILITY_TAB,
        WEAPON_INFO,
        MECH_PROPERTY,
    }
)


@dataclass(frozen=True)
class UiAction:
    operation: Operation
    # The frame point to tap for an operation whose tap area the screen content places.
    point: ScreenPoint | None = None
    # True to swipe from the end to the start of a swipe operation.
    reverse: bool = False


@dataclass(frozen=True)
class TapEnemy:
    cell: ScreenCell


@dataclass(frozen=True)
class TapEmpty:
    cell: ScreenCell


# A tap on a unit that the player controls. It opens the command menu of the unit.
@dataclass(frozen=True)
class TapAlly:
    cell: ScreenCell


@dataclass(frozen=True)
class MoveCamera:
    # The cells that the camera moves: x to the right, y down.
    move: tuple[float, float]


class CameraRoom(Protocol):
    def __call__(self, latest: MapReading, /) -> Mapping[Edge, int]:
        """Return the whole cells that the camera can still move toward each border that
        'latest' shows. A border that does not show has no entry."""
        ...


@dataclass(frozen=True)
class Wait:
    pass


def view_centre(current: frozenset[WorldCell]) -> WorldCell:
    left, right = min(x for x, _ in current), max(x for x, _ in current)
    top, bottom = min(y for _, y in current), max(y for _, y in current)
    return WorldCell(((left + right) // 2, (top + bottom) // 2))


def unit_anchors(judgment: MapJudgment) -> dict[UnitId, WorldCell]:
    anchors: dict[UnitId, WorldCell] = {}
    for cell, unit_id in judgment.unit_cells.items():
        anchors[unit_id] = min(anchors.get(unit_id, cell), cell)
    return anchors


# '待機' also leads to the overview, but it ends the action of the unit.
# Warning: the button '待機' is also named '__wait'. Only the wait that the uisim adds has no
# gesture.
def way_back(operation: Operation) -> bool:
    return operation.gesture is None or operation.name.endswith(("__back", "__close"))


def in_detail(operation: Operation) -> bool:
    return (
        operation.precondition.screen in DETAIL_PAGES
        and bool(operation.outcomes)
        and all(outcome.then.screen in DETAIL_PAGES for outcome in operation.outcomes)
    )


def open_detail(press: UiOperation) -> Allowed:
    return lambda operation: operation.name == press or in_detail(operation)
