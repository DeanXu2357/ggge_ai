from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from enum import StrEnum
from random import Random
from typing import ClassVar, Protocol

from ggge_ai_2.belief.contract import Belief, MapReading, MechPropertyRow, Sensed
from ggge_ai_2.belief.contract import Terrain, UnitDetailReading, UnitPanel, UnitReading, ViewCell
from ggge_ai_2.belief.contract import screen_history
from ggge_ai_2.mapgeom.contract import CellContent, MapCell, MapGeometry, MapJudgment, MapUnit
from ggge_ai_2.mapgeom.contract import TapTarget, UnitBrief, UnitId, View
from ggge_ai_2.planner.ability_survey import SurveyedAbilities
from ggge_ai_2.planner.combination_survey import SurveyedCombination
from ggge_ai_2.planner.map_moves import DETAIL_PAGES, MENU, OVERVIEW, SUMMARY
from ggge_ai_2.planner.map_moves import CameraRoom, MapPoint, Move, MoveCamera, TapAlly, TapEmpty
from ggge_ai_2.planner.map_moves import TapEnemy, UiAction, Wait, camera_place, cell_for_mark
from ggge_ai_2.planner.map_moves import in_detail
from ggge_ai_2.planner.map_moves import in_view_range, mark_stays_visible, move_to_place
from ggge_ai_2.planner.map_moves import move_toward, open_detail, shift_to_map, stays_visible
from ggge_ai_2.planner.map_moves import unit_anchors, view_centre
from ggge_ai_2.planner.map_moves import way_back
from ggge_ai_2.planner.map_view import view_of
from ggge_ai_2.planner.terrain_survey import TerrainSurvey, unit_frames
from ggge_ai_2.planner.unit_gaps import Gap, Part
from ggge_ai_2.planner.unit_survey import GoToScreens, PageAction, UnitSurvey, WaitIntent
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList
from ggge_ai_2.uisearch.contract import Allowed, UiPath, UiSearch, Unreachable
from ggge_ai_2.uisim.contract import Operation, UiOperation, UiScreen, UiSim, UiUnitList

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SurveyDone:
    judgment: MapJudgment


MapSyncAction = (
    UiAction | TapAlly | TapEnemy | TapEmpty | MoveCamera | Wait | SurveyDone | Unreachable
)


class MapSyncPhase(StrEnum):
    EXPLORE = "explore"
    # All four borders and each cell are known, but not each unit.
    CONFIRM_UNITS = "confirm units"
    HARVEST = "harvest"


class MapSync(Protocol):
    # The mappings of the units are by the anchor cell of each unit on the finished map. None
    # is a part that the survey did not read.
    @property
    def judgment(self) -> MapJudgment | None: ...
    @property
    def phase(self) -> MapSyncPhase: ...
    @property
    def details(self) -> Mapping[MapCell, tuple[UnitDetailReading, ...]]: ...
    @property
    def terrain_boxes(self) -> Mapping[MapCell, frozenset[Terrain]]: ...
    @property
    def unit_terrain(self) -> Mapping[MapCell, Terrain]: ...
    @property
    def terrain_unread(self) -> Mapping[MapCell, str]: ...
    @property
    def lists(self) -> Mapping[MapCell, SurveyedList | None]: ...
    @property
    def abilities(self) -> Mapping[MapCell, SurveyedAbilities | None]: ...
    @property
    def combinations(self) -> Mapping[MapCell, SurveyedCombination | None]: ...
    @property
    def gaps(self) -> Mapping[MapCell, tuple[Gap, ...]]: ...
    @property
    def panels(self) -> Mapping[MapCell, UnitPanel | None]: ...
    @property
    def mech_properties(self) -> Mapping[MapCell, tuple[MechPropertyRow, ...] | None]: ...
    @property
    def visits(self) -> Mapping[MapCell, int]:
        """The number of finished visits of each visited unit. A new visit can change the
        parts of the unit."""
        ...
    def finished(self) -> bool: ...
    def can_continue(self, belief: Belief) -> bool: ...
    def decide(self, belief: Belief) -> MapSyncAction: ...


class MapSyncFactory(Protocol):
    def __call__(
        self,
        stage: str,
        start: int,
        geometry: MapGeometry,
        uisim: UiSim,
        search: UiSearch,
        rng: Random,
        camera_room: CameraRoom,
        /,
    ) -> MapSync: ...


@dataclass(frozen=True)
class _Tap:
    """A tap on a cell that can leave the mark: an empty cell or a unit candidate."""

    # The tapped cell in the view where the tap was chosen.
    cell: ViewCell
    number: int
    # The frame of the view where the tap was chosen.
    frame_seq: int
    # The tapped cell on the finished map, or None before the map is finished.
    map_cell: MapCell | None
    # False for a tap that does not read the terrain. The terrain box of its cell can be
    # out of the frame, so the tap uses no try of the cell.
    for_terrain: bool


