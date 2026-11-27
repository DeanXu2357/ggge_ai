from __future__ import annotations

import logging

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields
from random import Random
from typing import ClassVar

from ggge_ai_2.belief.contract import (
    Belief,
    CellReading,
    MapReading,
    MechParameters,
    MechPropertyRow,
    NameTemplate,
    PanelIcon,
    ParameterKind,
    PilotParameters,
    ScreenPoint,
    Sensed,
    UnitDetailReading,
    UnitPanel,
    UnitReading,
    ViewCell,
    screen_history,
)
from ggge_ai_2.mapgeom.contract import (
    CellSeen,
    Faction,
    MapCell,
    MapGeometry,
    MapJudgment,
    NameMask,
    PilotState,
    Side,
    TapMark,
    UnitBrief,
    UnitId,
    UnitRole,
    View,
    ViewPhase,
    ViewUnit,
)
from ggge_ai_2.planner.ability_survey import AbilitySurvey, ScrollUp, SurveyedAbilities
from ggge_ai_2.planner.weapon_skill_survey import (
    ListDone,
    ListSurvey,
    Scroll,
    SurveyedList,
    TapCard,
)
from ggge_ai_2.uisearch.contract import Allowed, AlreadyAtGoal, UiMove, UiSearch, Unreachable
from ggge_ai_2.uisim.contract import (
    Operation,
    UiOperation,
    UiScreen,
    UiSim,
    UiUnitList,
)

log = logging.getLogger(__name__)

OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW
Move = tuple[int, int]

SUMMARY = UiScreen.UNIT_DETAIL_SUMMARY
# Every tab shows the same left column. The '武裝、技能' tab also holds the list.
DETAIL_TAB = UiScreen.UNIT_DETAIL_ACTION
WEAPON_INFO = UiScreen.WEAPON_INFO_IN_UNIT_DETAIL
ABILITY_TAB = UiScreen.UNIT_DETAIL_ABILITY
MECH_PROPERTY = UiScreen.MECH_PROPERTY_LIST_IN_UNIT_DETAIL
DETAIL_PAGES = frozenset(
    {
        SUMMARY,
        DETAIL_TAB,
        UiScreen.UNIT_DETAIL_STATE,
        ABILITY_TAB,
        WEAPON_INFO,
        MECH_PROPERTY,
    }
)
MECH_PARAMETERS = tuple(item.name for item in fields(MechParameters) if item.name != "level")
PILOT_PARAMETERS = tuple(item.name for item in fields(PilotParameters) if item.name != "level")
RAISED_AND_BONUS = frozenset({ParameterKind.RAISED_TOTAL, ParameterKind.BONUS})

ROLES = {
    PanelIcon.RED: UnitRole.ATTACK,
    PanelIcon.BLUE: UnitRole.ENDURANCE,
    PanelIcon.YELLOW: UnitRole.SUPPORT,
    PanelIcon.GRAY: UnitRole.NO_ROLE,
}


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


@dataclass(frozen=True)
class SwipeMap:
    start: ScreenPoint
    end: ScreenPoint
    duration: float


@dataclass(frozen=True)
class Wait:
    pass


@dataclass(frozen=True)
class SurveyDone:
    judgment: MapJudgment


MapSyncAction = UiAction | TapEnemy | TapEmpty | SwipeMap | Wait | SurveyDone | Unreachable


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
    # None when the list is unread.
    properties: tuple[MechPropertyRow, ...] | None = None
    properties_read: bool = False


