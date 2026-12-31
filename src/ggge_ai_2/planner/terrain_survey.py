from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import ClassVar

from ggge_ai_2.belief.contract import (
    CameraView,
    CellReading,
    Edge,
    MapReading,
    Terrain,
    UnitDetailReading,
)
from ggge_ai_2.cells import ScreenCell, WorldCell, to_screen
from ggge_ai_2.mapgeom.contract import MapJudgment
from ggge_ai_2.planner.screen_places import (
    Move,
    after_move,
    box_places,
    length,
    moves_onto,
)

log = logging.getLogger(__name__)


def unit_frames(
    details: Mapping[WorldCell, Sequence[UnitDetailReading]],
) -> dict[WorldCell, Terrain]:
    """Return the last terrain in the blue frame of each unit, by the anchor of the unit."""
    found: dict[WorldCell, Terrain] = {}
    for anchor, readings in details.items():
        for reading in readings:
            panel = reading.terrain_adaptability
            if panel is not None and panel.current is not None:
                found[anchor] = panel.current
    return found


@dataclass
class TerrainSurvey:
    """Keep the terrain boxes of the finished map, and the tries of the cells without one.

    The planner chooses each action.
    """

    MAX_TRIES: ClassVar[int] = 2

    judgment: MapJudgment
    boxes: dict[WorldCell, frozenset[Terrain]]
    # Why the survey did not read a cell or a unit.
    unread: dict[WorldCell, str] = field(default_factory=lambda: dict[WorldCell, str](), init=False)
    _tries: Counter[WorldCell] = field(default_factory=lambda: Counter[WorldCell](), init=False)
    # The place on the screen of the last failed tap on a cell.
    _failed_places: dict[WorldCell, ScreenCell] = field(
        default_factory=lambda: dict[WorldCell, ScreenCell](), init=False
    )
    # The world cell at the top left of the screen when the last move to a border began.
    _border_move_from: WorldCell | None = field(default=None, init=False)
    _approaches: Counter[WorldCell] = field(
        default_factory=lambda: Counter[WorldCell](), init=False
    )

    def empty_cells(self) -> set[WorldCell]:
        """Return the empty cells that still need a terrain box."""
        return (
            self.judgment.cells.keys()
            - self.judgment.unit_cells.keys()
            - self.boxes.keys()
            - self.unread.keys()
        )

    def record(self, cell: WorldCell, terrains: frozenset[Terrain]) -> None:
        if cell in self.boxes or cell in self.judgment.unit_cells:
            return
        self.boxes[cell] = terrains
        self.unread.pop(cell, None)

    def fail(self, cell: WorldCell, reason: str, place: ScreenCell, frame_seq: int) -> None:
        """Count a failed tap on an empty cell that was at 'place' on the screen."""
        if cell not in self.empty_cells():
            return
        self._tries[cell] += 1
        self._failed_places[cell] = place
        log.warning(
            "terrain tap failed",
            extra={
                "cell": cell,
                "reason": reason,
                "tries": self._tries[cell],
                "frame_seq": frame_seq,
            },
        )
        if self._tries[cell] >= self.MAX_TRIES:
            self.give_up((cell,), reason)

    def give_up(self, cells: Iterable[WorldCell], reason: str) -> None:
        for cell in sorted(cells):
            self.unread[cell] = reason
            log.warning("terrain unread", extra={"cell": cell, "reason": reason})

    def borders(self, cell: WorldCell) -> frozenset[Edge]:
        """Return the map borders that the box of 'cell' crosses.

        The box stands above its cell, and a box with more than one icon is wider than the cell.
        Such a cell gets a tap only with the camera at each of these borders (user ruling,
        2026-12-31).
        """
        columns, rows = self.judgment.columns, self.judgment.rows
        crossed = {
            Edge.TOP: rows.start_closed and cell[1] == 0,
            Edge.LEFT: columns.start_closed and cell[0] == 0,
            Edge.RIGHT: columns.end_closed and cell[0] == columns.length - 1,
        }
        return frozenset(edge for edge, crosses in crossed.items() if crosses)

    def tappable(
        self, reading: MapReading, origin: WorldCell, room: Mapping[Edge, int]
    ) -> ScreenCell | None:
        """Return the first place, row by row, where a tap reads a missing box. A cell with a
        failed try comes after the others."""
        places = box_places(reading)
        found: list[tuple[int, int, int]] = []
        for cell in self.empty_cells():
            at = to_screen(origin, cell)
            if (
                at in places
                and reading.cells.get(at) is CellReading.EMPTY
                and all(room.get(edge) == 0 for edge in self.borders(cell))
                and at != self._failed_place(cell)
            ):
                found.append((self._tries[cell], at[1], at[0]))
        if not found:
            return None
        _, y, x = min(found)
        return ScreenCell((x, y))

    def move_to_borders(
        self, target: WorldCell, camera: CameraView, room: Mapping[Edge, int]
    ) -> Move | None:
        """Return the camera move to the borders that the box of 'target' crosses, or None when
        the camera is at each of them.

        The camera stops at a border, so the move asks for one cell more than the room. A swipe
        that moves the camera a little less than asked still gets there.
        """
        borders = self.borders(target)
        if all(room.get(edge) == 0 for edge in borders):
            return None
        reach_x, reach_y = (math.floor(extent) for extent in camera.extent)
        # The camera stops with a border on the middle line of the screen, and a border that does
        # not show yet is past the edge of the screen.
        reach = {Edge.TOP: reach_y, Edge.LEFT: reach_x, Edge.RIGHT: reach_x}
        cells = {
            edge: 0 if room.get(edge) == 0 else room[edge] + 1 if edge in room else reach[edge]
            for edge in borders
        }
        return cells.get(Edge.RIGHT, 0) - cells.get(Edge.LEFT, 0), -cells.get(Edge.TOP, 0)

    def border_move_stuck(self, origin: WorldCell) -> bool:
        """Return True when the screen shows the same part of the map as when the last move to a
        border began."""
        before, self._border_move_from = self._border_move_from, origin
        return before == origin

    def move_to_box_place(
        self, reading: MapReading, origin: WorldCell, room: Mapping[Edge, int], target: WorldCell
    ) -> Move | None:
        """Return the shortest camera move that brings 'target' to a place that shows its box, or
        None when there is none. The move does not bring it to the place where its last tap failed
        and does not leave a border that the box crosses. Along a border, the move that shows the
        most missing boxes comes first, so that the camera does not go cell by cell."""
        borders, places = self.borders(target), box_places(reading)
        beside = [
            to_screen(origin, cell)
            for cell in self.empty_cells()
            if borders and self.borders(cell) == borders
        ]

        def boxes(move: Move) -> int:
            return sum(after_move(cell, move) in places for cell in beside)

        moves = moves_onto(places - {self._failed_place(target)}, to_screen(origin, target), room)
        return min(
            (move for move in moves if not _leaves(borders, move)),
            key=lambda move: (-boxes(move), length(move), move),
            default=None,
        )

    def approach_ready(self, cell: WorldCell) -> bool:
        return self._approaches[cell] < self.MAX_TRIES

    def approached(self, target: WorldCell) -> None:
        self._approaches[target] += 1

    def _failed_place(self, cell: WorldCell) -> ScreenCell | None:
        """Return the place on the screen where a new tap on 'cell' is no use."""
        # A corner cell gets a tap only with the camera at two borders. It has no other place, so a
        # new tap at the same place is the only new try.
        is_corner = len(self.borders(cell)) > 1
        return None if is_corner else self._failed_places.get(cell)


def _leaves(borders: frozenset[Edge], move: Move) -> bool:
    """Return True when a camera at 'borders' leaves one of them with the move."""
    x, y = move
    return (
        (Edge.TOP in borders and y > 0)
        or (Edge.LEFT in borders and x > 0)
        or (Edge.RIGHT in borders and x < 0)
    )
