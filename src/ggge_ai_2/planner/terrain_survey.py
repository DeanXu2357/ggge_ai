from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import ClassVar

from ggge_ai_2.belief.contract import (
    CellReading,
    MapReading,
    Terrain,
    UnitDetailReading,
    ViewCell,
)
from ggge_ai_2.mapgeom.contract import MapCell, MapJudgment
from ggge_ai_2.planner.map_moves import Move, view_centre

log = logging.getLogger(__name__)


def unit_frames(
    details: Mapping[MapCell, Sequence[UnitDetailReading]],
    controlled: Mapping[MapCell, UnitDetailReading | None],
) -> dict[MapCell, Terrain]:
    """Return the last terrain in the blue frame of each unit, by the anchor of the unit."""
    pages: dict[MapCell, Sequence[UnitDetailReading]] = dict(details)
    pages.update((anchor, (page,)) for anchor, page in controlled.items() if page is not None)
    found: dict[MapCell, Terrain] = {}
    for anchor, readings in pages.items():
        for reading in readings:
            panel = reading.terrain_adaptability
            if panel is not None and panel.current is not None:
                found[anchor] = panel.current
    return found


@dataclass
class TerrainSurvey:
    """Keep the terrain boxes of the finished map, and the tries of the cells without one.

    The planner chooses each action. A unit is in 'unread' and in the tries by its anchor.
    """

    MAX_TRIES: ClassVar[int] = 2
    # The survey ends after this number of swipes in a row without a new terrain.
    MAX_IDLE_SWIPES: ClassVar[int] = 5
    # The terrain box is 211 px wide for three icons, and its top is 92 px above the tip of
    # the triangle. The tip is 4 px above the top edge of the cell ('tap_mark.py'). The ruled
    # frame map20261112-25 has its top edge at row 99 and shows the whole box. The frames -13
    # and -30 have it at rows 34 and 40 and do not. These values apply only to the test phone
    # R5CRC37JBYJ (2340x1080).
    BOX_TOP: ClassVar[int] = 96
    BOX_COLUMNS: ClassVar[tuple[int, int]] = (110, 2230)
    # The frame rectangles of the HUD that cover a terrain box: '敵軍全滅' and the three buttons
    # at the top right (run 20261130-193521, frames 1105, 1117 and 1119). The map cells under
    # the text stay visible, so the cells alone do not show it.
    BOX_HUD: ClassVar[tuple[tuple[int, int, int, int], ...]] = (
        (1080, 80, 1250, 130),
        (1730, 10, 2215, 92),
    )
    BOX_HALF_WIDTH: ClassVar[int] = 106
    BOX_BOTTOM: ClassVar[int] = 4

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
    _locks: Counter[MapCell] = field(default_factory=lambda: Counter[MapCell](), init=False)
    _idle_swipes: int = field(default=0, init=False)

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
        self.progress()

    def progress(self) -> None:
        self._idle_swipes = 0

    def swiped(self) -> None:
        self._idle_swipes += 1

    def exhausted(self) -> bool:
        return self._idle_swipes >= self.MAX_IDLE_SWIPES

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

    def fail_unit(self, anchor: MapCell) -> None:
        self._tries[anchor] += 1
        if self._tries[anchor] >= self.MAX_TRIES:
            self.give_up((anchor,), "no blue frame on the summary page")

    def try_lock(self, anchor: MapCell) -> bool:
        """Count a tap that must lock the unit. Return False when no tap is left."""
        self._locks[anchor] += 1
        if self._locks[anchor] <= self.MAX_TRIES:
            return True
        self.give_up((anchor,), "the tap did not lock the unit")
        return False

    def give_up(self, cells: Iterable[MapCell], reason: str) -> None:
        for cell in sorted(cells):
            self.unread[cell] = reason
            log.warning("terrain unread", extra={"cell": cell, "reason": reason})

    def target(self, current: frozenset[MapCell], units: Iterable[MapCell]) -> MapCell | None:
        """Return the cell or the unit of 'units' nearest to the middle of the view.

        A target in view that cannot be tapped needs another camera place. A camera at the
        edge of its range does not move, so the approaches have a limit.
        """
        x, y = view_centre(current)
        targets = sorted(
            self.empty_cells() | set(units),
            key=lambda cell: (abs(cell[0] - x) + abs(cell[1] - y), cell),
        )
        for target in targets:
            if target not in current or self._approaches[target] < self.MAX_TRIES:
                return target
            self.give_up((target,), "no camera place allows a tap")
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
        place = latest.places.get(cell)
        if place is None:
            return False
        (left, left_top), (right, right_top) = place.corners[:2]
        top, middle = (left_top + right_top) / 2, (left + right) / 2
        if top < self.BOX_TOP or not self.BOX_COLUMNS[0] <= middle <= self.BOX_COLUMNS[1]:
            return False
        box = (
            middle - self.BOX_HALF_WIDTH,
            top - self.BOX_TOP,
            middle + self.BOX_HALF_WIDTH,
            top - self.BOX_BOTTOM,
        )
        if any(
            box[0] < hud[2] and hud[0] < box[2] and box[1] < hud[3] and hud[1] < box[3]
            for hud in self.BOX_HUD
        ):
            return False
        # The box covers the cell above. The HUD or the frame edge can take that cell out of
        # the view.
        above = (cell[0], cell[1] - 1)
        in_map = (above[0] + shift[0], above[1] + shift[1]) in self.judgment.cells
        return not in_map or above in latest.cells