@dataclass
class MapSyncPlanner:
    # These values are hypotheses. They apply only to the test phone R5CRC37JBYJ
    # (2340x1080). The cell size comes from frame rec20261014-639.
    CELL_PIXELS: ClassVar[int] = 125
    SWIPE_CENTRE: ClassVar[ScreenPoint] = (1170, 450)
    SWIPE_AREA: ClassVar[Area] = Area(150, 150, 2190, 720)
    # A slow start of a 1.0 s drag on a unit counted as a long press and opened the unit
    # detail (run 20261115-235349). A shorter drag lowers the chance.
    SWIPE_DURATION: ClassVar[float] = 0.5
    # The jitter moves a swipe back off the exact reverse of the last swipe. Then the
    # next swipe starts from a new view and does not repeat a view that joins nothing.
    SWIPE_JITTER: ClassVar[int] = 125
    # The tabs show a number with a bonus in turn as the total and as the bonus, about 3 s
    # each in recording 20261014 (#515 to #532). A glyph without a template keeps a number
    # unread, so the planner stops waiting after this time. This value is a hypothesis.
    TAB_WAIT: ClassVar[float] = 10.0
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
    # The tapped cell, the number of the tap, and the frame number when the tap was chosen.
    _pending_tap: tuple[ViewCell, int, int] | None = field(default=None, init=False)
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
    _mech_properties: dict[MapCell, tuple[MechPropertyRow, ...] | None] = field(
        default_factory=lambda: dict[MapCell, tuple[MechPropertyRow, ...] | None](), init=False
    )

    @property
    def abilities(self) -> Mapping[MapCell, SurveyedAbilities | None]:
        """The '能力、OP' list of each unit, by the anchor cell of the unit on the finished map.
        None when the list is unread."""
        return self._abilities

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
        judgment = self._judgment
        if judgment is None or not _map_finished(judgment):
            return False
        return not self._without_detail(judgment)

    def _without_detail(self, judgment: MapJudgment) -> dict[UnitId, MapCell]:
        anchors = _anchors(judgment)
        return {
            unit_id: anchors[unit_id]
            for unit_id, unit in judgment.units.items()
            if unit.controllable is False and anchors[unit_id] not in self._details
        }

    def _judge(self, belief: Belief) -> None:
        surveyed = len(self._views)
        for sensed in belief.history:
            seq = sensed.still.frame_seq
            if self._last_frame is not None and seq <= self._last_frame:
                continue
            self._last_frame = seq
            if self._visit is not None and sensed.detail is not None and seq > self._visit.start:
                self._visit.readings.append(sensed)
            mark = None if sensed.map is None else sensed.map.tap_mark
            if self._pending_tap is not None and seq > self._pending_tap[2]:
                cell, tap, _ = self._pending_tap
                self._pending_tap = None
                self._live_tap = tap if mark is not None and mark.cell == cell else None
            if sensed.screen is not OVERVIEW or sensed.map is None:
                self._live_tap = None
            if sensed.map is not None and seq > self.start:
                tap_id = None if mark is None else self._live_tap
                self._views.append(view_of(sensed, self.stage, tap_id))
        if len(self._views) == surveyed:
            return
        self._judgment = self.geometry.judge(self._views)

    def decide(self, belief: Belief) -> MapSyncAction:
        self._judge(belief)
        if self.finished():
            assert self._judgment is not None, "a finished survey has a judgment"
            return SurveyDone(self._judgment)
        if belief.ui is None:
            return Wait()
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
        match self.search.first_move(belief.ui, screen_history(belief), OVERVIEW, _way_back):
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
            if self._last_drag is None:
                return Wait()
            jitter = self.SWIPE_JITTER
            back = (
                -self._last_drag[0] + self.rng.randint(-jitter, jitter),
                -self._last_drag[1] + self.rng.randint(-jitter, jitter),
            )
            return self._swipe(latest, back)
        shift = _shift(judgment.current, latest.cells)
        if _map_finished(judgment):
            return self._detail_step(judgment, latest, shift, belief, current)
        target = _tap_target(judgment, latest, shift)
        if target is not None:
            return self._tap_unit(target)
        move = _move(judgment.current, _targets(judgment, _centre(judgment.current)))
        if move is None:
            return Wait()
        return self._travel(latest, move, current.still.frame_seq)

    def _tap_unit(self, target: ViewCell) -> TapEnemy:
        # A tap on a unit removes the tap mark.
        self._pending_tap, self._live_tap = None, None
        return TapEnemy(target)

    def _travel(self, latest: MapReading, move: Move, frame_seq: int) -> TapEmpty | SwipeMap:
        # The views of an empty area hold no units to join by. A tap mark that stays in view
        # across the swipe joins the next view to this one.
        mark = self._views[-1].tap_mark
        mark_stays = mark is not None and _readable(
            latest, (mark.cell[0] - move[0], mark.cell[1] - move[1])
        )
        if not mark_stays and not self._tapped_before_swipe:
            cell = _mark_cell(latest, move)
            if cell is not None:
                self._taps += 1
                self._pending_tap = (cell, self._taps, frame_seq)
                self._tapped_before_swipe = True
                return TapEmpty(cell)
        self._tapped_before_swipe = False
        drag = (-move[0] * self.CELL_PIXELS, -move[1] * self.CELL_PIXELS)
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
        visible: list[tuple[UnitReading, MapCell]] = []
        for unit in latest.units:
            unit_id = judgment.unit_cells.get((unit.pos[0] + shift[0], unit.pos[1] + shift[1]))
            if unit_id is None or unit_id not in missing:
                continue
            if not unit.cropped and unit.controllable is False:
                visible.append((unit, missing[unit_id]))
        for unit, anchor in visible:
            # The panel and the lock show in the same frame, so the panel is the panel of
            # this unit.
            if unit.enemy_selected and latest.enemy_panel is not None:
                press = UiOperation.OVERVIEW_ENEMY_PANEL_TAP
            elif unit.selected and latest.panel is not None:
                press = UiOperation.OVERVIEW_ALLY_PANEL_TAP
            else:
                continue
            match self.search.first_move(
                belief.ui, screen_history(belief), SUMMARY, _open_detail(press)
            ):
                case UiMove(operation):
                    deadline = current.still.until + operation.deadline
                    self._visit = _Visit(anchor, current.still.frame_seq, deadline)
                    return UiAction(operation)
                case Unreachable() | AlreadyAtGoal():
                    return Unreachable(SUMMARY)
        if visible:
            return self._tap_unit(visible[0][0].pos)
        centre = _centre(judgment.current)
        targets = sorted(
            missing.values(),
            key=lambda cell: (abs(cell[0] - centre[0]) + abs(cell[1] - centre[1]), cell),
        )
        move = _move(judgment.current, targets)
        if move is None:
            return Wait()
        return self._travel(latest, move, current.still.frame_seq)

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
        complete = summary_read and visit.properties_read and weapons_read and abilities_read
        if complete:
            match self.search.first_move(belief.ui, screen_history(belief), OVERVIEW, _way_back):
                case UiMove(operation):
                    return UiAction(operation)
                case Unreachable() | AlreadyAtGoal():
                    return Unreachable(OVERVIEW)
        tab_goal = ABILITY_TAB if weapons_read else DETAIL_TAB
        if screen is SUMMARY and summary_read:
            return self._detail_move(belief, tab_goal)
        if screen is not SUMMARY and weapons_read and abilities_read:
            return self._detail_move(belief, SUMMARY)
        if screen is not tab_goal and screen is not SUMMARY:
            return self._detail_move(belief, tab_goal)
        return Wait()

    def _detail_move(self, belief: Belief, goal: UiScreen) -> MapSyncAction:
        assert belief.ui is not None
        match self.search.first_move(belief.ui, screen_history(belief), goal, _in_detail):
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
        area = self.SWIPE_AREA
        # A swipe that starts on a unit opens the unit detail as a long press
        # (run 20261115-235349), so the swipe starts on the empty cell nearest the centre.
        starts = [
            place.center
            for cell, place in latest.places.items()
            if latest.cells.get(cell) is CellReading.EMPTY
            and area.left <= place.center[0] <= area.right
            and area.top <= place.center[1] <= area.bottom
        ]
        centre_x, centre_y = self.SWIPE_CENTRE
        start_x, start_y = min(
            starts,
            key=lambda point: (point[0] - centre_x) ** 2 + (point[1] - centre_y) ** 2,
            default=self.SWIPE_CENTRE,
        )
        end = (
            min(max(start_x + drag[0], area.left), area.right),
            min(max(start_y + drag[1], area.top), area.bottom),
        )
        self._last_drag = (end[0] - start_x, end[1] - start_y)
        return SwipeMap((start_x, start_y), end, self.SWIPE_DURATION)


