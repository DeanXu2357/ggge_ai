from __future__ import annotations

import logging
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
    ViewCell,
)
from ggge_ai_2.mapgeom.contract import MapCell, MapJudgment
from ggge_ai_2.planner.map_moves import Move, in_view_range, view_centre

log = logging.getLogger(__name__)


def unit_frames(details: Mapping[MapCell, Sequence[UnitDetailReading]]) -> dict[MapCell, Terrain]:
    """Return the last terrain in the blue frame of each unit, by the anchor of the unit."""
    found: dict[MapCell, Terrain] = {}
    for anchor, readings in details.items():
        for reading in readings:
            panel = reading.terrain_adaptability
            if panel is not None and panel.current is not None:
                found[anchor] = panel.current
    return found


def _within_room(room: Mapping[Edge, int], move: Move) -> bool:
    x, y = move
    toward = ((Edge.RIGHT, x), (Edge.LEFT, -x), (Edge.BOTTOM, y), (Edge.TOP, -y))
    return all(cells <= room.get(edge, cells) for edge, cells in toward)


@dataclass
class TerrainSurvey:
    """Keep the terrain boxes of the finished map, and the tries of the cells without one.

    The planner chooses each action.
    """

    MAX_TRIES: ClassVar[int] = 2

    judgment: MapJudgment
    boxes: dict[MapCell, frozenset[Terrain]]
    # Why the survey did not read a cell or a unit.
    unread: dict[MapCell, str] = field(default_factory=lambda: dict[MapCell, str](), init=False)
    _tries: Counter[MapCell] = field(default_factory=lambda: Counter[MapCell](), init=False)
    # The place of the view of the last failed try of a cell.
    _tried_at: dict[MapCell, Move] = field(
        default_factory=lambda: dict[MapCell, Move](), init=False
    )
    _approaches: Counter[MapCell] = field(default_factory=lambda: Counter[MapCell](), init=False)

    def empty_cells(self) -> set[MapCell]:
        """Return the empty cells that still need a terrain box."""
        return (
            self.judgment.cells.keys()
            - self.judgment.unit_cells.keys()
            - self.boxes.keys()
            - self.unread.keys()
        )

    def record(self, cell: MapCell, terrains: frozenset[Terrain]) -> None:
        if cell in self.boxes or cell in self.judgment.unit_cells:
            return
        self.boxes[cell] = terrains
        self.unread.pop(cell, None)

    def fail(self, cell: MapCell, reason: str, shift: Move | None, frame_seq: int) -> None:
        """Count a failed try of an empty cell with the view at 'shift'."""
        if cell not in self.empty_cells():
            return
        self._tries[cell] += 1
        if shift is not None:
            self._tried_at[cell] = shift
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

    def give_up(self, cells: Iterable[MapCell], reason: str) -> None:
        for cell in sorted(cells):
            self.unread[cell] = reason
            log.warning("terrain unread", extra={"cell": cell, "reason": reason})

    def approach_ready(self, cell: MapCell, current: frozenset[MapCell]) -> bool:
        """Return True when an empty cell can still be approached, or give it up."""
        if not in_view_range(current, cell) or self._approaches[cell] < self.MAX_TRIES:
            return True
        self.give_up((cell,), "no camera place allows a tap")
        return False

    def target(self, current: frozenset[MapCell]) -> MapCell | None:
        """Return the empty cell nearest to the middle of the view.

        A target in view that cannot be tapped needs another camera place. A camera at the
        edge of its range does not move, so the approaches have a limit.
        """
        x, y = view_centre(current)
        targets = sorted(
            self.empty_cells(),
            key=lambda cell: (abs(cell[0] - x) + abs(cell[1] - y), cell),
        )
        for target in targets:
            if self.approach_ready(target, current):
                return target
        return None

    def move_up_first(self, target: MapCell, current: frozenset[MapCell]) -> bool:
        """Return True when the camera must first show the cell above the target.

        After a move of one row up, the cell above is where the target is now, and the
        target is readable there. A camera at the top of its range does not move up, so only
        the first approach does this.
        """
        above = (target[0], target[1] - 1)
        return (
            target in current
            and target in self.empty_cells()
            and above in self.judgment.cells
            and above not in current
            and not self._approaches[target]
        )

    def move_to_box_place(
        self, latest: MapReading, shift: Move, target: MapCell, room: Mapping[Edge, int]
    ) -> Move | None:
        """Return the camera move that puts 'target' on the nearest other view cell where this
        frame can show its box, or None when no view cell can. The move does not go back to a
        camera place where a tap on the target failed, and does not go toward a border farther
        than its 'room'.

        The HUD stays still on the screen when the camera moves, so a view cell that can show a
        box in this frame can show the box of the target after the move.
        """
        x, y = target[0] - shift[0], target[1] - shift[1]
        moves: list[Move] = []
        for cell in latest.cells:
            move = (x - cell[0], y - cell[1])
            after = (shift[0] + move[0], shift[1] + move[1])
            if (
                move != (0, 0)
                and _within_room(room, move)
                and self._tried_at.get(target) != after
                and self._box_fits(latest, cell, after)
            ):
                moves.append(move)
        return min(moves, key=lambda move: (abs(move[0]) + abs(move[1]), move), default=None)

    def approached(self, target: MapCell) -> None:
        self._approaches[target] += 1

    def tappable(self, latest: MapReading, shift: Move) -> ViewCell | None:
        """Return the first cell, row by row, that a tap can read in this view."""
        targets = self.empty_cells()
        cells: list[ViewCell] = []
        for cell, seen in latest.cells.items():
            target = (cell[0] + shift[0], cell[1] + shift[1])
            if (
                seen is CellReading.EMPTY
                and target in targets
                and self._tried_at.get(target) != shift
                and self._box_fits(latest, cell, shift)
            ):
                cells.append(cell)
        return min(cells, key=lambda cell: (cell[1], cell[0]), default=None)

    def _box_fits(self, latest: MapReading, cell: ViewCell, shift: Move) -> bool:
        if cell not in latest.places or cell in latest.hidden_boxes:
            return False
        # The box covers the cell above, and a box with more than one icon is wider than a
        # cell, so the cells left and right of the cell and of the cell above must show too
        # (user ruling, 2026-12-06). The HUD or the frame edge can take any of them out of
        # the view.
        x, y = cell
        for near in ((x - 1, y - 1), (x, y - 1), (x + 1, y - 1), (x - 1, y), (x + 1, y)):
            in_map = (near[0] + shift[0], near[1] + shift[1]) in self.judgment.cells
            if in_map and near not in latest.cells:
                return False
        return True