@dataclass
class _ActiveUnit:
    """A unit visit while off the overview or waiting to leave it."""

    survey: UnitSurvey
    start: int
    deadline: float
    left_overview: bool = False
    presses: int = 0
    press_deadline: float = 0.0


@dataclass
class MapSyncPlanner:
    """Survey the map in two steps. The exploration joins the whole map and confirms each unit.
    The harvest then reads the terrain of each empty cell and the detail of each unit."""

    # The jitter, in cells, moves the camera back off the exact reverse of the last move. Then
    # the next move starts from a new view and does not repeat a view that joins nothing.
    MOVE_JITTER: ClassVar[float] = 1.0
    # The deadline of 'player_phase_overview__map_ally_unit' in 'stages.json'.
    ALLY_TAP_DEADLINE: ClassVar[float] = 4.6
    # The panel presses in the command menu before returning to the overview.
    MAX_PRESSES: ClassVar[int] = 2
    # The visits of one unit after its first visit, when that visit left a gap (user ruling,
    # 2026-12-01).
    MAX_REVISITS: ClassVar[int] = 2
    # The exploration actions without new data before a move to a random direction.
    STALL_ACTIONS: ClassVar[int] = 3
    # The cells around a unit that must be readable before a tap on the unit (user ruling,
    # 2026-12-05).
    EDGE_MARGIN: ClassVar[int] = 1

    stage: str
    # The survey reads only the senses after this frame.
    start: int
    geometry: MapGeometry
    uisim: UiSim
    search: UiSearch
    rng: Random
    camera_room: CameraRoom
    _judgment: MapJudgment | None = field(default=None, init=False)
    _last_frame: int | None = field(default=None, init=False)
    _last_move: tuple[float, float] | None = field(default=None, init=False)
    # Each tap that can leave the mark has a number. Later readings with a mark keep the number
    # of the live tap until the next tap or a sense off the overview.
    _taps: int = field(default=0, init=False)
    _pending_tap: _Tap | None = field(default=None, init=False)
    _live_tap: int | None = field(default=None, init=False)
    _views: list[View] = field(default_factory=list[View], init=False)
    # The index of the view of each frame of the exploration, by the frame.
    _frame_views: dict[int, int] = field(default_factory=dict[int, int], init=False)
    # The move of the swipe that the last tap put the mark for, and the cell that the harvest
    # moves toward.
    _mark_move: tuple[Move, MapCell | None] | None = field(default=None, init=False)
    _progress: tuple[object, ...] | None = field(default=None, init=False)
    _stalled: int = field(default=0, init=False)
    # The map cells of the units tapped since the last new data or the last camera move.
    _tapped_here: set[MapCell] = field(default_factory=set[MapCell], init=False)
    _units: dict[MapCell, UnitSurvey] = field(default_factory=dict[MapCell, UnitSurvey], init=False)
    _active: _ActiveUnit | None = field(default=None, init=False)
    # The harvest fixes the map: it joins no more views and only finds the place of each sense
    # on the map. The fields below are in use only after the exploration.
    _terrain: TerrainSurvey | None = field(default=None, init=False)
    _shift: Move | None = field(default=None, init=False)
    # The place of the camera on the finished map, with the same life as '_shift'.
    _camera: MapPoint | None = field(default=None, init=False)
    # The map cell of the live tap mark.
    _marked: MapCell | None = field(default=None, init=False)
    # True when the last camera move can have put the live mark where a frame does not show it.
    _mark_hidden: bool = field(default=False, init=False)
    # The terrain box of a view of the exploration, by the index of the view.
    _boxes: dict[int, tuple[ViewCell, frozenset[Terrain]]] = field(
        default_factory=dict[int, tuple[ViewCell, frozenset[Terrain]]], init=False
    )
    # The units that the harvest gave up, by the anchor, with the reason.
    _unreachable: dict[MapCell, str] = field(default_factory=dict[MapCell, str], init=False)
    # The camera places that the moves toward each unit target asked for since the last tap on
    # the unit. A camera that did not reach a place does not reach it on the next try either.
    _asked: dict[MapCell, set[Move]] = field(default_factory=dict[MapCell, set[Move]], init=False)

    @property
    def judgment(self) -> MapJudgment | None:
        return self._judgment

    @property
    def views(self) -> tuple[View, ...]:
        return tuple(self._views)

    @property
    def phase(self) -> MapSyncPhase:
        if self._terrain is not None:
            return MapSyncPhase.HARVEST
        if self._judgment is not None and self._judgment.complete():
            return MapSyncPhase.CONFIRM_UNITS
        return MapSyncPhase.EXPLORE

    @property
    def terrain_boxes(self) -> Mapping[MapCell, frozenset[Terrain]]:
        return {} if self._terrain is None else self._terrain.boxes

    @property
    def terrain_unread(self) -> Mapping[MapCell, str]:
        return {} if self._terrain is None else self._terrain.unread

    @property
    def unit_terrain(self) -> Mapping[MapCell, Terrain]:
        return unit_frames(self.details)

    @property
    def details(self) -> Mapping[MapCell, tuple[UnitDetailReading, ...]]:
        return {anchor: pages for anchor, unit in self._units.items() if (pages := unit.details())}

    @property
    def lists(self) -> Mapping[MapCell, SurveyedList | None]:
        return self._visited(UnitSurvey.surveyed_list)

    @property
    def abilities(self) -> Mapping[MapCell, SurveyedAbilities | None]:
        return self._visited(UnitSurvey.surveyed_abilities)

    @property
    def combinations(self) -> Mapping[MapCell, SurveyedCombination | None]:
        return self._visited(UnitSurvey.surveyed_combination)

    @property
    def mech_properties(self) -> Mapping[MapCell, tuple[MechPropertyRow, ...] | None]:
        return self._visited(UnitSurvey.surveyed_properties)

    @property
    def visits(self) -> Mapping[MapCell, int]:
        return self._visited(lambda unit: 1 + unit.revisits)

    @property
    def panels(self) -> Mapping[MapCell, UnitPanel | None]:
        return {
            anchor: unit.panel
            for anchor, unit in self._units.items()
            if unit.controllable and (unit.visited or unit.panel is not None)
        }

    @property
    def gaps(self) -> Mapping[MapCell, tuple[Gap, ...]]:
        if self._terrain is None:
            return {}
        judgment = self._terrain.judgment
        anchors = unit_anchors(judgment)

        def unopened(anchor: MapCell) -> tuple[Gap, ...]:
            reason = self._unreachable.get(anchor, "the unit detail did not open")
            return (Gap(Part.SUMMARY, "unit_detail", reason, None),)

        return {
            anchors[unit_id]: unopened(anchors[unit_id])
            if (unit := self._units.get(anchors[unit_id])) is None
            else unit.gaps()
            for unit_id in judgment.units
        }

    def _visited[T](self, read: Callable[[UnitSurvey], T]) -> dict[MapCell, T]:
        return {anchor: read(unit) for anchor, unit in self._units.items() if unit.visited}

    def finished(self) -> bool:
        terrain = self._terrain
        return (
            terrain is not None
            and self._active is None
            and not self._pending_units(terrain.judgment)
            and not terrain.empty_cells()
        )

    def can_continue(self, belief: Belief) -> bool:
        """Tell whether the battle is still open. An unknown screen can be a part of it."""
        if belief.ui is None or belief.ui.screen is OVERVIEW:
            return True
        return isinstance(self._navigate(belief, (OVERVIEW,), way_back), UiAction)

    def decide(self, belief: Belief) -> MapSyncAction:
        last_map: MapReading | None = None
        located: MapJudgment | None = None
        for sensed in belief.history:
            seq, reading = sensed.still.frame_seq, sensed.map
            if self._last_frame is not None and seq <= self._last_frame:
                continue
            self._last_frame = seq
            if self._active is not None:
                self._active.survey.observe(sensed)
            if self._terrain is not None:
                located = replace(
                    self._terrain.judgment, current=self._find_place(sensed, self._terrain)
                )
                continue
            lock = None
            if self._pending_tap is not None and seq > self._pending_tap.frame_seq:
                tap, self._pending_tap = self._pending_tap, None
                lock = self._settle(tap, reading)
            if sensed.screen is not OVERVIEW or reading is None:
                self._live_tap = None
            if reading is None or not reading.cells or seq <= self.start:
                continue
            mark = reading.tap_mark
            if mark is not None and mark.terrain:
                self._boxes[len(self._views)] = (mark.cell, frozenset(mark.terrain))
            view = view_of(sensed, self.stage, self._live_tap)
            self._frame_views[seq] = len(self._views)
            self._views.append(view if lock is None else replace(view, tap_targets=(lock,)))
            last_map = reading

        judgment = self._judgment if located is None else located
        if located is None and self._terrain is None and last_map is not None:
            judgment = self.geometry.judge(self._views)
            if (
                judgment is not None
                and judgment.complete()
                and all(
                    content is not CellContent.OCCUPIED or cell in judgment.unit_cells
                    for cell, content in judgment.cells.items()
                )
                and all(self._known(unit) for unit in judgment.units.values())
            ):
                shifts = self.geometry.placement(self._views)
                seen: dict[MapCell, set[frozenset[Terrain]]] = {}
                for index, (cell, terrains) in self._boxes.items():
                    if (shift := shifts.get(index)) is not None:
                        seen.setdefault(self._moved(cell, shift), set()).add(terrains)
                # A cell with two different boxes is left out, so that the harvest taps it.
                boxes = {cell: next(iter(both)) for cell, both in seen.items() if len(both) == 1}
                self._terrain = TerrainSurvey(judgment, boxes)
                if judgment.current is not None:
                    self._shift = shift_to_map(judgment.current, last_map.cells)
                    self._camera = camera_place(last_map, self._shift)
                    if self._live_tap is not None and last_map.tap_mark is not None:
                        self._marked = self._moved(last_map.tap_mark.cell, self._shift)
        self._judgment = judgment

        if judgment is not None and self.finished():
            return SurveyDone(judgment)
        if belief.ui is None:
            return Wait()
        if self._active is not None:
            step = self._step_active(self._active, belief)
            if step is not None:
                return step
            self._active = None
            if judgment is not None and self.finished():
                return SurveyDone(judgment)
        if belief.ui.screen is not OVERVIEW:
            return self._navigate(belief, (OVERVIEW,), way_back)
        # The survey reads nothing from the unit cards, and the closed list covers fewer cells.
        if belief.ui.unit_list is UiUnitList.OPEN:
            toggle = self._operation(belief, UiOperation.OVERVIEW_UNIT_LIST)
            if toggle is not None:
                return UiAction(toggle)
        current = belief.history[-1] if belief.history else None
        if (
            current is None
            or current.map is None
            or not current.map.cells
            or current.still.frame_seq <= self.start
            or judgment is None
        ):
            return Wait()
        latest, frame_seq = current.map, current.still.frame_seq
        if judgment.current is None:
            if self._last_move is None and self._terrain is None:
                return Wait()
            (x, y), jitter = self._last_move or (0, 0), self.MOVE_JITTER
            back = (-x + self.rng.uniform(-jitter, jitter), -y + self.rng.uniform(-jitter, jitter))
            return self._move(latest, back)
        shift = shift_to_map(judgment.current, latest.cells)
        if self._terrain is not None:
            return self._harvest_step(judgment, latest, shift, belief, current)

        progress = (
            judgment.columns,
            judgment.rows,
            tuple(sorted(Counter(judgment.cells.values()).items())),
            len(judgment.unit_cells),
            sum(1 for unit in judgment.units.values() if self._known(unit)),
        )
        if progress != self._progress:
            self._progress, self._stalled = progress, 0
            self._tapped_here.clear()
        stalled = self._stalled >= self.STALL_ACTIONS
        candidate: ViewCell | None = None
        for unit in sorted(latest.units, key=lambda u: (u.pos[1], u.pos[0])):
            # A tap on a locked unit does not show its panel again.
            if unit.cropped or unit.controllable is True or unit.selected or unit.enemy_selected:
                continue
            if not self._clear_of_edge(unit.pos, unit.size, latest, shift, judgment):
                continue
            cell = self._moved(unit.pos, shift)
            if judgment.cells.get(cell) is CellContent.EMPTY:
                continue
            # In a stall, a unit gets one tap at each camera place. A unit that no earlier frame
            # let the planner tap still gets its tap, and a tap that gave no new data does not
            # repeat until the camera moves.
            if stalled and cell in self._tapped_here:
                continue
            unit_id = judgment.unit_cells.get(cell)
            judged = None if unit_id is None else judgment.units[unit_id]
            if judged is None or (
                judged.controllable is not True and not self._complete(judged.brief)
            ):
                candidate = unit.pos
                self._tapped_here.add(cell)
                break
        action: MapSyncAction
        if candidate is not None:
            # A cell without a unit takes the tap as a tap on an empty cell and shows the mark.
            self._mark_move, self._taps = None, self._taps + 1
            self._pending_tap = _Tap(candidate, self._taps, frame_seq, None, False)
            action = TapEnemy(candidate)
        elif self._mark_move is not None:
            (move, _), self._mark_move = self._mark_move, None
            action = self._move(latest, move)
        else:
            move = None if stalled else self.exploration_move(judgment)
            if move is None:
                # The move out of a stall takes the whole limit, to a random side that the
                # exploration has not finished.
                left, top, right, bottom = self._box(judgment.current)
                reach_x, reach_y = self._reach(judgment.current)
                unsettled = self._unsettled(judgment)
                columns, rows = judgment.columns, judgment.rows
                sides = (
                    ((0, -reach_y), not rows.start_closed or any(y < top for _, y in unsettled)),
                    ((0, reach_y), not rows.end_closed or any(y > bottom for _, y in unsettled)),
                    (
                        (-reach_x, 0),
                        not columns.start_closed or any(x < left for x, _ in unsettled),
                    ),
                    ((reach_x, 0), not columns.end_closed or any(x > right for x, _ in unsettled)),
                )
                moves = [side for side, open_side in sides if open_side] or [s for s, _ in sides]
                move = self.rng.choice(moves)
            action = self._travel(latest, move, frame_seq)
        if not isinstance(action, Wait):
            self._stalled += 1
        return action

    def _settle(self, tap: _Tap, reading: MapReading | None) -> TapTarget | None:
        """Read the first sense after the tap, and return the lock of a tapped unit in it.

        Only this sense shows the effect of the tap alone, so its mark is the mark of the tap.
        The view where the tap was chosen takes the tapped cell as a target, and mapgeom joins
        that view and each view that shows the mark or the lock.
        """
        # Do not compare the cell of the mark with the tapped cell. The two frames can number
        # their cells from different origins also when the camera stays (run 20261220-162734,
        # frames 1468299 and 1468360).
        mark = None if reading is None else reading.tap_mark
        self._live_tap = None if mark is None else tap.number
        chosen = self._frame_views.get(tap.frame_seq)
        if chosen is None or reading is None:
            return None
        view, lock = self._views[chosen], None
        if mark is None and any(unit.pos == tap.cell for unit in view.units):
            locks = [
                unit.pos
                for unit in reading.units
                if not unit.cropped
                and (unit.enemy_selected or (unit.selected and reading.panel is not None))
            ]
            lock = TapTarget(locks[0], tap.number) if len(locks) == 1 else None
        if mark is not None or lock is not None:
            target = TapTarget(tap.cell, tap.number)
            self._views[chosen] = replace(view, tap_targets=(*view.tap_targets, target))
        return lock

    def _pending_units(self, judgment: MapJudgment) -> dict[UnitId, tuple[MapCell, bool]]:
        anchors = unit_anchors(judgment)
        pending: dict[UnitId, tuple[MapCell, bool]] = {}
        for unit_id, unit in judgment.units.items():
            if unit.controllable is None or anchors[unit_id] in self._unreachable:
                continue
            survey = self._units.get(anchors[unit_id])
            if survey is None or not survey.visited or survey.needs_revisit(self.MAX_REVISITS):
                pending[unit_id] = (anchors[unit_id], unit.controllable)
        return pending

    def _start_active(
        self, anchor: MapCell, controllable: bool, current: Sensed, deadline: float
    ) -> None:
        survey = self._units.setdefault(anchor, UnitSurvey(anchor, controllable))
        survey.begin_visit(current.still.frame_seq)
        self._active = _ActiveUnit(survey, current.still.frame_seq, current.still.until + deadline)

    def _find_place(self, sensed: Sensed, terrain: TerrainSurvey) -> frozenset[MapCell] | None:
        """Find the place of the sense on the finished map, and read its tap mark."""
        reading, seq, tap = sensed.map, sensed.still.frame_seq, self._pending_tap
        if tap is not None and seq > tap.frame_seq:
            self._pending_tap = None
        else:
            tap = None

        def fail(reason: str) -> None:
            if tap is not None and tap.for_terrain and tap.map_cell is not None:
                terrain.fail(tap.map_cell, reason, self._camera, seq)

        if sensed.screen is not OVERVIEW or reading is None or not reading.cells:
            fail("the tap left the overview")
            self._shift, self._camera = None, None
            self._live_tap, self._marked = None, None
            return None
        mark = reading.tap_mark
        # A tap on an empty cell moves the mark to the cell and does not move the camera, so
        # the mark of the frame after the tap stands on the tapped cell.
        number, marked = (
            (self._live_tap, self._marked) if tap is None else (tap.number, tap.map_cell)
        )
        if mark is None:
            number, marked = None, None
        view = view_of(sensed, self.stage, None if marked is None else number)
        shift = self.geometry.locate(terrain.judgment, view, marked)
        if tap is not None:
            on_cell = (
                mark is not None
                and shift is not None
                and tap.map_cell is not None
                and self._moved(mark.cell, shift) == tap.map_cell
            )
            self._live_tap = tap.number if on_cell else None
            self._marked = tap.map_cell if on_cell else None
            if mark is None or not on_cell or tap.map_cell is None:
                fail("no mark on the cell")
            elif not mark.terrain:
                fail("no terrain box")
            else:
                terrain.record(tap.map_cell, frozenset(mark.terrain))
        elif mark is None and not self._mark_hidden:
            self._live_tap, self._marked = None, None
        if mark is not None or tap is not None:
            self._mark_hidden = False
        self._shift = shift
        self._camera = None if shift is None else camera_place(reading, shift)
        return None if shift is None else frozenset(self._moved(c, shift) for c in reading.cells)

    def _step_active(self, active: _ActiveUnit, belief: Belief) -> MapSyncAction | None:
        assert belief.ui is not None
        still, screen = belief.current_still, belief.ui.screen
        if still is None or still.frame_seq <= active.start:
            return Wait()
        if screen is OVERVIEW:
            if active.left_overview or still.since > active.deadline:
                active.survey.finish_visit(left_overview=active.left_overview)
                return None
            return Wait()
        active.left_overview = True
        if screen in DETAIL_PAGES or (screen is MENU and not active.survey.opened_detail):
            match active.survey.next_intent(screen, still.since, still.frame_seq):
                case WaitIntent():
                    return Wait()
                case PageAction(name, point, reverse):
                    operation = self._operation(belief, name)
                    return UiAction(operation, point, reverse) if operation is not None else Wait()
                case GoToScreens((goal,)) if goal is OVERVIEW:
                    return self._navigate(belief, (OVERVIEW,), way_back)
                case GoToScreens(goals) if screen in DETAIL_PAGES:
                    return self._navigate(belief, goals, in_detail)
                case GoToScreens(goals):
                    # Warning: the command menu can move the unit and end its action. In the menu
                    # the survey uses only the brief panel and '返回'. Do not add another
                    # operation there.
                    if active.presses and still.since <= active.press_deadline:
                        return Wait()
                    if active.presses < self.MAX_PRESSES:
                        press = open_detail(UiOperation.SELECT_ACTION_ALLY_PANEL_TAP)
                        action = self._navigate(belief, goals, press)
                        if isinstance(action, UiAction):
                            active.presses += 1
                            active.press_deadline = still.until + action.operation.deadline
                        return action
                    log.warning("unit detail did not open", extra={"anchor": active.survey.anchor})
        return self._navigate(belief, (OVERVIEW,), way_back)

    def _navigate(
        self, belief: Belief, goals: Sequence[UiScreen], allowed: Allowed
    ) -> UiAction | Unreachable:
        assert belief.ui is not None and goals
        history = screen_history(belief)
        best: UiPath | None = None
        for goal in goals:
            match self.search.shortest_moves(belief.ui, history, goal, allowed):
                case UiPath(moves) if best is None or len(moves) < len(best.moves):
                    best = UiPath(moves)
                case _:
                    pass
        return Unreachable(goals[0]) if best is None else UiAction(best.moves[0].operation)

    def _operation(self, belief: Belief, name: UiOperation) -> Operation | None:
        assert belief.ui is not None
        successors = self.uisim.successors(belief.ui, screen_history(belief))
        return next((operation for operation in successors if operation.name == name), None)

    def _tap_empty(self, cell: ViewCell, frame_seq: int, for_terrain: bool) -> TapEmpty:
        self._taps += 1
        map_cell = None if self._shift is None else self._moved(cell, self._shift)
        self._pending_tap = _Tap(cell, self._taps, frame_seq, map_cell, for_terrain)
        return TapEmpty(cell)

    def _travel(
        self, latest: MapReading, move: Move, frame_seq: int, target: MapCell | None = None
    ) -> TapEmpty | MoveCamera | Wait:
        # The views of an empty area hold no units to join by. A tap mark that stays in view
        # across the swipe joins the next view to this one.
        mark = None if self._live_tap is None else latest.tap_mark
        if mark is None or not mark_stays_visible(latest, mark.cell, move):
            cell = cell_for_mark(latest, move)
            if cell is not None:
                self._mark_move = (move, target)
                return self._tap_empty(cell, frame_seq, False)
        return self._move(latest, move)

    def _harvest_step(
        self,
        judgment: MapJudgment,
        latest: MapReading,
        shift: Move,
        belief: Belief,
        current: Sensed,
    ) -> MapSyncAction:
        """Read the visible units and the terrain of the empty cells on the fixed map, then move
        to the nearest gap."""
        terrain, frame_seq = self._terrain, current.still.frame_seq
        assert belief.ui is not None and judgment.current is not None and terrain is not None
        if self._mark_move is not None:
            (move, target), self._mark_move = self._mark_move, None
            action = self._move(latest, move)
            if target is not None and in_view_range(judgment.current, target):
                terrain.approached(target)
            return action
        pending = self._pending_units(judgment)
        visible: list[tuple[UnitReading, MapCell, bool]] = []
        for unit in latest.units:
            unit_id = judgment.unit_cells.get(self._moved(unit.pos, shift))
            if unit_id is None or unit_id not in pending or unit.cropped:
                continue
            if not self._clear_of_edge(unit.pos, unit.size, latest, shift, judgment):
                continue
            visible.append((unit, *pending[unit_id]))
        # A locked unit already shows its panel. Tapping an empty cell would clear the lock.
        for unit, anchor, controllable in visible:
            # The panel and the lock show in the same frame, so the panel is the panel of this unit.
            if controllable:
                continue
            if unit.enemy_selected and latest.enemy_panel is not None:
                press = UiOperation.OVERVIEW_ENEMY_PANEL_TAP
            elif unit.selected and latest.panel is not None:
                press = UiOperation.OVERVIEW_ALLY_PANEL_TAP
            else:
                continue
            action = self._navigate(belief, (SUMMARY,), open_detail(press))
            if isinstance(action, UiAction):
                self._start_active(anchor, False, current, action.operation.deadline)
            return action
        # Tapping an empty cell keeps the camera still and stays on the overview, whereas
        # tapping a unit can shift the camera and move visible empty cells under the HUD.
        cell = terrain.tappable(latest, shift, self.camera_room(latest))
        if cell is not None:
            return self._tap_empty(cell, frame_seq, True)
        cx, cy = view_centre(judgment.current)
        if visible:
            # A tap on a unit that the player controls centres the camera on the unit, so
            # those units come last.
            unit, anchor, controllable = min(
                visible,
                key=lambda item: (item[2], abs(item[1][0] - cx) + abs(item[1][1] - cy), item[1]),
            )
            # A tap on a unit clears the tap mark and can shift the camera by whole cells or
            # cover the map, so the next overview sense must locate itself again.
            self._pending_tap, self._live_tap, self._marked = None, None, None
            self._mark_move = None
            self._asked.pop(anchor, None)
            if controllable:
                self._start_active(anchor, True, current, self.ALLY_TAP_DEADLINE)
                return TapAlly(unit.pos)
            return TapEnemy(unit.pos)
        unit_targets = {anchor for anchor, _ in pending.values()}
        # The cells at the borders come last. Between other targets, the camera would go to the
        # border and back again and again.
        candidates = sorted(
            unit_targets | terrain.empty_cells(),
            key=lambda item: (
                item not in unit_targets and bool(terrain.borders(item)),
                abs(item[0] - cx) + abs(item[1] - cy),
                item,
            ),
        )
        for target in candidates:
            if target in unit_targets:
                move = self._unit_move(judgment, latest, shift, target)
                if move is not None:
                    return self._travel(latest, move, frame_seq)
            elif terrain.approach_ready(target, judgment.current):
                return self._terrain_move(judgment, latest, shift, target, frame_seq)
        return SurveyDone(judgment) if self.finished() else Wait()

    def _unit_move(
        self, judgment: MapJudgment, latest: MapReading, shift: Move, target: MapCell
    ) -> Move | None:
        """Return the camera move toward the unit on 'target'. In the range of the view, the
        move puts the unit on the nearest view cell where '_clear_of_edge' accepts it.

        Give up the unit and return None when no camera place in the camera room puts it on such
        a view cell.
        """
        assert judgment.current is not None
        if not in_view_range(judgment.current, target):
            return move_toward(judgment.current, [target])
        unit_id = judgment.unit_cells[target]
        footprint = [cell for cell, other in judgment.unit_cells.items() if other == unit_id]
        size = (
            max(x for x, _ in footprint) - target[0] + 1,
            max(y for _, y in footprint) - target[1] + 1,
        )
        asked = self._asked.setdefault(target, set())
        move = move_to_place(
            latest,
            shift,
            target,
            self.camera_room(latest),
            lambda cell, after: (
                after not in asked and self._clear_of_edge(cell, size, latest, after, judgment)
            ),
        )
        if move is None:
            self._unreachable[target] = "no camera place allows a tap on the unit"
            log.warning("unit unreachable", extra={"anchor": target})
            return None
        asked.add(self._moved(shift, move))
        return move

    def _terrain_move(
        self,
        judgment: MapJudgment,
        latest: MapReading,
        shift: Move,
        target: MapCell,
        frame_seq: int,
    ) -> TapEmpty | MoveCamera | Wait:
        terrain = self._terrain
        assert judgment.current is not None and terrain is not None
        in_view = in_view_range(judgment.current, target)
        room = self.camera_room(latest)
        to_borders = terrain.move_to_borders(target, latest.camera, room) if in_view else None
        if to_borders is not None:
            # A move that brings the camera nearer to the border uses no approach.
            if terrain.border_move_stuck(camera_place(latest, shift)):
                terrain.approached(target)
            return self._travel(latest, to_borders, frame_seq)
        # The HUD can hide a target in the view, or the cells that its box needs. A move toward
        # the target can leave it or its box under the HUD, and a move toward a target in the
        # middle is no move.
        place = terrain.move_to_box_place(latest, shift, target, room) if in_view else None
        if place is not None:
            move = place
        elif terrain.move_up_first(target, judgment.current):
            move = (0, -1)
        else:
            move = move_toward(judgment.current, [target]) or (self.rng.choice((-2, 2)), 0)
        travel = self._travel(latest, move, frame_seq, target)
        if not isinstance(travel, TapEmpty) and in_view:
            terrain.approached(target)
        return travel

    def _clear_of_edge(
        self,
        cell: ViewCell,
        size: tuple[int, int],
        latest: MapReading,
        shift: Move,
        judgment: MapJudgment,
    ) -> bool:
        """Return whether each cell within 'EDGE_MARGIN' of a unit of 'size' on 'cell' is off
        the map, or is readable and stays visible when the tap opens a panel.

        In run 20261205-161313, frames 1053 to 1509, a tap on a unit in the top row of the view
        showed its panel, but the unit never read as locked.
        """
        (x, y), (width, height), margin = cell, size, self.EDGE_MARGIN
        columns, rows = judgment.columns, judgment.rows
        for view_x in range(x - margin, x + width + margin):
            for view_y in range(y - margin, y + height + margin):
                map_x, map_y = self._moved((view_x, view_y), shift)
                # The camera cannot move a cell off the map into the view.
                off_map = (
                    (columns.start_closed and map_x < 0)
                    or (columns.end_closed and map_x >= columns.length)
                    or (rows.start_closed and map_y < 0)
                    or (rows.end_closed and map_y >= rows.length)
                )
                if not off_map and not stays_visible(latest, (view_x, view_y)):
                    return False
        return True

    def _mark_can_hide(self, latest: MapReading, move: tuple[float, float]) -> bool:
        if latest.tap_mark is None:
            return self._mark_hidden
        x, y = (round(at - by) for at, by in zip(latest.tap_mark.cell, move, strict=True))
        # The camera can stop one cell away from the asked place.
        around = ((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
        return not all(stays_visible(latest, cell) for cell in around)

    def _move(self, latest: MapReading, move: tuple[float, float]) -> MoveCamera | Wait:
        if move == (0, 0):
            log.warning("no valid map swipe", extra={"move": move})
            return Wait()
        self._last_move = move
        self._mark_hidden = self._mark_can_hide(latest, move)
        self._tapped_here.clear()
        return MoveCamera(move)

    def exploration_move(self, judgment: MapJudgment) -> Move | None:
        """Return the next move of the camera in the exploration, or None when nothing is left.

        The exploration closes the top border, then the left border, then sweeps the rows to
        the right and to the left by turns, and goes down. With every border closed it goes to
        the nearest unsettled cell. Each move takes a third to two thirds of the limit on each
        axis that moves.
        """
        current = judgment.current
        assert current is not None
        reach_x, reach_y = self._reach(current)
        columns, rows = judgment.columns, judgment.rows
        if not rows.start_closed:
            return (0, self._stride(-reach_y, reach_y))
        if not columns.start_closed:
            return (self._stride(-reach_x, reach_x), 0)
        cx, cy = view_centre(current)
        unsettled = self._unsettled(judgment)
        if columns.end_closed and rows.end_closed:
            nearest = sorted(unsettled, key=lambda c: (abs(c[0] - cx) + abs(c[1] - cy), c))
            return self._move_toward(current, nearest)
        if not columns.end_closed:
            unsettled |= {(columns.length, y) for y in range(rows.length)}
        if not rows.end_closed:
            unsettled |= {(x, rows.length) for x in range(columns.length)}
        _, top, _, bottom = self._box(current)
        in_rows = sorted(
            (cell for cell in unsettled if top <= cell[1] <= bottom),
            key=lambda cell: (abs(cell[0] - cx), abs(cell[1] - cy), cell),
        )
        for x, _ in in_rows:
            if step := self._stride(x - cx, reach_x):
                return (step, 0)
        below = sorted(
            (cell for cell in unsettled if cell[1] > bottom),
            key=lambda cell: (cell[1], abs(cell[0] - cx), cell),
        )
        above = sorted(
            (cell for cell in unsettled if cell[1] < top),
            key=lambda cell: (-cell[1], abs(cell[0] - cx), cell),
        )
        return self._move_toward(current, [*below, *above])

    def _move_toward(self, current: frozenset[MapCell], targets: Sequence[MapCell]) -> Move | None:
        (cx, cy), (reach_x, reach_y) = view_centre(current), self._reach(current)
        for x, y in targets:
            move = (self._stride(x - cx, reach_x), self._stride(y - cy, reach_y))
            if move != (0, 0):
                return move
        return None

    def _unsettled(self, judgment: MapJudgment) -> set[MapCell]:
        """Return the uncertain cells, the occupied cells without a unit, and the unit
        candidates."""
        anchors = unit_anchors(judgment)
        return (
            set(judgment.uncertain)
            | {
                cell
                for cell, content in judgment.cells.items()
                if content is CellContent.OCCUPIED and cell not in judgment.unit_cells
            }
            | {
                anchors[unit_id]
                for unit_id, unit in judgment.units.items()
                if unit.controllable is not True and not self._complete(unit.brief)
            }
        )

    def _known(self, unit: MapUnit) -> bool:
        return unit.controllable is True or (
            unit.controllable is False and self._complete(unit.brief)
        )

    def _complete(self, brief: UnitBrief | None) -> bool:
        return brief is not None and all(getattr(brief, f.name) is not None for f in fields(brief))

    def _box(self, cells: Iterable[MapCell]) -> tuple[int, int, int, int]:
        xs, ys = zip(*cells, strict=True)
        return min(xs), min(ys), max(xs), max(ys)

    def _reach(self, current: Iterable[MapCell]) -> tuple[int, int]:
        """Return half of the range of the view on each axis: the longest move of one swipe."""
        left, top, right, bottom = self._box(current)
        return max(1, (right - left) // 2), max(1, (bottom - top) // 2)

    def _stride(self, distance: int, reach: int) -> int:
        """Return the move on one axis toward a cell at the distance: a third to two thirds of
        the reach."""
        if distance == 0:
            return 0
        shortest = max(1, -(-reach // 3))
        length = max(shortest, min(max(shortest, 2 * reach // 3), abs(distance)))
        return length if distance > 0 else -length

    def _moved(self, cell: tuple[int, int], move: Move) -> tuple[int, int]:
        return cell[0] + move[0], cell[1] + move[1]
