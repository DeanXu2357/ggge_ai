"""The actions on the map and the moves of the map view that the planners share."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from math import hypot

from ggge_ai_2.belief.contract import CellReading, MapReading, ScreenPoint, ViewCell
from ggge_ai_2.mapgeom.contract import MapCell, MapJudgment, UnitId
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
class Area:
    left: int
    top: int
    right: int
    bottom: int


@dataclass(frozen=True)
class UiAction:
    operation: Operation
    # The frame point to tap for an operation whose tap area the screen content places.
    point: ScreenPoint | None = None
    # True to swipe from the end to the start of a swipe operation.
    reverse: bool = False


@dataclass(frozen=True)
class TapEnemy:
    cell: ViewCell


@dataclass(frozen=True)
class TapEmpty:
    cell: ViewCell


# A tap on a unit that the player controls. It opens the command menu of the unit.
@dataclass(frozen=True)
class TapAlly:
    cell: ViewCell


@dataclass(frozen=True)
class SwipeMap:
    start: ScreenPoint
    end: ScreenPoint
    duration: float


@dataclass(frozen=True)
class Wait:
    pass


# These values are hypotheses. They apply only to the test phone R5CRC37JBYJ
# (2340x1080). The cell size comes from frame rec20261014-639.
CELL_PIXELS = 125
# A drag shorter than half a cell cannot reliably pan the map after clamping.
MIN_SWIPE_PIXELS = CELL_PIXELS // 2
SWIPE_CENTRE = (1170, 450)
SWIPE_AREA = Area(150, 150, 2190, 720)
# A slow start of a 1.0 s drag on a unit counted as a long press and opened the unit
# detail (run 20261115-235349). A shorter drag lowers the chance.
SWIPE_DURATION = 0.5


def shift_to_map(current: frozenset[MapCell], view_cells: Iterable[tuple[int, int]]) -> Move:
    cells = list(view_cells)
    return (
        min(x for x, _ in current) - min(x for x, _ in cells),
        min(y for _, y in current) - min(y for _, y in cells),
    )


def is_readable(reading: MapReading, cell: tuple[int, int]) -> bool:
    return reading.cells.get(cell, CellReading.UNREADABLE) is not CellReading.UNREADABLE


def cell_for_mark(latest: MapReading, move: Move) -> tuple[int, int] | None:
    """Return the empty cell to tap so that its mark stays readable after the move, nearest
    to the middle of the view after the move, or None."""
    readable = [cell for cell in latest.cells if is_readable(latest, cell)]
    if not readable:
        return None
    middle_x = (min(x for x, _ in readable) + max(x for x, _ in readable)) / 2
    middle_y = (min(y for _, y in readable) + max(y for _, y in readable)) / 2
    candidates = [
        cell
        for cell, seen in latest.cells.items()
        if seen is CellReading.EMPTY and is_readable(latest, (cell[0] - move[0], cell[1] - move[1]))
    ]
    return min(
        candidates,
        key=lambda cell: (
            abs(cell[0] - move[0] - middle_x) + abs(cell[1] - move[1] - middle_y),
            cell,
        ),
        default=None,
    )


def view_centre(current: frozenset[MapCell]) -> MapCell:
    left, right = min(x for x, _ in current), max(x for x, _ in current)
    top, bottom = min(y for _, y in current), max(y for _, y in current)
    return ((left + right) // 2, (top + bottom) // 2)


def in_view_range(current: frozenset[MapCell], cell: MapCell) -> bool:
    """Return True when 'cell' is in the rectangle of the view. The HUD can hide such a cell."""
    left, right = min(x for x, _ in current), max(x for x, _ in current)
    top, bottom = min(y for _, y in current), max(y for _, y in current)
    return left <= cell[0] <= right and top <= cell[1] <= bottom


def move_toward(current: frozenset[MapCell], targets: Sequence[MapCell]) -> Move | None:
    left, right = min(x for x, _ in current), max(x for x, _ in current)
    top, bottom = min(y for _, y in current), max(y for _, y in current)
    centre = view_centre(current)
    reach = (max(1, (right - left) // 2), max(1, (bottom - top) // 2))
    for target in targets:
        move = (
            max(-reach[0], min(reach[0], target[0] - centre[0])),
            max(-reach[1], min(reach[1], target[1] - centre[1])),
        )
        if move != (0, 0):
            return move
    return None


def unit_anchors(judgment: MapJudgment) -> dict[UnitId, MapCell]:
    anchors: dict[UnitId, MapCell] = {}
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


def swipe_map(latest: MapReading, drag: tuple[int, int]) -> SwipeMap | None:
    if drag == (0, 0):
        return None
    area = SWIPE_AREA
    # A swipe that starts on a unit opens the unit detail as a long press
    # (run 20261115-235349), so the swipe starts on an empty cell inside the safe area.
    starts = [
        place.center
        for cell, place in latest.places.items()
        if latest.cells.get(cell) is CellReading.EMPTY
        and area.left <= place.center[0] <= area.right
        and area.top <= place.center[1] <= area.bottom
    ]
    if not starts:
        if _point_in_non_empty(latest, SWIPE_CENTRE):
            return None
        starts = [SWIPE_CENTRE]
    centre_x, centre_y = SWIPE_CENTRE

    def rank(start: ScreenPoint) -> tuple[float, float]:
        scale, end = _fit_swipe(start, drag, area)
        mid_x = (start[0] + end[0]) / 2
        mid_y = (start[1] + end[1]) / 2
        return (-scale, (mid_x - centre_x) ** 2 + (mid_y - centre_y) ** 2)

    start = min(starts, key=rank)
    _, end = _fit_swipe(start, drag, area)
    if not _matches_intent(start, end, drag):
        return None
    return SwipeMap(start, end, SWIPE_DURATION)


def _fit_swipe(start: ScreenPoint, drag: tuple[int, int], area: Area) -> tuple[float, ScreenPoint]:
    """Scale 'drag' uniformly so the swipe stays inside 'area' without skewing its direction."""
    sx, sy = start
    dx, dy = drag
    scale = 1.0
    if dx > 0:
        scale = min(scale, (area.right - sx) / dx)
    elif dx < 0:
        scale = min(scale, (area.left - sx) / dx)
    if dy > 0:
        scale = min(scale, (area.bottom - sy) / dy)
    elif dy < 0:
        scale = min(scale, (area.top - sy) / dy)
    scale = max(0.0, scale)
    end = (
        min(max(round(sx + scale * dx), area.left), area.right),
        min(max(round(sy + scale * dy), area.top), area.bottom),
    )
    return scale, end


def _matches_intent(start: ScreenPoint, end: ScreenPoint, drag: tuple[int, int]) -> bool:
    dx, dy = drag
    desired = hypot(dx, dy)
    if desired == 0.0:
        return False
    ax, ay = end[0] - start[0], end[1] - start[1]
    actual = hypot(ax, ay)
    if actual < min(desired, MIN_SWIPE_PIXELS):
        return False
    return ax * dx + ay * dy > 0


def _point_in_non_empty(latest: MapReading, point: ScreenPoint) -> bool:
    px, py = point
    for cell, place in latest.places.items():
        if latest.cells.get(cell) is CellReading.EMPTY:
            continue
        xs = [corner[0] for corner in place.corners]
        ys = [corner[1] for corner in place.corners]
        if min(xs) <= px <= max(xs) and min(ys) <= py <= max(ys):
            return True
    return False