# '待機' also leads to the overview, but it ends the action of the unit.
# Warning: the button '待機' is also named '__wait'. Only the wait that the uisim adds has no
# gesture.
def _way_back(operation: Operation) -> bool:
    return operation.gesture is None or operation.name.endswith(("__back", "__close"))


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


def _log_properties(visit: _Visit, rows: tuple[MechPropertyRow, ...] | None) -> None:
    if rows is None:
        log.warning("mech property list unread", extra={"anchor": visit.anchor})
        return
    log.info("mech property list", extra={"anchor": visit.anchor, "rows": len(rows)})


def _in_detail(operation: Operation) -> bool:
    return (
        operation.precondition.screen in DETAIL_PAGES
        and bool(operation.outcomes)
        and all(outcome.then.screen in DETAIL_PAGES for outcome in operation.outcomes)
    )


def _open_detail(press: UiOperation) -> Allowed:
    return lambda operation: operation.name == press or _in_detail(operation)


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


def _shift(current: frozenset[MapCell], view_cells: Iterable[tuple[int, int]]) -> Move:
    cells = list(view_cells)
    return (
        min(x for x, _ in current) - min(x for x, _ in cells),
        min(y for _, y in current) - min(y for _, y in cells),
    )


def _tap_target(judgment: MapJudgment, latest: MapReading, shift: Move) -> tuple[int, int] | None:
    for unit in latest.units:
        if unit.cropped or unit.controllable is not False or unit.enemy_selected:
            continue
        unit_id = judgment.unit_cells.get((unit.pos[0] + shift[0], unit.pos[1] + shift[1]))
        if unit_id is not None and not _complete(judgment.units[unit_id].brief):
            return unit.pos
    return None


