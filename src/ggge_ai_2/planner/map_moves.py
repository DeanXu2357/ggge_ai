"""The actions on the map and the moves of the map view that the planners share."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from ggge_ai_2.belief.contract import CellReading, Edge, MapReading, ScreenPoint
from ggge_ai_2.cells import ScreenCell, WorldCell
from ggge_ai_2.mapgeom.contract import MapJudgment, UnitId
from ggge_ai_2.planner.world_camera import WorldCamera, on_screen
from ggge_ai_2.uisearch.contract import Allowed
from ggge_ai_2.uisim.contract import Operation, UiOperation, UiScreen

Move = tuple[int, int]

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


def cells_read(latest: MapReading, camera: WorldCamera) -> frozenset[WorldCell]:
    """Return the world cells that the frame reads: the range of the camera without the cells that
    the HUD covers."""
    return frozenset(camera.to_world(cell) for cell in latest.cells)


def is_readable(reading: MapReading, cell: ScreenCell) -> bool:
    return reading.cells.get(cell, CellReading.UNREADABLE) is not CellReading.UNREADABLE


def stays_visible(reading: MapReading, cell: ScreenCell) -> bool:
    """Return True when the cell is readable and no HUD can cover it at this camera place."""
    return is_readable(reading, cell) and cell not in reading.max_covered_cells


def landings(move: Move) -> tuple[Move, Move]:
    """Return the move and the move that is one cell longer on each axis. The camera can move
    one cell more than the swipe asks (run 20261204-235128, frame 219)."""
    x, y = move
    return move, (x + (x > 0) - (x < 0), y + (y > 0) - (y < 0))


def is_free(latest: MapReading, cell: ScreenCell) -> bool:
    """Return True when the square is on the screen and no HUD can cover it.

    The HUD stays still on the screen when the camera moves, so the square is free after a move
    also. It can be beyond a border of the map in this frame.
    """
    return on_screen(latest.camera, cell) and cell not in latest.max_covered_cells


def mark_stays_visible(latest: MapReading, mark: ScreenCell, move: Move) -> bool:
    return all(is_free(latest, ScreenCell((mark[0] - x, mark[1] - y))) for x, y in landings(move))


def cell_for_mark(latest: MapReading, move: Move) -> ScreenCell | None:
    """Return the empty cell to tap so that its mark stays visible after the move, nearest
    to the middle of the view after the move, or None."""
    readable = [cell for cell in latest.cells if is_readable(latest, cell)]
    if not readable:
        return None
    _, longer = landings(move)
    middle_x = (min(x for x, _ in readable) + max(x for x, _ in readable)) / 2
    middle_y = (min(y for _, y in readable) + max(y for _, y in readable)) / 2
    candidates = [
        cell
        for cell, seen in latest.cells.items()
        if seen is CellReading.EMPTY and mark_stays_visible(latest, cell, move)
    ]
    return min(
        candidates,
        key=lambda cell: (
            abs(cell[0] - longer[0] - middle_x) + abs(cell[1] - longer[1] - middle_y),
            cell,
        ),
        default=None,
    )


def view_centre(current: frozenset[WorldCell]) -> WorldCell:
    left, right = min(x for x, _ in current), max(x for x, _ in current)
    top, bottom = min(y for _, y in current), max(y for _, y in current)
    return WorldCell(((left + right) // 2, (top + bottom) // 2))


def move_toward(camera: WorldCamera, target: WorldCell) -> Move | None:
    """Return the move that brings the target nearest to the middle of the screen, at most the
    range of the camera on each axis, or None when the target is there."""

    def step(start: int, middle: float, extent: float) -> int:
        reach = max(1, math.floor(extent))
        return max(-reach, min(reach, round(start + 0.5 - middle)))

    (x, y), extent = camera.centre, camera.view.extent
    move = (step(target[0], x, extent[0]), step(target[1], y, extent[1]))
    return None if move == (0, 0) else move


def _within_room(room: Mapping[Edge, int], move: Move) -> bool:
    x, y = move
    toward = ((Edge.RIGHT, x), (Edge.LEFT, -x), (Edge.BOTTOM, y), (Edge.TOP, -y))
    return all(cells <= room.get(edge, cells) for edge, cells in toward)


def move_to_place(
    latest: MapReading,
    camera: WorldCamera,
    target: WorldCell,
    room: Mapping[Edge, int],
    fits: Callable[[ScreenCell, WorldCamera], bool],
    gain: Callable[[WorldCamera], int] = lambda after: 0,
) -> Move | None:
    """Return the camera move that puts 'target' on the nearest other screen cell that 'fits'
    accepts, or None when 'fits' accepts no screen cell. 'fits' gets the screen cell and the
    camera after the move. The move does not go toward a border farther than its 'room'. A
    place after the move with a higher 'gain' comes before a nearer place.

    The HUD stays still on the screen when the camera moves, so a screen cell that is readable in
    this frame is readable after the move.
    """
    x, y = camera.to_screen(target)
    moves: list[Move] = []
    for cell in latest.cells:
        move = (x - cell[0], y - cell[1])
        if move != (0, 0) and _within_room(room, move) and fits(cell, camera.after(move)):
            moves.append(move)
    return min(
        moves,
        key=lambda move: (
            -gain(camera.after(move)),
            abs(move[0]) + abs(move[1]),
            move,
        ),
        default=None,
    )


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
