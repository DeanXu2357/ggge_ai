from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from random import Random
from typing import ClassVar, Protocol

from ggge_ai_2.belief.contract import (
    Belief,
    CellPlace,
    MapReading,
    MechPropertyRow,
    Sensed,
    Terrain,
    UnitDetailReading,
    UnitPanel,
    UnitReading,
    ViewCell,
    screen_history,
)
from ggge_ai_2.mapgeom.contract import (
    CellContent,
    MapCell,
    MapGeometry,
    MapJudgment,
    MapUnit,
    TapMark,
    UnitBrief,
    UnitId,
    View,
)
from ggge_ai_2.planner.ability_survey import SurveyedAbilities
from ggge_ai_2.planner.combination_survey import SurveyedCombination
from ggge_ai_2.planner.map_moves import (
    CELL_PIXELS,
    DETAIL_PAGES,
    MENU,
    OVERVIEW,
    SUMMARY,
    SWIPE_AREA,
    Area,
    Move,
    SwipeMap,
    TapAlly,
    TapEmpty,
    TapEnemy,
    UiAction,
    Wait,
    cell_for_mark,
    in_detail,
    is_readable,
    move_toward,
    open_detail,
    shift_to_map,
    swipe_map,
    unit_anchors,
    view_centre,
    way_back,
)
from ggge_ai_2.planner.map_view import view_of
from ggge_ai_2.planner.terrain_survey import TerrainSurvey, unit_frames
from ggge_ai_2.planner.unit_gaps import Gap, Part
from ggge_ai_2.planner.unit_survey import GoToScreens, PageAction, UnitSurvey, WaitIntent
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList
from ggge_ai_2.uisearch.contract import Allowed, UiPath, UiSearch, Unreachable
from ggge_ai_2.uisim.contract import (
    Operation,
    UiOperation,
    UiScreen,
    UiSim,
    UiUnitList,
)

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class SurveyDone:
    judgment: MapJudgment


MapSyncAction = (
    UiAction | TapAlly | TapEnemy | TapEmpty | SwipeMap | Wait | SurveyDone | Unreachable
)


class MapSync(Protocol):
    @property
    def judgment(self) -> MapJudgment | None: ...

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

    def finished(self) -> bool: ...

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
        /,
    ) -> MapSync: ...


@dataclass(frozen=True)
class _Tap:
    """A tap on a cell that can leave the mark: an empty cell or a unit candidate."""

    # The tapped cell in the view where the tap was chosen.
    cell: ViewCell
    number: int
    # The frame number when the tap was chosen.
    frame_seq: int
    # The tapped cell on the finished map, or None before the map is finished.
    map_cell: MapCell | None
    # False for a tap that does not read the terrain. The terrain box of its cell can be
    # out of the frame, so the tap uses no try of the cell.
    for_terrain: bool


@dataclass
class _ActiveUnit:
    """An active unit visit while off the overview or waiting to leave it."""

    survey: UnitSurvey
    start: int
    deadline: float
    left_overview: bool = False
    presses: int = 0
    press_deadline: float = 0.0


