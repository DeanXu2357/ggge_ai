from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from random import Random
from typing import ClassVar

from ggge_ai_2.belief.contract import (
    Belief,
    CellPlace,
    CellReading,
    MapReading,
    ScreenPoint,
    Sensed,
    Terrain,
    UnitDetailReading,
    UnitReading,
    ViewCell,
    screen_history,
)
from ggge_ai_2.mapgeom.contract import MapCell, MapGeometry, MapJudgment
from ggge_ai_2.planner.map_moves import (
    CELL_PIXELS,
    OVERVIEW,
    SUMMARY,
    Move,
    SwipeMap,
    TapAlly,
    TapEmpty,
    TapEnemy,
    UiAction,
    Wait,
    cell_for_mark,
    is_readable,
    move_toward,
    open_detail,
    swipe_map,
    unit_anchors,
    view_centre,
    way_back,
)
from ggge_ai_2.planner.map_view import view_of
from ggge_ai_2.planner.summary_visit import SummaryVisit, VisitDone, VisitMissed
from ggge_ai_2.uisearch.contract import AlreadyAtGoal, UiMove, UiSearch, Unreachable
from ggge_ai_2.uisim.contract import UiOperation, UiSim, UiUnitList

log = logging.getLogger(__name__)

# The number of the tap mark in a view. The planner tracks one mark, so one number is enough.
MARK = 1


@dataclass(frozen=True)
class TerrainDone:
    pass


TerrainAction = (
    UiAction | TapAlly | TapEnemy | TapEmpty | SwipeMap | Wait | TerrainDone | Unreachable
)


@dataclass(frozen=True)
class _Tap:
    cell: MapCell
    point: ScreenPoint
    # The frame number when the tap was chosen.
    frame_seq: int
    # A tap that only puts a mark before a swipe can be on a cell whose box does not fit. So
    # it does not use a try of the cell.
    for_mark: bool


