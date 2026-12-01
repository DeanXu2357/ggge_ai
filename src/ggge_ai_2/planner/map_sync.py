from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, fields, replace
from random import Random
from typing import ClassVar

from ggge_ai_2.belief.contract import (
    Belief,
    CellPlace,
    MapReading,
    MechParameters,
    MechPropertyRow,
    ParameterKind,
    PilotParameters,
    Sensed,
    Terrain,
    UnitDetailReading,
    UnitReading,
    ViewCell,
    screen_history,
)
from ggge_ai_2.mapgeom.contract import (
    MapCell,
    MapGeometry,
    MapJudgment,
    UnitBrief,
    UnitId,
    View,
)
from ggge_ai_2.planner.ability_survey import AbilitySurvey, SurveyedAbilities
from ggge_ai_2.planner.combination_survey import CombinationSurvey, SurveyedCombination
from ggge_ai_2.planner.list_scroll import ScrollUp
from ggge_ai_2.planner.map_moves import (
    ABILITY_TAB,
    CELL_PIXELS,
    COMBINATION_TAB,
    DETAIL_PAGES,
    DETAIL_TAB,
    MECH_PROPERTY,
    OVERVIEW,
    SUMMARY,
    SWIPE_AREA,
    WEAPON_INFO,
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
from ggge_ai_2.planner.summary_visit import SummaryVisit, VisitDone, VisitMissed
from ggge_ai_2.planner.terrain_survey import TerrainSurvey, unit_frames
from ggge_ai_2.planner.weapon_skill_survey import (
    ListDone,
    ListSurvey,
    Scroll,
    SurveyedList,
    TapCard,
)
from ggge_ai_2.uisearch.contract import AlreadyAtGoal, UiMove, UiSearch, Unreachable
from ggge_ai_2.uisim.contract import (
    Operation,
    UiOperation,
    UiScreen,
    UiSim,
    UiUnitList,
)

log = logging.getLogger(__name__)


MECH_PARAMETERS = tuple(item.name for item in fields(MechParameters) if item.name != "level")
PILOT_PARAMETERS = tuple(item.name for item in fields(PilotParameters) if item.name != "level")
RAISED_AND_BONUS = frozenset({ParameterKind.RAISED_TOTAL, ParameterKind.BONUS})


@dataclass(frozen=True)
class SurveyDone:
    judgment: MapJudgment


MapSyncAction = (
    UiAction | TapAlly | TapEnemy | TapEmpty | SwipeMap | Wait | SurveyDone | Unreachable
)


@dataclass(frozen=True)
class _Tap:
    """A tap on an empty cell."""

    # The tapped cell in the view where the tap was chosen.
    cell: ViewCell
    number: int
    # The frame number when the tap was chosen.
    frame_seq: int
    # The tapped cell on the finished map, or None before the map is finished.
    map_cell: MapCell | None
    # False for a tap that only puts a mark before a swipe. The terrain box of its cell can be
    # out of the frame, so the tap uses no try of the cell.
    for_terrain: bool


@dataclass
class _Visit:
    # The anchor cell of the unit on the finished map.
    anchor: MapCell
    # The frame number when the long press was chosen. The visit keeps only detail readings
    # of later frames.
    start: int
    # The long press missed when no unit detail page shows by this time.
    deadline: float
    opened: bool = False
    readings: list[Sensed] = field(default_factory=lambda: list[Sensed]())
    survey: ListSurvey = field(default_factory=ListSurvey)
    abilities: AbilitySurvey = field(default_factory=AbilitySurvey)
    combination: CombinationSurvey = field(default_factory=CombinationSurvey)
    # None when the list is unread.
    properties: tuple[MechPropertyRow, ...] | None = None
    properties_read: bool = False


@dataclass
class MapSyncPlanner:
    SWIPE_AREA: ClassVar[Area] = SWIPE_AREA
    # The jitter moves a swipe back off the exact reverse of the last swipe. Then the
    # next swipe starts from a new view and does not repeat a view that joins nothing.
    SWIPE_JITTER: ClassVar[int] = 125
    # The tabs show a number with a bonus in turn as the total and as the bonus, about 3 s
    # each in recording 20261014 (#515 to #532). A glyph without a template keeps a number
    # unread, so the planner stops waiting after this time. This value is a hypothesis.
    TAB_WAIT: ClassVar[float] = 10.0
    # The deadline of 'player_phase_overview__map_ally_unit' in 'stages.json'.
    ALLY_TAP_DEADLINE: ClassVar[float] = 4.6
    # The survey gives up a unit that the player controls after this number of misses. The
    # terrain step tries the unit again.
    MAX_MISSES: ClassVar[int] = 2
    # A cell centre moves less than this between two frames of one camera place.
    SAME_PLACE: ClassVar[int] = 20
    SAME_PLACE_SHARE: ClassVar[float] = 0.6
    # The column of a weapon card tap. The cards span x 790 to 2010 on the test phone.
    CARD_TAP_X: ClassVar[int] = 1400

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
    # The planner numbers each tap on an empty cell. Each cycle sends one action, so only the
    # sense right after the tap shows the effect of the tap alone. That sense must show the
    # mark on the tapped cell; then each later reading that shows a mark carries the number
    # until the next tap moves the mark, a tap on an enemy removes it, or a sense off the
    # overview or without a map comes. The screens that select an action or a weapon open only
    # after a tap on one of our units. A sense without a map is a screen that covers the map,
    # such as the unit detail. It is not known if the mark stays after such screens, so the
    # planner treats the mark as gone.
    _taps: int = field(default=0, init=False)
    _pending_tap: _Tap | None = field(default=None, init=False)
    _live_tap: int | None = field(default=None, init=False)
    _last_frame: int | None = field(default=None, init=False)
    _views: list[View] = field(default_factory=lambda: list[View](), init=False)
    _tapped_before_swipe: bool = field(default=False, init=False)
    _details: dict[MapCell, tuple[UnitDetailReading, ...]] = field(
        default_factory=lambda: dict[MapCell, tuple[UnitDetailReading, ...]](), init=False
    )
    _visit: _Visit | None = field(default=None, init=False)
    _lists: dict[MapCell, SurveyedList | None] = field(
        default_factory=lambda: dict[MapCell, SurveyedList | None](), init=False
    )
    _abilities: dict[MapCell, SurveyedAbilities | None] = field(
        default_factory=lambda: dict[MapCell, SurveyedAbilities | None](), init=False
    )
    _combinations: dict[MapCell, SurveyedCombination | None] = field(
        default_factory=lambda: dict[MapCell, SurveyedCombination | None](), init=False
    )
    _mech_properties: dict[MapCell, tuple[MechPropertyRow, ...] | None] = field(
        default_factory=lambda: dict[MapCell, tuple[MechPropertyRow, ...] | None](), init=False
    )

    # The map is fixed when it is finished. After that, the planner joins no more views. Each
    # sense on the overview only finds its place on the map and sets 'current' of the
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
    _controlled_visit: SummaryVisit | None = field(default=None, init=False)
    _misses: dict[MapCell, int] = field(default_factory=lambda: dict[MapCell, int](), init=False)
    _controlled: dict[MapCell, UnitDetailReading | None] = field(
        default_factory=lambda: dict[MapCell, UnitDetailReading | None](), init=False
    )

    @property
    def terrain_boxes(self) -> Mapping[MapCell, frozenset[Terrain]]:
        """The terrain box of each empty cell of the finished map that the survey read."""
        return {} if self._terrain is None else self._terrain.boxes

    @property
    def unit_terrain(self) -> Mapping[MapCell, Terrain]:
        """The terrain in the blue frame of each unit, by the anchor cell of the unit."""
        return unit_frames(self._details, self._controlled)

    @property
    def terrain_unread(self) -> Mapping[MapCell, str]:
        """Why the survey has no terrain of a cell, or of a unit by its anchor cell."""
        return {} if self._terrain is None else self._terrain.unread

    @property
    def controlled(self) -> Mapping[MapCell, UnitDetailReading | None]:
        """The summary page of each unit that the player controls, by the anchor cell of the
        unit on the finished map. None when the visit did not read the page."""
        return self._controlled

    @property
    def abilities(self) -> Mapping[MapCell, SurveyedAbilities | None]:
        """The '能力、OP' list of each unit, by the anchor cell of the unit on the finished map.
        None when the list is unread."""
        return self._abilities

    @property
    def combinations(self) -> Mapping[MapCell, SurveyedCombination | None]:
        """The '組合資訊' tab of each unit, by the anchor cell of the unit on the finished map.
        None when the tab is unread."""
        return self._combinations

    @property
    def mech_properties(self) -> Mapping[MapCell, tuple[MechPropertyRow, ...] | None]:
        """The '裝置一覽' rows of each unit, by the anchor cell of the unit on the finished map.
        None when the list is unread."""
        return self._mech_properties

    @property
    def lists(self) -> Mapping[MapCell, SurveyedList | None]:
        """The '武裝、技能' list of each unit, by the anchor cell of the unit on the finished
        map. None when the list survey of the unit did not finish."""
        return self._lists

    @property
    def details(self) -> Mapping[MapCell, tuple[UnitDetailReading, ...]]:
        """The readings of the unit detail pages of each unit, by the anchor cell of the unit
        on the finished map, in time order."""
        return self._details

    @property
    def judgment(self) -> MapJudgment | None:
        return self._judgment

    @property
    def views(self) -> tuple[View, ...]:
        return tuple(self._views)

    def finished(self) -> bool:
        return (
            self._units_done()
            and self._controlled_visit is None
            and self._terrain is not None
            and not self._terrain.empty_cells()
            and not self._unit_gaps()
        )

    def _units_done(self) -> bool:
        judgment = self._judgment
        if judgment is None or not _map_finished(judgment):
            return False
        return not self._without_detail(judgment) and not self._not_visited(judgment)

    def _unit_gaps(self) -> dict[MapCell, bool]:
        """Return whether the player controls each unit without a terrain, by its anchor."""
        judgment, terrain = self._judgment, self._terrain
        assert judgment is not None and terrain is not None, "the map is finished"
        anchors = unit_anchors(judgment)
        frames = self.unit_terrain
        return {
            anchors[unit_id]: unit.controllable is True
            for unit_id, unit in judgment.units.items()
            if anchors[unit_id] not in frames and anchors[unit_id] not in terrain.unread
        }

    def _not_visited(self, judgment: MapJudgment) -> dict[UnitId, MapCell]:
        anchors = unit_anchors(judgment)
        return {
            unit_id: anchors[unit_id]
            for unit_id, unit in judgment.units.items()
            if unit.controllable is True and anchors[unit_id] not in self._controlled
        }

    def _without_detail(self, judgment: MapJudgment) -> dict[UnitId, MapCell]:
        anchors = unit_anchors(judgment)
        return {
            unit_id: anchors[unit_id]
            for unit_id, unit in judgment.units.items()
            if unit.controllable is False and anchors[unit_id] not in self._details
        }

    def _judge(self, belief: Belief) -> None:
        surveyed = len(self._views)
        last_map: MapReading | None = None
        for sensed in belief.history:
            seq = sensed.still.frame_seq
            if self._last_frame is not None and seq <= self._last_frame:
                continue
            self._last_frame = seq
            if self._visit is not None and sensed.detail is not None and seq > self._visit.start:
                self._visit.readings.append(sensed)
            if self._terrain is not None:
                self._find_place(sensed, self._terrain)
                continue
            mark = None if sensed.map is None else sensed.map.tap_mark
            if self._pending_tap is not None and seq > self._pending_tap.frame_seq:
                tap, self._pending_tap = self._pending_tap, None
                self._live_tap = tap.number if mark is not None and mark.cell == tap.cell else None
            if sensed.screen is not OVERVIEW or sensed.map is None:
                self._live_tap = None
            if sensed.map is not None and seq > self.start:
                if mark is not None and mark.terrain:
                    self._boxes[len(self._views)] = (mark.cell, frozenset(mark.terrain))
                tap_id = None if mark is None else self._live_tap
                self._views.append(view_of(sensed, self.stage, tap_id))
                last_map = sensed.map
        if last_map is None or len(self._views) == surveyed:
            return
        self._judgment = self.geometry.judge(self._views)
        if self._judgment is not None and _map_finished(self._judgment):
            self._fix_map(self._judgment, last_map)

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

    def _find_place(self, sensed: Sensed, terrain: TerrainSurvey) -> None:
        """Find the place of the sense on the finished map, and read its tap mark."""
        judgment, reading, seq = self._judgment, sensed.map, sensed.still.frame_seq
        assert judgment is not None, "the map is finished"
        tap = self._pending_tap
        if tap is not None and seq > tap.frame_seq:
            self._pending_tap = None
        else:
            tap = None
        if sensed.screen is not OVERVIEW or reading is None or not reading.cells:
            self._fail_tap(terrain, tap, "the tap left the overview", seq)
            self._shift, self._places = None, {}
            self._live_tap, self._marked = None, None
            self._judgment = replace(judgment, current=None)
            return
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
        current = (
            None if carried is None else frozenset(_moved(cell, carried) for cell in reading.cells)
        )
        self._judgment = replace(judgment, current=current)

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

    def decide(self, belief: Belief) -> MapSyncAction:
        self._judge(belief)
        if self.finished():
            assert self._judgment is not None, "a finished survey has a judgment"
            return SurveyDone(self._judgment)
        if belief.ui is None:
            return Wait()
        if self._controlled_visit is not None:
            anchor = self._controlled_visit.anchor
            match self._controlled_visit.next(belief):
                case VisitDone(reading):
                    self._end_visit(anchor, reading)
                case VisitMissed():
                    if self._units_done():
                        self._end_visit(anchor, None)
                    else:
                        self._miss(anchor)
                case action:
                    return action
            self._controlled_visit = None
            if self.finished():
                assert self._judgment is not None, "a finished survey has a judgment"
                return SurveyDone(self._judgment)
        visit = self._visit
        if visit is not None:
            if belief.ui.screen in DETAIL_PAGES:
                visit.opened = True
                return self._read_detail(visit, belief)
            if visit.opened:
                self._details[visit.anchor] = tuple(_detail(record) for record in visit.readings)
                surveyed = visit.survey.result() if visit.survey.finished else None
                self._lists[visit.anchor] = surveyed
                _log_list(visit, surveyed)
                abilities = visit.abilities.result() if visit.abilities.finished else None
                self._abilities[visit.anchor] = abilities
                _log_abilities(visit, abilities)
                combination = visit.combination.result()
                self._combinations[visit.anchor] = combination
                _log_combination(visit, combination)
                properties = visit.properties if visit.properties_read else None
                self._mech_properties[visit.anchor] = properties
                _log_properties(visit, properties)
                self._visit = None
                if self.finished():
                    assert self._judgment is not None, "a finished survey has a judgment"
                    return SurveyDone(self._judgment)
            elif belief.current_still is not None and belief.current_still.since > visit.deadline:
                self._visit = None
            else:
                return Wait()
        match self.search.first_move(belief.ui, screen_history(belief), OVERVIEW, way_back):
            case UiMove(operation):
                return UiAction(operation)
            case Unreachable() as unreachable:
                return unreachable
            case AlreadyAtGoal():
                pass
        # The survey reads nothing from the unit cards, and the closed list covers
        # fewer cells.
        if belief.ui.unit_list is UiUnitList.OPEN:
            toggle = next(
                (
                    op
                    for op in self.uisim.successors(belief.ui, screen_history(belief))
                    if op.name == UiOperation.OVERVIEW_UNIT_LIST
                ),
                None,
            )
            if toggle is not None:
                return UiAction(toggle)
        current = belief.history[-1] if belief.history else None
        if current is None or current.map is None or current.still.frame_seq <= self.start:
            return Wait()
        judgment = self._judgment
        if judgment is None:
            return Wait()
        latest = current.map
        if judgment.current is None:
            if self._terrain_exhausted():
                return self._end_terrain(judgment)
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
        if self._units_done():
            return self._terrain_step(judgment, latest, shift, belief, current)
        if _map_finished(judgment):
            return self._detail_step(judgment, latest, shift, belief, current)
        target = _tap_target(judgment, latest, shift)
        if target is not None:
            return self._tap_unit(target)
        move = move_toward(judgment.current, _targets(judgment, view_centre(judgment.current)))
        if move is None:
            return Wait()
        return self._travel(latest, move, current.still.frame_seq)

    def _tap_unit(self, target: ViewCell) -> TapEnemy:
        # A tap on a unit removes the tap mark. It can also move the camera by whole cells, so
        # the next view must find its place again.
        self._pending_tap, self._live_tap, self._marked = None, None, None
        self._places = {}
        return TapEnemy(target)

    def _tap_empty(self, cell: ViewCell, frame_seq: int, for_terrain: bool) -> TapEmpty:
        self._taps += 1
        map_cell = None if self._shift is None else _moved(cell, self._shift)
        self._pending_tap = _Tap(cell, self._taps, frame_seq, map_cell, for_terrain)
        return TapEmpty(cell)

    def _travel(self, latest: MapReading, move: Move, frame_seq: int) -> TapEmpty | SwipeMap:
        # The views of an empty area hold no units to join by. A tap mark that stays in view
        # across the swipe joins the next view to this one.
        mark = None if self._live_tap is None else latest.tap_mark
        mark_stays = mark is not None and is_readable(
            latest, (mark.cell[0] - move[0], mark.cell[1] - move[1])
        )
        if not mark_stays and not self._tapped_before_swipe:
            cell = cell_for_mark(latest, move)
            if cell is not None:
                self._tapped_before_swipe = True
                return self._tap_empty(cell, frame_seq, False)
        self._tapped_before_swipe = False
        drag = (-move[0] * CELL_PIXELS, -move[1] * CELL_PIXELS)
        return self._swipe(latest, drag)

    def _detail_step(
        self,
        judgment: MapJudgment,
        latest: MapReading,
        shift: Move,
        belief: Belief,
        current: Sensed,
    ) -> MapSyncAction:
        assert belief.ui is not None and judgment.current is not None
        missing = self._without_detail(judgment)
        if not missing:
            return self._visit_controlled(judgment, latest, shift, current)
        visible: list[tuple[UnitReading, MapCell]] = []
        for unit in latest.units:
            unit_id = judgment.unit_cells.get((unit.pos[0] + shift[0], unit.pos[1] + shift[1]))
            if unit_id is None or unit_id not in missing:
                continue
            if not unit.cropped and unit.controllable is False:
                visible.append((unit, missing[unit_id]))
        for unit, anchor in visible:
            press = self._press_panel(unit, latest, belief)
            if isinstance(press, UiAction):
                deadline = current.still.until + press.operation.deadline
                self._visit = _Visit(anchor, current.still.frame_seq, deadline)
            if press is not None:
                return press
        if visible:
            return self._tap_unit(visible[0][0].pos)
        centre = view_centre(judgment.current)
        targets = sorted(
            missing.values(),
            key=lambda cell: (abs(cell[0] - centre[0]) + abs(cell[1] - centre[1]), cell),
        )
        move = move_toward(judgment.current, targets)
        if move is None:
            return Wait()
        return self._travel(latest, move, current.still.frame_seq)

    def _press_panel(
        self, unit: UnitReading, latest: MapReading, belief: Belief
    ) -> UiAction | Unreachable | None:
        """Return the press on the panel of a locked unit, or None when it is not locked."""
        assert belief.ui is not None
        # The panel and the lock show in the same frame, so the panel is the panel of
        # this unit.
        if unit.enemy_selected and latest.enemy_panel is not None:
            press = UiOperation.OVERVIEW_ENEMY_PANEL_TAP
        elif unit.selected and latest.panel is not None:
            press = UiOperation.OVERVIEW_ALLY_PANEL_TAP
        else:
            return None
        match self.search.first_move(
            belief.ui, screen_history(belief), SUMMARY, open_detail(press)
        ):
            case UiMove(operation):
                return UiAction(operation)
            case Unreachable() | AlreadyAtGoal():
                return Unreachable(SUMMARY)

    def _terrain_step(
        self,
        judgment: MapJudgment,
        latest: MapReading,
        shift: Move,
        belief: Belief,
        current: Sensed,
    ) -> MapSyncAction:
        """Fill the terrain that the survey did not read on its way."""
        terrain = self._terrain
        assert terrain is not None and judgment.current is not None, "the map is finished"
        gaps = self._unit_gaps()
        action = self._visit_gap(gaps, judgment, latest, shift, belief, current)
        if action is not None:
            return action
        cell = terrain.tappable(latest, shift)
        if cell is not None:
            return self._tap_empty(cell, current.still.frame_seq, True)
        target = terrain.target(judgment.current, self._unit_gaps())
        if target is None:
            return SurveyDone(judgment) if self.finished() else Wait()
        if self._terrain_exhausted():
            return self._end_terrain(judgment)
        if terrain.move_up_first(target, judgment.current):
            move = (0, -1)
        else:
            move = move_toward(judgment.current, [target]) or (self.rng.choice((-2, 2)), 0)
        travel = self._travel(latest, move, current.still.frame_seq)
        if isinstance(travel, SwipeMap) and target in judgment.current:
            terrain.approached(target)
        return travel

    def _visit_gap(
        self,
        gaps: Mapping[MapCell, bool],
        judgment: MapJudgment,
        latest: MapReading,
        shift: Move,
        belief: Belief,
        current: Sensed,
    ) -> MapSyncAction | None:
        """Open the summary page of a unit in view without a terrain, or return None."""
        terrain = self._terrain
        assert terrain is not None, "the map is finished"
        anchors = unit_anchors(judgment)
        visible: list[tuple[UnitReading, MapCell]] = []
        for unit in latest.units:
            unit_id = judgment.unit_cells.get(_moved(unit.pos, shift))
            anchor = None if unit_id is None else anchors[unit_id]
            if anchor is None or unit.cropped or unit.pos not in latest.places:
                continue
            if anchor in gaps and unit.controllable is gaps[anchor]:
                visible.append((unit, anchor))
        for unit, anchor in visible:
            press = None if gaps[anchor] else self._press_panel(unit, latest, belief)
            if isinstance(press, UiAction):
                self._start_visit(anchor, current, press.operation.deadline)
            if press is not None:
                return press
        if not visible:
            return None
        unit, anchor = visible[0]
        if gaps[anchor]:
            return self._tap_ally(unit, anchor, current)
        return self._tap_unit(unit.pos) if terrain.try_lock(anchor) else None

    def _terrain_exhausted(self) -> bool:
        return self._units_done() and self._terrain is not None and self._terrain.exhausted()

    def _end_terrain(self, judgment: MapJudgment) -> SurveyDone:
        terrain = self._terrain
        assert terrain is not None, "the map is finished"
        rest = terrain.empty_cells() | self._unit_gaps().keys()
        terrain.give_up(rest, f"no new terrain after {terrain.MAX_IDLE_SWIPES} swipes")
        return SurveyDone(judgment)

    def _start_visit(self, anchor: MapCell, current: Sensed, deadline: float) -> None:
        self._controlled_visit = SummaryVisit(
            anchor, self.search, current.still.frame_seq, current.still.until + deadline
        )

    def _tap_ally(self, unit: UnitReading, anchor: MapCell, current: Sensed) -> TapAlly:
        # The command menu covers the map, so the tap mark is gone after it.
        self._pending_tap, self._live_tap, self._marked = None, None, None
        self._places = {}
        self._start_visit(anchor, current, self.ALLY_TAP_DEADLINE)
        return TapAlly(unit.pos)

    def _end_visit(self, anchor: MapCell, reading: UnitDetailReading | None) -> None:
        retry = anchor in self._controlled or anchor in self._details
        if reading is None and not retry:
            log.warning("controlled unit unread", extra={"anchor": anchor})
        if anchor in self._details:
            if reading is not None:
                self._details[anchor] = (*self._details[anchor], reading)
        elif reading is not None or not retry:
            self._controlled[anchor] = reading
        if not retry:
            return
        assert self._terrain is not None, "only the terrain step visits a unit again"
        if anchor in self.unit_terrain:
            self._terrain.progress()
        else:
            self._terrain.fail_unit(anchor)

    def _visit_controlled(
        self, judgment: MapJudgment, latest: MapReading, shift: Move, current: Sensed
    ) -> MapSyncAction:
        assert judgment.current is not None
        missing = self._not_visited(judgment)
        for unit in latest.units:
            unit_id = judgment.unit_cells.get((unit.pos[0] + shift[0], unit.pos[1] + shift[1]))
            if unit_id not in missing or unit.cropped or unit.controllable is not True:
                continue
            return self._tap_ally(unit, missing[unit_id], current)
        middle = view_centre(judgment.current)
        targets = sorted(
            missing.values(),
            key=lambda cell: (abs(cell[0] - middle[0]) + abs(cell[1] - middle[1]), cell),
        )
        move = move_toward(judgment.current, targets)
        if move is None:
            self._miss(targets[0])
            return Wait()
        return self._travel(latest, move, current.still.frame_seq)

    def _miss(self, anchor: MapCell) -> None:
        self._misses[anchor] = self._misses.get(anchor, 0) + 1
        if self._misses[anchor] >= self.MAX_MISSES:
            self._controlled[anchor] = None
            log.warning("controlled unit did not open", extra={"anchor": anchor})

    def _read_detail(self, visit: _Visit, belief: Belief) -> MapSyncAction:
        assert belief.ui is not None
        still = belief.current_still
        records = visit.readings
        if still is None or not records or records[-1].still != still:
            return Wait()
        screen = belief.ui.screen
        latest = _detail(records[-1])
        if screen is MECH_PROPERTY:
            listing = latest.mech_property_list
            if listing is None:
                return Wait()
            visit.properties = None if listing.cut else listing.rows
            visit.properties_read = True
            return self._detail_move(belief, SUMMARY)
        if screen is WEAPON_INFO:
            if latest.weapon_info is None:
                return Wait()
            visit.survey.observe_info(latest.weapon_info)
            return self._detail_move(belief, DETAIL_TAB)
        if screen is DETAIL_TAB and latest.weapon_skill_list is not None:
            visit.survey.observe(latest.weapon_skill_list, records[-1].still.frame_seq)
            match visit.survey.next():
                case TapCard(row):
                    card = self._operation(belief, UiOperation.UNIT_DETAIL_ACTION_WEAPON_CARD)
                    if card is not None:
                        return UiAction(card, (self.CARD_TAP_X, row))
                case Scroll():
                    scroll = self._operation(belief, UiOperation.UNIT_DETAIL_ACTION_SCROLL)
                    if scroll is not None:
                        return UiAction(scroll)
                case ListDone():
                    pass
        if screen is ABILITY_TAB and latest.ability_list is not None:
            visit.abilities.observe(latest.ability_list, records[-1].still.frame_seq)
            action = visit.abilities.next()
            if not isinstance(action, ListDone):
                scroll = self._operation(belief, UiOperation.UNIT_DETAIL_ABILITY_SCROLL)
                if scroll is not None:
                    return UiAction(scroll, reverse=isinstance(action, ScrollUp))
        if screen is COMBINATION_TAB and latest.combination_info is not None:
            visit.combination.observe(latest.combination_info, records[-1].still.frame_seq)
            action = visit.combination.next()
            if not isinstance(action, ListDone):
                scroll = self._operation(belief, UiOperation.UNIT_DETAIL_STATE_SCROLL)
                if scroll is not None:
                    return UiAction(scroll, reverse=isinstance(action, ScrollUp))
        summaries = [
            reading
            for record in records
            if (reading := _detail(record)).mech_condition is not None
            and reading.pilot_condition is not None
        ]
        summary_read = bool(summaries)
        tabs = [
            record
            for record in records
            if (reading := _detail(record)).mech_parameters is not None
            and reading.pilot_parameters is not None
        ]
        tab_read = bool(tabs) and (
            _tab_complete([_detail(record) for record in tabs])
            or still.since - tabs[0].still.since >= self.TAB_WAIT
        )
        weapons_read = tab_read and visit.survey.finished
        abilities_read = visit.abilities.finished
        if screen is SUMMARY and summary_read and not visit.properties_read:
            slot = next(
                (
                    item.mech_property_slot
                    for item in reversed(summaries)
                    if item.mech_property_slot is not None
                ),
                None,
            )
            tap = None
            if slot:
                tap = self._operation(belief, UiOperation.UNIT_DETAIL_SUMMARY_MECH_PROPERTY)
            if tap is not None:
                return UiAction(tap)
            visit.properties = () if slot is False else None
            visit.properties_read = True
        tabs_read = weapons_read and abilities_read and visit.combination.finished
        complete = summary_read and visit.properties_read and tabs_read
        if complete:
            match self.search.first_move(belief.ui, screen_history(belief), OVERVIEW, way_back):
                case UiMove(operation):
                    return UiAction(operation)
                case Unreachable() | AlreadyAtGoal():
                    return Unreachable(OVERVIEW)
        if not weapons_read:
            tab_goal = DETAIL_TAB
        else:
            tab_goal = COMBINATION_TAB if abilities_read else ABILITY_TAB
        if screen is SUMMARY and summary_read:
            return self._detail_move(belief, tab_goal)
        if screen is not SUMMARY and tabs_read:
            return self._detail_move(belief, SUMMARY)
        if screen is not tab_goal and screen is not SUMMARY:
            return self._detail_move(belief, tab_goal)
        return Wait()

    def _detail_move(self, belief: Belief, goal: UiScreen) -> MapSyncAction:
        assert belief.ui is not None
        match self.search.first_move(belief.ui, screen_history(belief), goal, in_detail):
            case UiMove(operation):
                return UiAction(operation)
            case Unreachable() | AlreadyAtGoal():
                return Unreachable(goal)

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

    def _swipe(self, latest: MapReading, drag: tuple[int, int]) -> SwipeMap:
        swipe = swipe_map(latest, drag)
        self._last_drag = (swipe.end[0] - swipe.start[0], swipe.end[1] - swipe.start[1])
        self._places = {}
        if self._terrain is not None and self._units_done():
            self._terrain.swiped()
        return swipe


def _moved(cell: tuple[int, int], move: Move) -> tuple[int, int]:
    return cell[0] + move[0], cell[1] + move[1]


def _log_list(visit: _Visit, surveyed: SurveyedList | None) -> None:
    if surveyed is None:
        reason = visit.survey.failure or "the visit closed before the list end"
        log.warning("weapon skill list unread", extra={"anchor": visit.anchor, "reason": reason})
        return
    log.info(
        "weapon skill list",
        extra={
            "anchor": visit.anchor,
            "weapons": len(surveyed.weapons),
            "weapon_infos": sum(item.info is not None for item in surveyed.weapons),
            "mech_skills": len(surveyed.mech_skills),
            "pilot_skills": len(surveyed.pilot_skills),
        },
    )


def _log_abilities(visit: _Visit, surveyed: SurveyedAbilities | None) -> None:
    if surveyed is None:
        reason = visit.abilities.failure or "the visit closed before the list end"
        log.warning("ability list unread", extra={"anchor": visit.anchor, "reason": reason})
        return
    log.info(
        "ability list",
        extra={
            "anchor": visit.anchor,
            "mech_abilities": len(surveyed.mech_abilities),
            "pilot_abilities": len(surveyed.pilot_abilities),
            "optional_parts": len(surveyed.optional_parts),
        },
    )


def _log_combination(visit: _Visit, surveyed: SurveyedCombination | None) -> None:
    if surveyed is None:
        reason = visit.combination.failure or "the visit closed before the list end"
        log.warning("combination info unread", extra={"anchor": visit.anchor, "reason": reason})
        return
    log.info(
        "combination info",
        extra={
            "anchor": visit.anchor,
            "modifier_effects": surveyed.modifier_effects.state.value,
            "mech_tags": len(surveyed.mech_tags),
            "pilot_tags": len(surveyed.pilot_tags),
            "mech_series": len(surveyed.mech_series),
            "pilot_series": len(surveyed.pilot_series),
        },
    )


def _log_properties(visit: _Visit, rows: tuple[MechPropertyRow, ...] | None) -> None:
    if rows is None:
        log.warning("mech property list unread", extra={"anchor": visit.anchor})
        return
    log.info("mech property list", extra={"anchor": visit.anchor, "rows": len(rows)})


def _map_finished(judgment: MapJudgment) -> bool:
    if not judgment.complete():
        return False
    return all(
        unit.controllable is not None and (unit.controllable or _complete(unit.brief))
        for unit in judgment.units.values()
    )


def _complete(brief: UnitBrief | None) -> bool:
    return brief is not None and all(
        getattr(brief, item.name) is not None for item in fields(brief)
    )


def _tap_target(judgment: MapJudgment, latest: MapReading, shift: Move) -> tuple[int, int] | None:
    for unit in latest.units:
        if unit.cropped or unit.controllable is not False or unit.enemy_selected:
            continue
        unit_id = judgment.unit_cells.get((unit.pos[0] + shift[0], unit.pos[1] + shift[1]))
        if unit_id is not None and not _complete(judgment.units[unit_id].brief):
            return unit.pos
    return None


def _tab_complete(tabs: Sequence[UnitDetailReading]) -> bool:
    if all(reading.total_power is None for reading in tabs):
        return False
    blocks = (
        ("mech_parameters", MECH_PARAMETERS),
        ("pilot_parameters", PILOT_PARAMETERS),
    )
    for block, names in blocks:
        for name in names:
            kinds = {
                parameter.kind
                for reading in tabs
                if (parameter := getattr(getattr(reading, block), name)) is not None
            }
            if ParameterKind.TOTAL not in kinds and not RAISED_AND_BONUS <= kinds:
                return False
    return True


def _targets(judgment: MapJudgment, centre: MapCell) -> list[MapCell]:
    anchors = unit_anchors(judgment)
    unknown_briefs = [
        anchors[unit_id]
        for unit_id, unit in judgment.units.items()
        if unit.controllable is False and not _complete(unit.brief)
    ]
    unknown_control = [
        anchors[unit_id] for unit_id, unit in judgment.units.items() if unit.controllable is None
    ]
    columns, rows = judgment.columns, judgment.rows
    open_sides = [
        target
        for closed, target in (
            (columns.start_closed, (-1, centre[1])),
            (columns.end_closed, (columns.length, centre[1])),
            (rows.start_closed, (centre[0], -1)),
            (rows.end_closed, (centre[0], rows.length)),
        )
        if not closed
    ]
    uncertain = sorted(
        judgment.uncertain,
        key=lambda cell: abs(cell[0] - centre[0]) + abs(cell[1] - centre[1]),
    )
    return unknown_briefs + unknown_control + open_sides + uncertain


def _detail(sensed: Sensed) -> UnitDetailReading:
    assert sensed.detail is not None, "a visit keeps only senses with a unit detail reading"
    return sensed.detail
