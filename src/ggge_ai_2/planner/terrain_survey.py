from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import ClassVar

from ggge_ai_2.belief.contract import (
    CellReading,
    Edge,
    MapReading,
    Terrain,
    UnitDetailReading,
)
from ggge_ai_2.cells import ScreenCell, WorldCell, WorldPoint
from ggge_ai_2.mapgeom.contract import MapJudgment
from ggge_ai_2.planner.map_moves import (
    Move,
    move_to_place,
)
from ggge_ai_2.planner.world_camera import WorldCamera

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
    # The camera place of the last failed try of a cell.
    _tried_at: dict[WorldCell, WorldPoint] = field(
        default_factory=lambda: dict[WorldCell, WorldPoint](), init=False
    )
    # The camera place where the last move to a border began.
    _border_move_from: WorldPoint | None = field(default=None, init=False)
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

    def fail(self, cell: WorldCell, reason: str, centre: WorldPoint | None, frame_seq: int) -> None:
        """Count a failed try of an empty cell that was tapped with the camera at 'centre'."""
        if cell not in self.empty_cells():
            return
        self._tries[cell] += 1
        if centre is not None:
            self._tried_at[cell] = centre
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

    def approach_ready(self, cell: WorldCell, camera: WorldCamera) -> bool:
        """Return True when an empty cell can still be approached, or give it up."""
        if not camera.in_range(cell) or self._approaches[cell] < self.MAX_TRIES:
            return True
        self.give_up((cell,), "no camera place allows a tap")
        return False

    def move_up_first(self, target: WorldCell, shown: frozenset[WorldCell]) -> bool:
        """Return True when the camera must first show the cell above the target.

        After a move of one row up, the cell above is where the target is now, and the
        target is readable there. A camera at the top of its range does not move up, so only
        the first approach does this.
        """
        above = WorldCell((target[0], target[1] - 1))
        return (
            target in shown
            and target in self.empty_cells()
            and above in self.judgment.cells
            and above not in shown
            and not self._approaches[target]
        )

    def borders(self, cell: WorldCell) -> frozenset[Edge]:
        """Return the map borders that the box of 'cell' crosses.

        The box stands above its cell, and a box with more than one icon is wider than the cell.
        No world cell beyond the border can show that this part of the box is in the frame, so the
        camera must be at the border (user ruling, 2026-12-31).
        """
        columns, rows = self.judgment.columns, self.judgment.rows
        crossed = {
            Edge.TOP: rows.start_closed and cell[1] == 0,
            Edge.LEFT: columns.start_closed and cell[0] == 0,
            Edge.RIGHT: columns.end_closed and cell[0] == columns.length - 1,
        }
        return frozenset(edge for edge, crosses in crossed.items() if crosses)

    def move_to_borders(
        self, target: WorldCell, camera: WorldCamera, room: Mapping[Edge, int]
    ) -> Move | None:
        """Return the camera move to the borders that the box of 'target' crosses, or None when
        the camera is at each of them.

        The camera stops at a border, so the move asks for one cell more than the room. A swipe
        that moves the camera a little less than asked still gets there.
        """
        borders = self.borders(target)
        if all(room.get(edge) == 0 for edge in borders):
            return None
        reach_x, reach_y = (math.floor(extent) for extent in camera.view.extent)
        # The camera stops with a border on the middle line of the screen, and a border that does
        # not show yet is past the edge of the screen.
        reach = {Edge.TOP: reach_y, Edge.LEFT: reach_x, Edge.RIGHT: reach_x}
        cells = {
            edge: 0 if room.get(edge) == 0 else room[edge] + 1 if edge in room else reach[edge]
            for edge in borders
        }
        return cells.get(Edge.RIGHT, 0) - cells.get(Edge.LEFT, 0), -cells.get(Edge.TOP, 0)

    def border_move_stuck(self, centre: WorldPoint) -> bool:
        """Return True when the camera is where the last move to a border began."""
        before, self._border_move_from = self._border_move_from, centre
        return before is not None and _same_place(before, centre)

    def move_to_box_place(
        self, latest: MapReading, camera: WorldCamera, target: WorldCell, room: Mapping[Edge, int]
    ) -> Move | None:
        """Return the camera move that puts 'target' on the nearest other screen cell where this
        frame can show its box, or None when no screen cell can. The move does not go back to a
        camera place where a tap on the target failed, does not go toward a border farther
        than its 'room', and does not leave a border that the box crosses. Along a border, the
        move goes to where the most boxes show, so that the camera does not go cell by cell."""
        borders = self.borders(target)
        beside = [cell for cell in self.empty_cells() if borders and self.borders(cell) == borders]

        def fits(cell: ScreenCell, after: WorldCamera) -> bool:
            x, y = after.origin[0] - camera.origin[0], after.origin[1] - camera.origin[1]
            leaves = (
                (Edge.TOP in borders and y > 0)
                or (Edge.LEFT in borders and x > 0)
                or (Edge.RIGHT in borders and x < 0)
            )
            return (
                not leaves
                and not self._failed_at(after.centre, target)
                and self._box_fits(latest, cell, after)
            )

        def boxes(after: WorldCamera) -> int:
            cells = (after.to_screen(cell) for cell in beside)
            return sum(
                cell in latest.cells and self._box_fits(latest, cell, after) for cell in cells
            )

        return move_to_place(latest, camera, target, room, fits, boxes)

    def approached(self, target: WorldCell) -> None:
        self._approaches[target] += 1

    def tappable(
        self, latest: MapReading, camera: WorldCamera, room: Mapping[Edge, int]
    ) -> ScreenCell | None:
        """Return the first cell, row by row, that a tap can read in this view. A cell with a
        failed try comes after the others."""
        targets = self.empty_cells()
        cells: list[tuple[int, int, int]] = []
        for cell, seen in latest.cells.items():
            target = camera.to_world(cell)
            if (
                seen is CellReading.EMPTY
                and target in targets
                and all(room.get(edge) == 0 for edge in self.borders(target))
                and not self._failed_at(camera.centre, target)
                and self._box_fits(latest, cell, camera)
            ):
                cells.append((self._tries[target], cell[1], cell[0]))
        if not cells:
            return None
        _, y, x = min(cells)
        return ScreenCell((x, y))

    def _failed_at(self, centre: WorldPoint, target: WorldCell) -> bool:
        """Return True when a tap on 'target' failed at the camera place 'centre' and a new tap
        there is no use."""
        tried = self._tried_at.get(target)
        # The box of a cell at a border shows only with the camera at that border. A corner cell
        # has no other camera place, so a new tap at the same place is the only new try.
        return tried is not None and not self.borders(target) and _same_place(tried, centre)

    def _box_fits(self, latest: MapReading, cell: ScreenCell, camera: WorldCamera) -> bool:
        if cell not in latest.places:
            return False
        # The box covers the cell above, and a box with more than one icon is wider than a
        # cell, so the cells left and right of the cell and of the cell above must show too
        # (user ruling, 2026-12-06). The HUD or the frame edge can take any of them out of
        # the view.
        x, y = cell
        around = ((x - 1, y - 1), (x, y - 1), (x + 1, y - 1), (x - 1, y), (x + 1, y))
        for near in map(ScreenCell, around):
            in_map = camera.to_world(near) in self.judgment.cells
            if near in latest.covered_cells or (in_map and near not in latest.cells):
                return False
        return True


def _same_place(one: WorldPoint, other: WorldPoint) -> bool:
    """Return True when two camera places are less than half a cell apart."""
    return math.dist(one, other) < 0.5
