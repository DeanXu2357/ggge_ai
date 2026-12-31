"""The places on the screen where a tap or a tap mark works, and the camera moves to them.

Each cell here is a screen cell of one frame, and nothing here knows the map. The HUD stays still on
the screen when the camera moves, so a place that works in this frame works after a move also.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

from ggge_ai_2.belief.contract import CameraView, CellReading, Edge, MapReading
from ggge_ai_2.cells import ScreenCell

# The cells that the camera moves: x to the right, y down.
Move = tuple[int, int]

# The free cells that a unit needs on each side for a tap (user ruling, 2026-12-05). In run
# 20261205-161313, frames 1053 to 1509, a tap on a unit in the top row of the screen showed its
# panel, but the unit never read as locked.
UNIT_MARGIN = 1


def in_frame(camera: CameraView, cell: ScreenCell) -> bool:
    """Return True when no edge of the screen cuts the cell. The HUD can be over the cell, and the
    cell can be beyond a border of the map."""
    (x, y), (centre, _), (top, bottom) = cell, camera.centre, _top_and_bottom(camera)
    if y < top or y + 1 > bottom:
        return False
    widening = (camera.bottom_columns - camera.top_columns) / camera.rows
    # The side edges are straight lines, so the narrower end of the cell decides.
    half = min(camera.top_columns + widening * (row - top) for row in (y, y + 1)) / 2
    return centre - half <= x and x + 1 <= centre + half


def _top_and_bottom(camera: CameraView) -> tuple[float, float]:
    """Return the rows of the top edge and of the bottom edge of the screen."""
    # The tilt puts more rows above the middle of the screen than below it, in the ratio of the
    # columns at the two edges.
    share = camera.top_columns / (camera.top_columns + camera.bottom_columns)
    top = camera.centre[1] - camera.rows * share
    return top, top + camera.rows


def reach(camera: CameraView) -> tuple[int, int]:
    """Return the whole cells from the middle of the screen to its edge, on x and on y."""
    return math.floor(camera.top_columns / 2), math.floor(camera.rows / 2)


def after_move(cell: ScreenCell, move: Move) -> ScreenCell:
    """Return where the content of 'cell' shows after the camera moves."""
    return ScreenCell((cell[0] - move[0], cell[1] - move[1]))


def box_places(reading: MapReading) -> frozenset[ScreenCell]:
    """Return the places where an empty cell shows its terrain box.

    The box covers the cell above, and a box with more than one icon is wider than a cell. So the
    cells left and right of the cell and of the cell above must show too (user ruling, 2026-12-06).
    """
    shown = _squares(reading.camera) - reading.covered_cells
    return frozenset(
        cell for cell in shown if shown.issuperset(_block(cell, left=1, up=1, right=1, down=0))
    )


def unit_places(reading: MapReading, size: tuple[int, int]) -> frozenset[ScreenCell]:
    """Return the places where a tap locks a unit of 'size' whose first cell is there. No HUD that
    the tap opens covers the unit or its margin."""
    free, margin = _always_shown(reading), UNIT_MARGIN
    right, down = size[0] - 1 + margin, size[1] - 1 + margin
    return frozenset(
        cell for cell in free if free.issuperset(_block(cell, margin, margin, right, down))
    )


def move_toward(camera: CameraView, target: ScreenCell) -> Move | None:
    """Return the move that brings the target nearest to the middle of the screen, at most the
    range of the camera on each axis, or None when the target is there."""

    def step(start: int, middle: float, cells: int) -> int:
        longest = max(1, cells)
        return max(-longest, min(longest, round(start + 0.5 - middle)))

    (x, y), (reach_x, reach_y) = camera.centre, reach(camera)
    move = (step(target[0], x, reach_x), step(target[1], y, reach_y))
    return None if move == (0, 0) else move


def moves_onto(
    places: Iterable[ScreenCell], target: ScreenCell, room: Mapping[Edge, int]
) -> list[Move]:
    """Return each move that brings the target onto one of the places. No move goes toward a border
    farther than its 'room'."""
    moves = ((target[0] - x, target[1] - y) for x, y in places)
    return [move for move in moves if move != (0, 0) and _within_room(room, move)]


def length(move: Move) -> int:
    return abs(move[0]) + abs(move[1])


def mark_stays_visible(reading: MapReading, mark: ScreenCell, move: Move) -> bool:
    places = (after_move(mark, landing) for landing in _landings(move))
    return all(
        in_frame(reading.camera, place) and place not in reading.max_covered_cells
        for place in places
    )


def mark_can_hide(reading: MapReading, mark: ScreenCell, move: tuple[float, float]) -> bool:
    """Return True when the mark can be out of sight after the move. The camera can stop one cell
    away from the asked place."""
    asked = after_move(mark, (round(move[0]), round(move[1])))
    return not _always_shown(reading).issuperset(_block(asked, 1, 1, 1, 1))


def cell_for_mark(reading: MapReading, move: Move) -> ScreenCell | None:
    """Return the empty cell to tap so that its mark stays visible after the move, nearest to the
    middle of the readable cells after the move, or None."""
    readable = [cell for cell, seen in reading.cells.items() if seen is not CellReading.UNREADABLE]
    candidates = [
        cell
        for cell in readable
        if reading.cells[cell] is CellReading.EMPTY and mark_stays_visible(reading, cell, move)
    ]
    if not candidates:
        return None
    xs, ys = zip(*readable, strict=True)
    middle_x, middle_y = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    _, longer = _landings(move)

    def distance(cell: ScreenCell) -> float:
        x, y = after_move(cell, longer)
        return abs(x - middle_x) + abs(y - middle_y)

    return min(candidates, key=lambda cell: (distance(cell), cell))


def _squares(camera: CameraView) -> frozenset[ScreenCell]:
    (centre, _), half = camera.centre, camera.top_columns / 2
    top, bottom = _top_and_bottom(camera)
    return frozenset(
        cell
        for x in range(math.floor(centre - half), math.ceil(centre + half))
        for y in range(math.floor(top), math.ceil(bottom))
        if in_frame(camera, cell := ScreenCell((x, y)))
    )


def _always_shown(reading: MapReading) -> frozenset[ScreenCell]:
    return _squares(reading.camera) - reading.max_covered_cells


def _block(cell: ScreenCell, left: int, up: int, right: int, down: int) -> set[ScreenCell]:
    x, y = cell
    return {
        ScreenCell((column, row))
        for column in range(x - left, x + right + 1)
        for row in range(y - up, y + down + 1)
    }


def _landings(move: Move) -> tuple[Move, Move]:
    """Return the move and the move that is one cell longer on each axis. The camera can move
    one cell more than the swipe asks (run 20261204-235128, frame 219)."""
    x, y = move
    return move, (x + (x > 0) - (x < 0), y + (y > 0) - (y < 0))


def _within_room(room: Mapping[Edge, int], move: Move) -> bool:
    x, y = move
    toward = ((Edge.RIGHT, x), (Edge.LEFT, -x), (Edge.BOTTOM, y), (Edge.TOP, -y))
    return all(cells <= room.get(edge, cells) for edge, cells in toward)