def _readable(reading: MapReading, cell: tuple[int, int]) -> bool:
    return reading.cells.get(cell, CellReading.UNREADABLE) is not CellReading.UNREADABLE


def _mark_cell(latest: MapReading, move: Move) -> tuple[int, int] | None:
    """Return the empty cell to tap so that its mark stays readable after the move, nearest
    to the middle of the view after the move, or None."""
    readable = [cell for cell in latest.cells if _readable(latest, cell)]
    if not readable:
        return None
    middle_x = (min(x for x, _ in readable) + max(x for x, _ in readable)) / 2
    middle_y = (min(y for _, y in readable) + max(y for _, y in readable)) / 2
    candidates = [
        cell
        for cell, seen in latest.cells.items()
        if seen is CellReading.EMPTY and _readable(latest, (cell[0] - move[0], cell[1] - move[1]))
    ]
    return min(
        candidates,
        key=lambda cell: (
            abs(cell[0] - move[0] - middle_x) + abs(cell[1] - move[1] - middle_y),
            cell,
        ),
        default=None,
    )


def _centre(current: frozenset[MapCell]) -> MapCell:
    left, right = min(x for x, _ in current), max(x for x, _ in current)
    top, bottom = min(y for _, y in current), max(y for _, y in current)
    return ((left + right) // 2, (top + bottom) // 2)


def _move(current: frozenset[MapCell], targets: Sequence[MapCell]) -> Move | None:
    left, right = min(x for x, _ in current), max(x for x, _ in current)
    top, bottom = min(y for _, y in current), max(y for _, y in current)
    centre = _centre(current)
    reach = (max(1, (right - left) // 2), max(1, (bottom - top) // 2))
    for target in targets:
        move = (
            max(-reach[0], min(reach[0], target[0] - centre[0])),
            max(-reach[1], min(reach[1], target[1] - centre[1])),
        )
        if move != (0, 0):
            return move
    return None


def _anchors(judgment: MapJudgment) -> dict[UnitId, MapCell]:
    anchors: dict[UnitId, MapCell] = {}
    for cell, unit_id in judgment.unit_cells.items():
        anchors[unit_id] = min(anchors.get(unit_id, cell), cell)
    return anchors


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
    anchors = _anchors(judgment)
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


def _map(sensed: Sensed) -> MapReading:
    assert sensed.map is not None, "the survey keeps only senses with a map"
    return sensed.map


def _detail(sensed: Sensed) -> UnitDetailReading:
    assert sensed.detail is not None, "a visit keeps only senses with a unit detail reading"
    return sensed.detail


def view_of(record: Sensed, stage: str, tap: int | None = None) -> View:
    """Return the view of the record. 'tap' is the number of the tap that put the mark of
    the reading, or None when the mark is not from a numbered tap."""
    reading = _map(record)
    units: list[ViewUnit] = []
    # mapgeom joins whole units only. A cut unit shows whole in a view from another place.
    for unit in (unit for unit in reading.units if not unit.cropped):
        faction, panel = None, None
        if unit.enemy_selected:
            faction, panel = Faction.ENEMY, reading.enemy_panel
        elif unit.selected:
            panel = reading.panel
        units.append(
            ViewUnit(
                unit.pos,
                unit.size,
                unit.controllable,
                faction,
                None if panel is None else _brief(panel),
            )
        )
    return View(
        stage=stage,
        turn=record.turn,
        phase=None if record.phase is None else ViewPhase(record.phase.value),
        cells={cell: CellSeen(seen.value) for cell, seen in reading.cells.items()},
        borders=frozenset(Side(edge.value) for edge in reading.borders),
        units=tuple(units),
        tap_mark=None
        if tap is None or reading.tap_mark is None
        else TapMark(reading.tap_mark.cell, tap),
    )


def _brief(panel: UnitPanel) -> UnitBrief:
    mech, pilot = panel.mech, panel.pilot
    return UnitBrief(
        mech_role=_role(mech.icon),
        mech_name=_name(mech.name),
        hp=mech.hp,
        en=mech.en,
        pilot_role=_role(pilot.icon),
        pilot_name=_name(pilot.name),
        mp=pilot.mp,
        mp_max=pilot.mp_max,
        state=None if pilot.state is None else PilotState(pilot.state.value),
    )


def _role(icon: PanelIcon | None) -> UnitRole | None:
    return None if icon is None else ROLES[icon]


def _name(template: NameTemplate | None) -> NameMask | None:
    return None if template is None else NameMask(template.mask)