@dataclass
class NeoMapSyncPlanner:
    """Survey the map in two steps. The exploration joins the whole map and confirms each unit.
    The harvest then reads the terrain of each empty cell and the detail of each unit.

    The exploration plans only from the judgment of the frames: a unit of the judgment with no
    chevron and no panel is a unit candidate, and the planner taps it. The frame after the tap
    shows the panel of a unit, or the mark on an empty cell.
    """

    SWIPE_AREA: ClassVar[Area] = SWIPE_AREA
    # The jitter moves a swipe back off the exact reverse of the last swipe. Then the
    # next swipe starts from a new view and does not repeat a view that joins nothing.
    SWIPE_JITTER: ClassVar[int] = 125
    # The deadline of 'player_phase_overview__map_ally_unit' in 'stages.json'.
    ALLY_TAP_DEADLINE: ClassVar[float] = 4.6
    # The panel presses in the command menu before returning to the overview.
    MAX_PRESSES: ClassVar[int] = 2
    # The visits of one unit after its first visit, when that visit left a gap (user ruling,
    # 2026-12-01).
    MAX_REVISITS: ClassVar[int] = 2
    # A cell centre moves less than this between two frames of one camera place.
    SAME_PLACE: ClassVar[int] = 20
    SAME_PLACE_SHARE: ClassVar[float] = 0.6
    # The exploration actions without new data before a move to a random direction.
    STALL_ACTIONS: ClassVar[int] = 3

    stage: str
    # The frame number of the belief that started the survey. The survey reads only the
    # senses of later frames.
    start: int
    geometry: MapGeometry
    uisim: UiSim
    search: UiSearch
    rng: Random
    _last_drag: tuple[int, int] | None = field(default=None, init=False)
    _judgment: MapJudgment | None = field(default=None, init=False)
    # The planner numbers each tap on a cell that can leave the mark. Only the sense right after
    # the tap shows the effect of the tap alone. That sense must show the mark on the tapped
    # cell; then each later reading that shows a mark carries the number until the next tap,
    # or a sense off the overview or without a map.
    _taps: int = field(default=0, init=False)
    _pending_tap: _Tap | None = field(default=None, init=False)
    _live_tap: int | None = field(default=None, init=False)
    _last_frame: int | None = field(default=None, init=False)
    _views: list[View] = field(default_factory=lambda: list[View](), init=False)
    # Only a swipe, a screen change or a tap on a unit with a chevron moves the camera. The
    # planner taps no unit with a chevron in the exploration, so the camera stays between two
    # frames when the planner gave no other action between them. A frame of a camera that
    # stayed takes the mark of the frame before it, so that mapgeom joins the two frames
    # also when the panel of a tapped unit covers the cells (run 20261205-000256, frame 166).
    # The frame number of the last action or sense that can move the camera.
    _moved_at: int | None = field(default=None, init=False)
    # The frame number of the last view.
    _view_frame: int | None = field(default=None, init=False)
    # A new mark of a camera place that stayed stands for the mark that the place took: by
    # the number of the new tap, the number of that mark and the move from the new mark to it.
    _aliases: dict[int, tuple[int, Move]] = field(
        default_factory=lambda: dict[int, tuple[int, Move]](), init=False
    )
    # The move of the swipe that the last tap put the mark for.
    _mark_move: Move | None = field(default=None, init=False)
    _progress: tuple[object, ...] | None = field(default=None, init=False)
    _stalled: int = field(default=0, init=False)

    # Knowledge of each unit, keyed by its anchor cell on the finished map.
    _units: dict[MapCell, UnitSurvey] = field(
        default_factory=lambda: dict[MapCell, UnitSurvey](), init=False
    )
    _active: _ActiveUnit | None = field(default=None, init=False)

    # The map is fixed when the exploration ends. After that, the planner joins no more views.
    # Each sense on the overview only finds its place on the map and sets 'current' of the
    # judgment. These four fields are in use only after that.
    _terrain: TerrainSurvey | None = field(default=None, init=False)
    _shift: Move | None = field(default=None, init=False)
    # The places of the cells in the last view, or an empty mapping when the camera can have
    # moved since that view.
    _places: Mapping[ViewCell, CellPlace] = field(
        default_factory=lambda: dict[ViewCell, CellPlace](), init=False
    )
    # The map cell of the live tap mark.
    _marked: MapCell | None = field(default=None, init=False)
    # The terrain box of a view, by the index of the view, before the map is finished.
    _boxes: dict[int, tuple[ViewCell, frozenset[Terrain]]] = field(
        default_factory=lambda: dict[int, tuple[ViewCell, frozenset[Terrain]]](), init=False
    )

    @property
    def terrain_boxes(self) -> Mapping[MapCell, frozenset[Terrain]]:
        """The terrain box of each empty cell of the finished map that the survey read."""
        return {} if self._terrain is None else self._terrain.boxes

    @property
    def unit_terrain(self) -> Mapping[MapCell, Terrain]:
        """The terrain in the blue frame of each unit, by the anchor cell of the unit."""
        return unit_frames(self.details)

    @property
    def terrain_unread(self) -> Mapping[MapCell, str]:
        """Why the survey has no terrain of an empty cell."""
        return {} if self._terrain is None else self._terrain.unread

    @property
    def gaps(self) -> Mapping[MapCell, tuple[Gap, ...]]:
        """The required values of each unit that the survey did not read from the screen, by
        the anchor cell of the unit on the finished map."""
        if self._terrain is None:
            return {}
        judgment = self._terrain.judgment
        anchors = unit_anchors(judgment)
        unopened = (Gap(Part.SUMMARY, "unit_detail", "the unit detail did not open", None),)
        return {
            anchors[unit_id]: (
                unopened if (survey := self._units.get(anchors[unit_id])) is None else survey.gaps()
            )
            for unit_id in judgment.units
        }

    @property
    def panels(self) -> Mapping[MapCell, UnitPanel | None]:
        """The panel in the command menu of each unit that the player controls, by the anchor
        cell of the unit on the finished map. None when no panel showed."""
        return {
            anchor: survey.panel
            for anchor, survey in self._units.items()
            if survey.controllable and (survey.visited or survey.panel is not None)
        }

    @property
    def abilities(self) -> Mapping[MapCell, SurveyedAbilities | None]:
        """The '能力、OP' list of each unit, by the anchor cell of the unit on the finished map.
        None when the list is unread."""
        return {
            anchor: survey.surveyed_abilities()
            for anchor, survey in self._units.items()
            if survey.visited
        }

    @property
    def combinations(self) -> Mapping[MapCell, SurveyedCombination | None]:
        """The '組合資訊' tab of each unit, by the anchor cell of the unit on the finished map.
        None when the tab is unread."""
        return {
            anchor: survey.surveyed_combination()
            for anchor, survey in self._units.items()
            if survey.visited
        }

    @property
    def mech_properties(self) -> Mapping[MapCell, tuple[MechPropertyRow, ...] | None]:
        """The '裝置一覽' rows of each unit, by the anchor cell of the unit on the finished map.
        None when the list is unread."""
        return {
            anchor: survey.surveyed_properties()
            for anchor, survey in self._units.items()
            if survey.visited
        }

    @property
    def lists(self) -> Mapping[MapCell, SurveyedList | None]:
        """The '武裝、技能' list of each unit, by the anchor cell of the unit on the finished
        map. None when the list survey of the unit did not finish."""
        return {
            anchor: survey.surveyed_list()
            for anchor, survey in self._units.items()
            if survey.visited
        }

    @property
    def details(self) -> Mapping[MapCell, tuple[UnitDetailReading, ...]]:
        """The readings of the unit detail pages of each unit, by the anchor cell of the unit
        on the finished map, in time order."""
        return {
            anchor: pages for anchor, survey in self._units.items() if (pages := survey.details())
        }

    @property
    def judgment(self) -> MapJudgment | None:
        return self._judgment

    def finished(self) -> bool:
        return (
            self._terrain is not None
            and self._active is None
            and not self._pending_units(self._terrain.judgment)
            and not self._terrain.empty_cells()
        )

    def decide(self, belief: Belief) -> MapSyncAction:
        action = self._decide(belief)
        if not isinstance(action, (TapEnemy, TapEmpty, Wait)):
            self._moved_at = self._last_frame
        return action

    def _decide(self, belief: Belief) -> MapSyncAction:
        last_map, located = self._read(belief.history)
        judgment = self._judgment
        if located is not None:
            judgment = located
        elif self._terrain is None and last_map is not None:
            judgment = self.geometry.judge(self._views)
            if judgment is not None and explored(judgment):
                self._fix_map(judgment, last_map)
        self._judgment = judgment

        if judgment is not None and self.finished():
            return SurveyDone(judgment)
        if belief.ui is None:
            return Wait()
        if self._active is not None:
            action = self._step_active(self._active, belief)
            if action is not None:
                return action
            self._active = None
            if judgment is not None and self.finished():
                return SurveyDone(judgment)
        if belief.ui.screen is not OVERVIEW:
            return self._navigate(belief, (OVERVIEW,), way_back)
        # The survey reads nothing from the unit cards, and the closed list covers
        # fewer cells.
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
        latest = current.map
        if judgment.current is None:
            if self._last_drag is None and self._terrain is None:
                return Wait()
            jitter = self.SWIPE_JITTER
            last = self._last_drag or (0, 0)
            back = (
                -last[0] + self.rng.randint(-jitter, jitter),
                -last[1] + self.rng.randint(-jitter, jitter),
            )
            return self._swipe(latest, back)
        shift = shift_to_map(judgment.current, latest.cells)
        if self._terrain is not None:
            return self._harvest_step(judgment, latest, shift, belief, current)
        return self._explore_step(judgment, latest, shift, current.still.frame_seq)

    def _read(self, history: Sequence[Sensed]) -> tuple[MapReading | None, MapJudgment | None]:
        last_map: MapReading | None = None
        located: MapJudgment | None = None
        for sensed in history:
            seq = sensed.still.frame_seq
            if self._last_frame is not None and seq <= self._last_frame:
                continue
            self._last_frame = seq
            if self._active is not None:
                self._active.survey.observe(sensed)
            if self._terrain is not None:
                current_cells = self._find_place(sensed, self._terrain)
                located = replace(self._terrain.judgment, current=current_cells)
                continue
            reading = sensed.map
            mark = None if reading is None else reading.tap_mark
            if self._pending_tap is not None and seq > self._pending_tap.frame_seq:
                tap, self._pending_tap = self._pending_tap, None
                self._live_tap = tap.number if mark is not None and mark.cell == tap.cell else None
            if sensed.screen is not OVERVIEW or reading is None:
                self._live_tap = None
                self._moved_at = seq
            if reading is not None and reading.cells and seq > self.start:
                if mark is not None and mark.terrain:
                    self._boxes[len(self._views)] = (mark.cell, frozenset(mark.terrain))
                own = None
                if mark is not None and self._live_tap is not None:
                    own = self._standing_mark(TapMark(mark.cell, self._live_tap))
                self._views.append(
                    replace(view_of(sensed, self.stage), tap_mark=self._mark_of(own))
                )
                self._view_frame = seq
                last_map = reading
        return last_map, located

    def _standing_mark(self, mark: TapMark) -> TapMark:
        """Return the mark that the mark stands for."""
        if mark.tap not in self._aliases:
            return mark
        tap, (dx, dy) = self._aliases[mark.tap]
        return TapMark((mark.cell[0] + dx, mark.cell[1] + dy), tap)

    def _mark_of(self, own: TapMark | None) -> TapMark | None:
        """Return the mark of the new view: the mark of the last view when the camera stayed
        since that view, or else the mark that the frame shows."""
        stayed = self._view_frame is not None and (
            self._moved_at is None or self._moved_at < self._view_frame
        )
        kept = self._views[-1].tap_mark if stayed and self._views else None
        if kept is None:
            return own
        if own is not None and own.tap != kept.tap:
            move = (kept.cell[0] - own.cell[0], kept.cell[1] - own.cell[1])
            self._aliases[own.tap] = (kept.tap, move)
        return kept

    def _explore_step(
        self, judgment: MapJudgment, latest: MapReading, shift: Move, frame_seq: int
    ) -> MapSyncAction:
        progress = _progress(judgment)
        if progress != self._progress:
            self._progress, self._stalled = progress, 0
        stalled = self._stalled >= self.STALL_ACTIONS
        candidate = None if stalled else _candidate(judgment, latest, shift)
        action: MapSyncAction
        if candidate is not None:
            self._mark_move = None
            action = self._tap_candidate(candidate, frame_seq)
        elif self._mark_move is not None:
            move, self._mark_move = self._mark_move, None
            action = self._swipe(latest, _drag(move))
        else:
            move = None if stalled else exploration_move(judgment)
            if move is None:
                move = self._random_move(judgment)
            action = self._travel(latest, move, frame_seq)
        if not isinstance(action, Wait):
            self._stalled += 1
        return action

    def _random_move(self, judgment: MapJudgment) -> Move:
        """Return a move to a random side that the exploration has not finished."""
        current = judgment.current
        assert current is not None
        left, top, right, bottom = _box(current)
        reach_x, reach_y = _reach(current)
        unsettled = _unsettled(judgment)
        columns, rows = judgment.columns, judgment.rows
        sides = (
            ((0, -reach_y), not rows.start_closed or any(y < top for _, y in unsettled)),
            ((0, reach_y), not rows.end_closed or any(y > bottom for _, y in unsettled)),
            ((-reach_x, 0), not columns.start_closed or any(x < left for x, _ in unsettled)),
            ((reach_x, 0), not columns.end_closed or any(x > right for x, _ in unsettled)),
        )
        moves = [move for move, open_side in sides if open_side] or [move for move, _ in sides]
        return self.rng.choice(moves)

    def _pending_units(self, judgment: MapJudgment) -> dict[UnitId, tuple[MapCell, bool]]:
        anchors = unit_anchors(judgment)
        pending: dict[UnitId, tuple[MapCell, bool]] = {}
        for unit_id, unit in judgment.units.items():
            if unit.controllable is None:
                continue
            anchor = anchors[unit_id]
            survey = self._units.get(anchor)
            if survey is None or not survey.visited or survey.needs_revisit(self.MAX_REVISITS):
                pending[unit_id] = (anchor, unit.controllable)
        return pending

    def _start_active(
        self, anchor: MapCell, controllable: bool, current: Sensed, deadline: float
    ) -> None:
        survey = self._units.setdefault(anchor, UnitSurvey(anchor, controllable))
        survey.begin_visit(current.still.frame_seq)
        self._active = _ActiveUnit(survey, current.still.frame_seq, current.still.until + deadline)

    def _fix_map(self, judgment: MapJudgment, latest: MapReading) -> None:
        self._terrain = TerrainSurvey(judgment, self._seen_boxes())
        if judgment.current is None:
            return
        self._shift = shift_to_map(judgment.current, latest.cells)
        self._places = latest.places
        if self._live_tap is not None and latest.tap_mark is not None:
            self._marked = _moved(latest.tap_mark.cell, self._shift)

    def _seen_boxes(self) -> dict[MapCell, frozenset[Terrain]]:
        """Return the terrain boxes of the joined views, by the cell of the map. A cell with
        two different boxes is left out, so that the terrain step taps it."""
        shifts = self.geometry.placement(self._views)
        found: dict[MapCell, set[frozenset[Terrain]]] = {}
        for index, (cell, terrains) in self._boxes.items():
            shift = shifts.get(index)
            if shift is not None:
                found.setdefault(_moved(cell, shift), set()).add(terrains)
        return {cell: next(iter(seen)) for cell, seen in found.items() if len(seen) == 1}

    def _find_place(self, sensed: Sensed, terrain: TerrainSurvey) -> frozenset[MapCell] | None:
        """Find the place of the sense on the finished map, and read its tap mark."""
        judgment, reading, seq = terrain.judgment, sensed.map, sensed.still.frame_seq
        tap = self._pending_tap
        if tap is not None and seq > tap.frame_seq:
            self._pending_tap = None
        else:
            tap = None
        if sensed.screen is not OVERVIEW or reading is None or not reading.cells:
            self._fail_tap(terrain, tap, "the tap left the overview", seq)
            self._shift, self._places = None, {}
            self._live_tap, self._marked = None, None
            return None
        carried = None if self._shift is None else self._carry(self._shift, reading)
        mark = reading.tap_mark
        if tap is not None:
            # A mark on the tapped cell counts only when the camera did not move.
            on_cell = (
                mark is not None
                and carried is not None
                and tap.map_cell is not None
                and _moved(mark.cell, carried) == tap.map_cell
            )
            self._live_tap = tap.number if on_cell else None
            self._marked = tap.map_cell if on_cell else None
            if mark is None or not on_cell or tap.map_cell is None:
                self._fail_tap(terrain, tap, "no mark on the cell", seq)
            elif not mark.terrain:
                self._fail_tap(terrain, tap, "no terrain box", seq)
            else:
                terrain.record(tap.map_cell, frozenset(mark.terrain))
        elif mark is None:
            self._live_tap, self._marked = None, None
        if carried is None:
            number = None if self._marked is None else self._live_tap
            view = view_of(sensed, self.stage, number)
            carried = self.geometry.locate(judgment, view, self._marked)
        self._shift, self._places = carried, reading.places
        return (
            None if carried is None else frozenset(_moved(cell, carried) for cell in reading.cells)
        )

    def _fail_tap(
        self, terrain: TerrainSurvey, tap: _Tap | None, reason: str, frame_seq: int
    ) -> None:
        if tap is not None and tap.for_terrain and tap.map_cell is not None:
            terrain.fail(tap.map_cell, reason, self._shift, frame_seq)

    def _carry(self, shift: Move, reading: MapReading) -> Move | None:
        """Return the shift of the new view when the camera did not move, or None.

        The origin of a view is its first visible cell, so it can move while the camera
        stays. The places of the cells on the frame show if the camera stayed. A move by
        whole cells keeps these places, so a swipe or a tap on a unit clears '_places'.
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
        return _moved(shift, delta)

    def _step_active(self, active: _ActiveUnit, belief: Belief) -> MapSyncAction | None:
        assert belief.ui is not None
        still = belief.current_still
        if still is None or still.frame_seq <= active.start:
            return Wait()
        screen = belief.ui.screen
        if screen is OVERVIEW:
            if active.left_overview:
                active.survey.finish_visit(left_overview=True)
                return None
            if still.since > active.deadline:
                active.survey.finish_visit(left_overview=False)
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
        if best is not None:
            return UiAction(best.moves[0].operation)
        return Unreachable(goals[0])

    def _operation(self, belief: Belief, name: UiOperation) -> Operation | None:
        assert belief.ui is not None
        return next(
            (
                operation
                for operation in self.uisim.successors(belief.ui, screen_history(belief))
                if operation.name == name
            ),
            None,
        )

    def _clear_map_state(self) -> None:
        # A tap on a unit clears the tap mark and can shift the camera by whole cells or cover
        # the map, so the next overview sense must locate itself again.
        self._pending_tap, self._live_tap, self._marked = None, None, None
        self._mark_move = None
        self._places = {}

    def _tap_candidate(self, cell: ViewCell, frame_seq: int) -> TapEnemy:
        # A cell without a unit takes the tap as a tap on an empty cell and shows the mark.
        self._taps += 1
        self._pending_tap = _Tap(cell, self._taps, frame_seq, None, False)
        return TapEnemy(cell)

    def _tap_empty(self, cell: ViewCell, frame_seq: int, for_terrain: bool) -> TapEmpty:
        self._taps += 1
        map_cell = None if self._shift is None else _moved(cell, self._shift)
        self._pending_tap = _Tap(cell, self._taps, frame_seq, map_cell, for_terrain)
        return TapEmpty(cell)

    def _travel(self, latest: MapReading, move: Move, frame_seq: int) -> TapEmpty | SwipeMap | Wait:
        # The views of an empty area hold no units to join by. A tap mark that stays in view
        # across the swipe joins the next view to this one.
        mark = None if self._live_tap is None else latest.tap_mark
        # The camera can move one cell more than the swipe asks (run 20261204-235128, frame
        # 219), so the mark must stay in view after the longer move.
        longer = _longer(move)
        mark_stays = mark is not None and is_readable(
            latest, (mark.cell[0] - longer[0], mark.cell[1] - longer[1])
        )
        if not mark_stays:
            cell = cell_for_mark(latest, longer)
            if cell is not None:
                self._mark_move = move
                return self._tap_empty(cell, frame_seq, False)
        return self._swipe(latest, _drag(move))

    def _harvest_step(
        self,
        judgment: MapJudgment,
        latest: MapReading,
        shift: Move,
        belief: Belief,
        current: Sensed,
    ) -> MapSyncAction:
        """Harvest visible units and empty-cell terrain on the fixed map, then move to the
        nearest remaining gap."""
        terrain = self._terrain
        assert belief.ui is not None and judgment.current is not None and terrain is not None
        if self._mark_move is not None:
            move, self._mark_move = self._mark_move, None
            return self._swipe(latest, _drag(move))
        pending = self._pending_units(judgment)
        visible: list[tuple[UnitReading, MapCell, bool]] = []
        for unit in latest.units:
            unit_id = judgment.unit_cells.get(_moved(unit.pos, shift))
            if unit_id is None or unit_id not in pending or unit.cropped:
                continue
            anchor, controllable = pending[unit_id]
            if unit.controllable is controllable:
                visible.append((unit, anchor, controllable))
        # A locked unit already shows its panel. Tapping an empty cell would clear the lock.
        for unit, anchor, controllable in visible:
            if controllable:
                continue
            press = _panel_press(unit, latest)
            if press is None:
                continue
            action = self._navigate(belief, (SUMMARY,), open_detail(press))
            if isinstance(action, UiAction):
                self._start_active(anchor, False, current, action.operation.deadline)
            return action
        # Tapping an empty cell keeps the camera still and stays on the overview, whereas
        # tapping a unit can shift the camera and move visible empty cells under the HUD.
        cell = terrain.tappable(latest, shift)
        if cell is not None:
            return self._tap_empty(cell, current.still.frame_seq, True)
        centre = view_centre(judgment.current)
        if visible:
            # A tap on a unit that the player controls centres the camera on the unit, so
            # those units come last.
            unit, anchor, controllable = min(
                visible,
                key=lambda item: (
                    item[2],
                    abs(item[1][0] - centre[0]) + abs(item[1][1] - centre[1]),
                    item[1],
                ),
            )
            self._clear_map_state()
            if controllable:
                self._start_active(anchor, True, current, self.ALLY_TAP_DEADLINE)
                return TapAlly(unit.pos)
            return TapEnemy(unit.pos)
        unit_targets = {anchor for anchor, _ in pending.values()}
        candidates = sorted(
            unit_targets | terrain.empty_cells(),
            key=lambda item: (abs(item[0] - centre[0]) + abs(item[1] - centre[1]), item),
        )
        target = next(
            (
                candidate
                for candidate in candidates
                if candidate in unit_targets or terrain.approach_ready(candidate, judgment.current)
            ),
            None,
        )
        if target is None:
            return SurveyDone(judgment) if self.finished() else Wait()
        if target in unit_targets:
            move = move_toward(judgment.current, [target])
            if move is None:
                other = [item for item in candidates if item != target]
                move = move_toward(judgment.current, other)
            if move is None:
                return Wait()
            return self._travel(latest, move, current.still.frame_seq)
        if terrain.move_up_first(target, judgment.current):
            move = (0, -1)
        else:
            move = move_toward(judgment.current, [target]) or (self.rng.choice((-2, 2)), 0)
        travel = self._travel(latest, move, current.still.frame_seq)
        if not isinstance(travel, TapEmpty) and target in judgment.current:
            terrain.approached(target)
        return travel

    def _swipe(self, latest: MapReading, drag: tuple[int, int]) -> SwipeMap | Wait:
        swipe = swipe_map(latest, drag)
        if swipe is None:
            log.warning("no valid map swipe", extra={"drag": drag})
            return Wait()
        self._last_drag = (swipe.end[0] - swipe.start[0], swipe.end[1] - swipe.start[1])
        self._places = {}
        return swipe


def explored(judgment: MapJudgment) -> bool:
    """Return True when the judgment has the whole map: both axes closed, each cell settled,
    and each unit confirmed with its control and, without control, its whole brief."""
    if not judgment.complete():
        return False
    if any(
        content is CellContent.OCCUPIED and cell not in judgment.unit_cells
        for cell, content in judgment.cells.items()
    ):
        return False
    return all(_known(unit) for unit in judgment.units.values())


def exploration_move(judgment: MapJudgment) -> Move | None:
    """Return the next move of the camera in the exploration, or None when nothing is left.

    The exploration closes the top border, then the left border, then sweeps the rows to
    the right and to the left by turns, and goes down. With every border closed it goes to
    the nearest unsettled cell. Each move takes a third to two thirds of the limit on each
    axis that moves.
    """
    current = judgment.current
    assert current is not None
    reach_x, reach_y = _reach(current)
    columns, rows = judgment.columns, judgment.rows
    if not rows.start_closed:
        return (0, _stride(-reach_y, reach_y))
    if not columns.start_closed:
        return (_stride(-reach_x, reach_x), 0)
    centre = view_centre(current)
    unsettled = _unsettled(judgment)
    if columns.end_closed and rows.end_closed:
        return _move_toward(
            current,
            sorted(
                unsettled,
                key=lambda cell: (abs(cell[0] - centre[0]) + abs(cell[1] - centre[1]), cell),
            ),
        )
    if not columns.end_closed:
        unsettled |= {(columns.length, y) for y in range(rows.length)}
    if not rows.end_closed:
        unsettled |= {(x, rows.length) for x in range(columns.length)}
    _left, top, _right, bottom = _box(current)
    in_rows = sorted(
        (cell for cell in unsettled if top <= cell[1] <= bottom),
        key=lambda cell: (abs(cell[0] - centre[0]), abs(cell[1] - centre[1]), cell),
    )
    for x, _ in in_rows:
        step = _stride(x - centre[0], reach_x)
        if step:
            return (step, 0)
    below = sorted(
        (cell for cell in unsettled if cell[1] > bottom),
        key=lambda cell: (cell[1], abs(cell[0] - centre[0]), cell),
    )
    above = sorted(
        (cell for cell in unsettled if cell[1] < top),
        key=lambda cell: (-cell[1], abs(cell[0] - centre[0]), cell),
    )
    return _move_toward(current, [*below, *above])


def _move_toward(current: frozenset[MapCell], targets: Sequence[MapCell]) -> Move | None:
    centre = view_centre(current)
    reach_x, reach_y = _reach(current)
    for x, y in targets:
        move = (_stride(x - centre[0], reach_x), _stride(y - centre[1], reach_y))
        if move != (0, 0):
            return move
    return None


def _unsettled(judgment: MapJudgment) -> set[MapCell]:
    """Return the cells that the exploration has yet to settle: the uncertain cells, the
    occupied cells without a unit, and the unit candidates."""
    found = set(judgment.uncertain)
    found.update(
        cell
        for cell, content in judgment.cells.items()
        if content is CellContent.OCCUPIED and cell not in judgment.unit_cells
    )
    anchors = unit_anchors(judgment)
    found.update(
        anchors[unit_id]
        for unit_id, unit in judgment.units.items()
        if unit.controllable is not True and not _complete(unit.brief)
    )
    return found


def _candidate(judgment: MapJudgment, latest: MapReading, shift: Move) -> ViewCell | None:
    """Return the view cell of the first unit candidate of the reading, or None.

    A unit candidate is a unit of the reading without a chevron, on a cell that the judgment
    does not show as empty, and without the whole brief from a panel.
    """
    for unit in sorted(latest.units, key=lambda item: (item.pos[1], item.pos[0])):
        # A tap on a locked unit does not show its panel again.
        if unit.cropped or unit.controllable is True or unit.selected or unit.enemy_selected:
            continue
        cell = _moved(unit.pos, shift)
        if judgment.cells.get(cell) is CellContent.EMPTY:
            continue
        unit_id = judgment.unit_cells.get(cell)
        if unit_id is None:
            return unit.pos
        judged = judgment.units[unit_id]
        if judged.controllable is not True and not _complete(judged.brief):
            return unit.pos
    return None


def _progress(judgment: MapJudgment) -> tuple[object, ...]:
    """Return the data of the judgment that grows while the exploration finds new data."""
    contents = Counter(judgment.cells.values())
    return (
        judgment.columns,
        judgment.rows,
        tuple(sorted(contents.items())),
        len(judgment.unit_cells),
        sum(1 for unit in judgment.units.values() if _known(unit)),
    )


def _known(unit: MapUnit) -> bool:
    return unit.controllable is True or (unit.controllable is False and _complete(unit.brief))


def _box(cells: Iterable[MapCell]) -> tuple[int, int, int, int]:
    xs, ys = zip(*cells, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def _reach(current: Iterable[MapCell]) -> tuple[int, int]:
    """Return half of the range of the view on each axis: the longest move of one swipe."""
    left, top, right, bottom = _box(current)
    return max(1, (right - left) // 2), max(1, (bottom - top) // 2)


def _stride(distance: int, reach: int) -> int:
    """Return the move on one axis toward a cell at the distance: a third to two thirds of the
    reach. The whole reach is kept for a move out of a stall."""
    if distance == 0:
        return 0
    shortest = max(1, -(-reach // 3))
    longest = max(shortest, 2 * reach // 3)
    length = max(shortest, min(longest, abs(distance)))
    return length if distance > 0 else -length


def _longer(move: Move) -> Move:
    """Return the move with one more cell on each axis that moves."""
    return (
        move[0] + (move[0] > 0) - (move[0] < 0),
        move[1] + (move[1] > 0) - (move[1] < 0),
    )


def _drag(move: Move) -> tuple[int, int]:
    return (-move[0] * CELL_PIXELS, -move[1] * CELL_PIXELS)


def _panel_press(unit: UnitReading, latest: MapReading) -> UiOperation | None:
    # The panel and the lock show in the same frame, so the panel is the panel of this unit.
    if unit.enemy_selected and latest.enemy_panel is not None:
        return UiOperation.OVERVIEW_ENEMY_PANEL_TAP
    if unit.selected and latest.panel is not None:
        return UiOperation.OVERVIEW_ALLY_PANEL_TAP
    return None


def _moved(cell: tuple[int, int], move: Move) -> tuple[int, int]:
    return cell[0] + move[0], cell[1] + move[1]


def _complete(brief: UnitBrief | None) -> bool:
    return brief is not None and all(
        getattr(brief, item.name) is not None for item in fields(brief)
    )