@dataclass
class TerrainSurvey:
    """Fill the terrain that the map survey did not read, on the finished map.

    The map does not change. A tap on an empty cell gives its terrain box. A visit to the
    summary page gives the terrain of a unit.
    """

    MAX_TRIES: ClassVar[int] = 2
    # The survey ends after this number of swipes in a row without a new terrain.
    MAX_IDLE_SWIPES: ClassVar[int] = 5
    TAP_DEADLINE: ClassVar[float] = 4.6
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
    # With its top edge below this row, the cell above is whole in the frame. So a cell of the
    # map that is missing there is under the HUD, and the HUD covers the box.
    FULL_CELL_ABOVE: ClassVar[int] = 220
    # A cell centre moves less than this between two frames of one camera place.
    SAME_PLACE: ClassVar[int] = 20
    SAME_PLACE_SHARE: ClassVar[float] = 0.6
    SWIPE_JITTER: ClassVar[int] = 125

    stage: str
    start: int
    judgment: MapJudgment
    geometry: MapGeometry
    uisim: UiSim
    search: UiSearch
    rng: Random
    # The terrain boxes that the map survey read.
    boxes: dict[MapCell, frozenset[Terrain]]
    # The terrain in the blue frame of each unit, by the anchor cell of the unit.
    frames: dict[MapCell, Terrain]
    # Why the survey did not read a cell, by the cell.
    unread: dict[MapCell, str] = field(default_factory=lambda: dict[MapCell, str](), init=False)
    readings: dict[MapCell, UnitDetailReading] = field(
        default_factory=lambda: dict[MapCell, UnitDetailReading](), init=False
    )
    _seen: int | None = field(default=None, init=False)
    _shift: Move | None = field(default=None, init=False)
    _places: Mapping[ViewCell, CellPlace] = field(
        default_factory=lambda: dict[ViewCell, CellPlace](), init=False
    )
    _tap: _Tap | None = field(default=None, init=False)
    _marked: MapCell | None = field(default=None, init=False)
    _marked_for_swipe: bool = field(default=False, init=False)
    _tries: Counter[MapCell] = field(default_factory=lambda: Counter[MapCell](), init=False)
    _tried_at: dict[MapCell, Move] = field(
        default_factory=lambda: dict[MapCell, Move](), init=False
    )
    _approaches: Counter[MapCell] = field(default_factory=lambda: Counter[MapCell](), init=False)
    _idle_swipes: int = field(default=0, init=False)
    _last_drag: tuple[int, int] | None = field(default=None, init=False)
    _visit: SummaryVisit | None = field(default=None, init=False)

    def finished(self) -> bool:
        return self._visit is None and not self._empty_targets() and not self._unit_targets()

    def _empty_targets(self) -> set[MapCell]:
        occupied = self.judgment.unit_cells.keys()
        return {
            cell
            for cell in self.judgment.cells
            if cell not in occupied and cell not in self.boxes and cell not in self.unread
        }

    def _unit_targets(self) -> dict[MapCell, bool]:
        """Return whether the player controls each unit without a terrain, by its anchor."""
        anchors = unit_anchors(self.judgment)
        return {
            anchors[unit_id]: unit.controllable is True
            for unit_id, unit in self.judgment.units.items()
            if anchors[unit_id] not in self.frames and anchors[unit_id] not in self.unread
        }

    def decide(self, belief: Belief) -> TerrainAction:
        self._absorb(belief)
        if self._visit is not None:
            visit = self._visit
            match visit.next(belief):
                case VisitDone(reading):
                    self._end_visit(visit.anchor, reading)
                case VisitMissed():
                    self._end_visit(visit.anchor, None)
                case action:
                    return action
            self._visit = None
        if self.finished():
            return TerrainDone()
        if belief.ui is None:
            return Wait()
        match self.search.first_move(belief.ui, screen_history(belief), OVERVIEW, way_back):
            case UiMove(operation):
                return UiAction(operation)
            case Unreachable() as unreachable:
                return unreachable
            case AlreadyAtGoal():
                pass
        if belief.ui.unit_list is UiUnitList.OPEN:
            toggle = next(
                (
                    operation
                    for operation in self.uisim.successors(belief.ui, screen_history(belief))
                    if operation.name == UiOperation.OVERVIEW_UNIT_LIST
                ),
                None,
            )
            if toggle is not None:
                return UiAction(toggle)
        current = belief.history[-1] if belief.history else None
        if current is None or current.map is None or current.still.frame_seq <= self.start:
            return Wait()
        latest = current.map
        if not latest.cells:
            return Wait()
        if self._shift is None:
            return self._search_place(latest)
        action = self._visit_unit(latest, self._shift, belief, current)
        if action is not None:
            return action
        target = self._tappable(latest, self._shift)
        if target is not None:
            return self._tap_cell(latest, target, self._shift, current.still.frame_seq, False)
        return self._go(latest, self._shift, current.still.frame_seq)

    # --- the place of the view -----------------------------------------------------------

    def _absorb(self, belief: Belief) -> None:
        for sensed in belief.history:
            seq = sensed.still.frame_seq
            if seq <= self.start or (self._seen is not None and seq <= self._seen):
                continue
            self._seen = seq
            if sensed.screen is not OVERVIEW or sensed.map is None or not sensed.map.cells:
                self._shift, self._marked = None, None
                tap, self._tap = self._tap, None
                if tap is not None:
                    self._fail_tap(tap, "the tap left the overview")
                continue
            self._absorb_map(sensed, sensed.map)

    def _absorb_map(self, sensed: Sensed, reading: MapReading) -> None:
        carried = None if self._shift is None else self._carry(self._shift, reading)
        mark = reading.tap_mark
        tap = self._tap
        if tap is not None and sensed.still.frame_seq > tap.frame_seq:
            self._tap = None
            seen = (
                None
                if carried is None or mark is None
                else (mark.cell[0] + carried[0], mark.cell[1] + carried[1])
            )
            if mark is not None and seen == tap.cell:
                self._marked = tap.cell
                if mark.terrain:
                    self._record(tap.cell, frozenset(mark.terrain))
                else:
                    self._fail_tap(tap, "no terrain box")
            else:
                self._marked = None
                self._fail_tap(tap, "no mark on the cell")
        elif mark is None:
            self._marked = None
        if carried is None:
            view = view_of(sensed, self.stage, None if self._marked is None else MARK)
            carried = self.geometry.locate(self.judgment, view, self._marked)
        self._shift = carried
        self._places = reading.places

    def _carry(self, shift: Move, reading: MapReading) -> Move | None:
        """Return the shift of the new view when the camera did not move, or None.

        The origin of a view is its first visible cell, so it can move while the camera
        stays. The places of the cells on the frame show if the camera stayed.
        """
        deltas: Counter[Move] = Counter()
        for old, old_place in self._places.items():
            for new, new_place in reading.places.items():
                if (
                    abs(old_place.center[0] - new_place.center[0]) < self.SAME_PLACE
                    and abs(old_place.center[1] - new_place.center[1]) < self.SAME_PLACE
                ):
                    deltas[(old[0] - new[0], old[1] - new[1])] += 1
        if len(deltas) != 1:
            return None
        ((delta, count),) = deltas.items()
        if count < self.SAME_PLACE_SHARE * min(len(self._places), len(reading.places)):
            return None
        # One swipe by whole cells puts other cells on the same places. Only a frame after a
        # tap can carry the shift; '_swipe' clears it.
        return (shift[0] + delta[0], shift[1] + delta[1])

    def _fail_tap(self, tap: _Tap, reason: str) -> None:
        if not tap.for_mark:
            self._fail(tap.cell, reason)

    # --- the results ---------------------------------------------------------------------

    def _record(self, cell: MapCell, terrains: frozenset[Terrain]) -> None:
        if cell in self.boxes or cell in self.judgment.unit_cells:
            return
        self.boxes[cell] = terrains
        self.unread.pop(cell, None)
        self._idle_swipes = 0

    def _fail(self, cell: MapCell, reason: str) -> None:
        if cell not in self._empty_targets():
            return
        self._tries[cell] += 1
        if self._shift is not None:
            self._tried_at[cell] = self._shift
        log.warning(
            "terrain tap failed",
            extra={
                "cell": cell,
                "reason": reason,
                "tries": self._tries[cell],
                "frame_seq": self._seen,
            },
        )
        if self._tries[cell] >= self.MAX_TRIES:
            self._give_up(cell, reason)

    def _give_up(self, cell: MapCell, reason: str) -> None:
        self.unread[cell] = reason
        log.warning(
            "terrain unread", extra={"cell": cell, "reason": reason, "frame_seq": self._seen}
        )

    def _end_visit(self, anchor: MapCell, reading: UnitDetailReading | None) -> None:
        if reading is not None:
            self.readings[anchor] = reading
        found = None if reading is None else reading.terrain_adaptability
        if found is not None and found.current is not None:
            self.frames[anchor] = found.current
            self._idle_swipes = 0
            return
        self._unit_failed(anchor, "no blue frame on the summary page")

    def _unit_failed(self, anchor: MapCell, reason: str) -> None:
        self._tries[anchor] += 1
        if self._tries[anchor] >= self.MAX_TRIES:
            self._give_up(anchor, reason)

    # --- the units -----------------------------------------------------------------------

    def _visit_unit(
        self, latest: MapReading, shift: Move, belief: Belief, current: Sensed
    ) -> TerrainAction | None:
        targets = self._unit_targets()
        anchors = unit_anchors(self.judgment)
        visible: list[tuple[UnitReading, MapCell]] = []
        for unit in latest.units:
            cell = (unit.pos[0] + shift[0], unit.pos[1] + shift[1])
            unit_id = self.judgment.unit_cells.get(cell)
            anchor = None if unit_id is None else anchors[unit_id]
            if anchor is None or unit.cropped or unit.pos not in latest.places:
                continue
            if anchor in targets and unit.controllable is targets[anchor]:
                visible.append((unit, anchor))
        for unit, anchor in visible:
            if targets[anchor]:
                continue
            if unit.enemy_selected and latest.enemy_panel is not None:
                press = UiOperation.OVERVIEW_ENEMY_PANEL_TAP
            elif unit.selected and latest.panel is not None:
                press = UiOperation.OVERVIEW_ALLY_PANEL_TAP
            else:
                continue
            assert belief.ui is not None
            match self.search.first_move(
                belief.ui, screen_history(belief), SUMMARY, open_detail(press)
            ):
                case UiMove(operation):
                    self._start_visit(anchor, current, operation.deadline)
                    return UiAction(operation)
                case Unreachable() | AlreadyAtGoal():
                    return Unreachable(SUMMARY)
        if not visible:
            return None
        unit, anchor = visible[0]
        self._marked = None
        if targets[anchor]:
            self._start_visit(anchor, current, self.TAP_DEADLINE)
            return TapAlly(unit.pos)
        # The panel shows on a later frame. A tap that never locks the unit counts too.
        self._approaches[anchor] += 1
        if self._approaches[anchor] > self.MAX_TRIES:
            self._give_up(anchor, "the tap did not lock the unit")
            return None
        # A tap on a unit can move the camera. A move by whole cells keeps the places of the
        # cells on the frame, so the next view must find its place again.
        self._shift, self._places = None, {}
        return TapEnemy(unit.pos)

    def _start_visit(self, anchor: MapCell, current: Sensed, deadline: float) -> None:
        self._visit = SummaryVisit(
            anchor, self.search, current.still.frame_seq, current.still.until + deadline
        )

    # --- the empty cells -----------------------------------------------------------------

    def _tappable(self, latest: MapReading, shift: Move) -> ViewCell | None:
        targets = self._empty_targets()

        def to_map(cell: ViewCell) -> MapCell:
            return (cell[0] + shift[0], cell[1] + shift[1])

        cells = [
            cell
            for cell, seen in latest.cells.items()
            if seen is CellReading.EMPTY
            and to_map(cell) in targets
            and self._tried_at.get(to_map(cell)) != shift
            and self._box_fits(latest, cell, shift)
        ]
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
        above = (cell[0], cell[1] - 1)
        in_map = (above[0] + shift[0], above[1] + shift[1]) in self.judgment.cells
        return top < self.FULL_CELL_ABOVE or not in_map or above in latest.cells

    def _tap_cell(
        self, latest: MapReading, cell: ViewCell, shift: Move, frame_seq: int, for_mark: bool
    ) -> TapEmpty:
        target = (cell[0] + shift[0], cell[1] + shift[1])
        self._tap = _Tap(target, latest.places[cell].center, frame_seq, for_mark)
        return TapEmpty(cell)

    # --- the moves of the view -----------------------------------------------------------

    def _go(self, latest: MapReading, shift: Move, frame_seq: int) -> TerrainAction:
        """Move the view toward the nearest cell or unit without a terrain."""
        current = frozenset((x + shift[0], y + shift[1]) for x, y in latest.cells)
        middle = view_centre(current)
        targets = sorted(
            self._empty_targets() | self._unit_targets().keys(),
            key=lambda cell: (abs(cell[0] - middle[0]) + abs(cell[1] - middle[1]), cell),
        )
        for target in targets:
            # A target in view that cannot be tapped needs another camera place. A camera at
            # the edge of its range does not move, so the approaches have a limit.
            if target in current and self._approaches[target] >= self.MAX_TRIES:
                self._give_up(target, "no camera place allows a tap")
                continue
            break
        else:
            return TerrainDone() if self.finished() else Wait()
        move = move_toward(current, [target])
        if move is None:
            move = (self.rng.choice((-2, 2)), 0)
        mark = latest.tap_mark
        mark_stays = (
            mark is not None
            and self._marked is not None
            and is_readable(latest, (mark.cell[0] - move[0], mark.cell[1] - move[1]))
        )
        if not mark_stays and not self._marked_for_swipe:
            cell = cell_for_mark(latest, move)
            if cell is not None and cell in latest.places:
                self._marked_for_swipe = True
                return self._tap_cell(latest, cell, shift, frame_seq, True)
        if target in current:
            self._approaches[target] += 1
        return self._swipe(latest, (-move[0] * CELL_PIXELS, -move[1] * CELL_PIXELS))

    def _search_place(self, latest: MapReading) -> TerrainAction:
        jitter = self.SWIPE_JITTER
        back = (0, 0) if self._last_drag is None else self._last_drag
        drag = (
            -back[0] + self.rng.randint(-jitter, jitter),
            -back[1] + self.rng.randint(-jitter, jitter),
        )
        return self._swipe(latest, drag)

    def _swipe(self, latest: MapReading, drag: tuple[int, int]) -> TerrainAction:
        if self._idle_swipes >= self.MAX_IDLE_SWIPES:
            reason = f"no new terrain after {self.MAX_IDLE_SWIPES} swipes"
            for cell in sorted(self._empty_targets() | self._unit_targets().keys()):
                self._give_up(cell, reason)
            return TerrainDone()
        self._idle_swipes += 1
        self._marked_for_swipe = False
        self._shift = None
        self._places = {}
        swipe = swipe_map(latest, drag)
        self._last_drag = (swipe.end[0] - swipe.start[0], swipe.end[1] - swipe.start[1])
        return swipe
