from __future__ import annotations

import logging
import math
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields
from enum import StrEnum
from random import Random
from typing import ClassVar, Literal, Protocol

from ggge_ai_2.belief.contract import Belief, Edge, MapReading, MechPropertyRow, Sensed
from ggge_ai_2.belief.contract import Terrain, UnitDetailReading, UnitPanel, UnitReading
from ggge_ai_2.belief.contract import screen_history
from ggge_ai_2.belief.decisions import (
    DecisionHistory,
    DecisionIntent,
    DecisionLog,
    DecisionRecord,
    MoveCameraIntent,
    TapAllyIntent,
    TapEmptyIntent,
    TapEnemyIntent,
)
from ggge_ai_2.cells import ScreenCell, WorldCell, WorldPoint, to_screen, to_world, to_world_point
from ggge_ai_2.mapgeom.contract import CellContent, Conflict, MapGeometry, MapJudgment, MapUnit
from ggge_ai_2.mapgeom.contract import Side, UnitBrief, UnitId, View, ViewMark
from ggge_ai_2.planner.ability_survey import SurveyedAbilities
from ggge_ai_2.planner.combination_survey import SurveyedCombination
from ggge_ai_2.planner.map_assembly import MapAssembler, MapAssembly, offending_frames
from ggge_ai_2.planner.map_moves import DETAIL_PAGES, MENU, OVERVIEW, SUMMARY
from ggge_ai_2.planner.map_moves import CameraRoom, MoveCamera, TapAlly, TapEmpty
from ggge_ai_2.planner.map_moves import TapEnemy, UiAction, Wait
from ggge_ai_2.planner.map_moves import in_detail
from ggge_ai_2.planner.map_moves import open_detail
from ggge_ai_2.planner.map_moves import unit_anchors, view_centre
from ggge_ai_2.planner.map_moves import way_back
from ggge_ai_2.planner.map_view import view_of
from ggge_ai_2.planner.screen_places import Move, after_move, cell_for_mark, in_frame, length
from ggge_ai_2.planner.screen_places import mark_can_hide, mark_stays_visible, move_toward
from ggge_ai_2.planner.screen_places import moves_onto, unit_places
from ggge_ai_2.planner.terrain_survey import TerrainSurvey, unit_frames
from ggge_ai_2.planner.unit_gaps import Gap, Part
from ggge_ai_2.planner.unit_survey import GoToScreens, PageAction, UnitSurvey, WaitIntent
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList
from ggge_ai_2.uisearch.contract import Allowed, UiPath, UiSearch, Unreachable
from ggge_ai_2.uisim.contract import Operation, UiOperation, UiScreen, UiSim, UiUnitList

log = logging.getLogger(__name__)

_SIDE_TO_EDGE = {
    Side.TOP: Edge.TOP,
    Side.BOTTOM: Edge.BOTTOM,
    Side.LEFT: Edge.LEFT,
    Side.RIGHT: Edge.RIGHT,
}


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
    def details(self) -> Mapping[WorldCell, tuple[UnitDetailReading, ...]]: ...
    @property
    def terrain_boxes(self) -> Mapping[WorldCell, frozenset[Terrain]]: ...
    @property
    def unit_terrain(self) -> Mapping[WorldCell, Terrain]: ...
    @property
    def terrain_unread(self) -> Mapping[WorldCell, str]: ...
    @property
    def lists(self) -> Mapping[WorldCell, SurveyedList | None]: ...
    @property
    def abilities(self) -> Mapping[WorldCell, SurveyedAbilities | None]: ...
    @property
    def combinations(self) -> Mapping[WorldCell, SurveyedCombination | None]: ...
    @property
    def gaps(self) -> Mapping[WorldCell, tuple[Gap, ...]]: ...
    @property
    def panels(self) -> Mapping[WorldCell, UnitPanel | None]: ...
    @property
    def mech_properties(self) -> Mapping[WorldCell, tuple[MechPropertyRow, ...] | None]: ...
    @property
    def visits(self) -> Mapping[WorldCell, int]:
        """The number of finished visits of each visited unit. A new visit can change the
        parts of the unit."""
        ...
    @property
    def last_excluded_frames(self) -> frozenset[int]:
        """The frame sequence numbers excluded during the most recent decide() call."""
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
        decisions: DecisionHistory | None = None,
        /,
    ) -> MapSync: ...


@dataclass(frozen=True)
class _Tap:
    """A tap on a cell during harvest that can leave the mark."""

    screen_cell: ScreenCell
    number: int
    frame_seq: int
    world_cell: WorldCell | None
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


@dataclass(frozen=True)
class _PendingMove:
    move: Move
    target: WorldCell | None = None
    count_approach: bool = False


@dataclass(frozen=True)
class _SentMove:
    target: WorldCell
    place: WorldPoint
    counted: bool
    frame_seq: int


@dataclass
class _ConflictProbe:
    side: Side
    moves_tried: int = 0
    tried_dirs: set[Move] = field(default_factory=lambda: set[Move]())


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
    SAME_PLACE: ClassVar[float] = 0.5
    MAX_UNIT_STALLS: ClassVar[int] = 2
    MAX_UNIT_MOVES: ClassVar[int] = 4
    VERIFY_CONFIRM: ClassVar[int] = 2
    MAX_VERIFY_MOVES: ClassVar[int] = 3

    stage: str
    # The survey reads only the senses after this frame.
    start: int
    geometry: MapGeometry
    uisim: UiSim
    search: UiSearch
    rng: Random
    camera_room: CameraRoom
    decisions: DecisionHistory | None = None
    _local_decisions: DecisionLog = field(default_factory=DecisionLog, init=False)
    _assembler: MapAssembler = field(init=False)
    _assembly: MapAssembly | None = field(default=None, init=False)
    _last_excluded_frames: frozenset[int] = field(default=frozenset(), init=False)
    _conflict_probe: _ConflictProbe | None = field(default=None, init=False)
    _judgment: MapJudgment | None = field(default=None, init=False)
    # The world cell of the screen cell (0, 0) in the last map reading, or None when mapgeom does
    # not know it.
    _origin: WorldCell | None = field(default=None, init=False)
    _last_frame: int | None = field(default=None, init=False)
    _last_move: tuple[float, float] | None = field(default=None, init=False)
    _live_tap_active: bool = field(default=False, init=False)
    # Harvest-only tap tracking.
    _harvest_taps: int = field(default=0, init=False)
    _harvest_pending_tap: _Tap | None = field(default=None, init=False)
    _harvest_live_tap: int | None = field(default=None, init=False)
    # The move of the swipe that the last tap put the mark for, and the cell that the move
    # approaches.
    _mark_move: _PendingMove | None = field(default=None, init=False)
    _last_harvest_move: _SentMove | None = field(default=None, init=False)
    _unit_stalls: Counter[WorldCell] = field(
        default_factory=lambda: Counter[WorldCell](), init=False
    )
    _progress: tuple[object, ...] | None = field(default=None, init=False)
    _stalled: int = field(default=0, init=False)
    # The places of the units tapped since the last new data or the last camera move.
    _tapped_here: set[ScreenCell] = field(default_factory=set[ScreenCell], init=False)
    _units: dict[WorldCell, UnitSurvey] = field(
        default_factory=dict[WorldCell, UnitSurvey], init=False
    )
    _active: _ActiveUnit | None = field(default=None, init=False)
    # The harvest fixes the map: it joins no more views and only finds the camera of each sense
    # on the map. The fields below are in use only after the exploration.
    _terrain: TerrainSurvey | None = field(default=None, init=False)
    # The world cell of the live tap mark during harvest.
    _marked: WorldCell | None = field(default=None, init=False)
    # True when the last camera move can have put the live mark where a frame does not show it.
    _mark_hidden: bool = field(default=False, init=False)
    # The units that the harvest gave up, by the anchor, with the reason.
    _unreachable: dict[WorldCell, str] = field(default_factory=dict[WorldCell, str], init=False)
    # The places on the screen that the moves toward each unit target asked for since the last tap
    # on the unit. A camera that did not bring it to a place does not do so on the next try either.
    _asked: dict[WorldCell, set[ScreenCell]] = field(
        default_factory=dict[WorldCell, set[ScreenCell]], init=False
    )

    def __post_init__(self) -> None:
        self._assembler = MapAssembler(self.start, self.stage, self.geometry)

    @property
    def judgment(self) -> MapJudgment | None:
        return self._judgment

    @property
    def origin(self) -> WorldCell | None:
        return self._origin

    @property
    def origins(self) -> Mapping[int, WorldCell]:
        return {} if self._assembly is None else self._assembly.frame_origins

    @property
    def views(self) -> tuple[View, ...]:
        return () if self._assembly is None else self._assembly.views

    @property
    def last_excluded_frames(self) -> frozenset[int]:
        return self._last_excluded_frames

    @property
    def phase(self) -> MapSyncPhase:
        if self._terrain is not None:
            return MapSyncPhase.HARVEST
        if self._judgment is not None and self._judgment.complete():
            return MapSyncPhase.CONFIRM_UNITS
        return MapSyncPhase.EXPLORE

    @property
    def terrain_boxes(self) -> Mapping[WorldCell, frozenset[Terrain]]:
        return {} if self._terrain is None else self._terrain.boxes

    @property
    def terrain_unread(self) -> Mapping[WorldCell, str]:
        return {} if self._terrain is None else self._terrain.unread

    @property
    def unit_terrain(self) -> Mapping[WorldCell, Terrain]:
        return unit_frames(self.details)

    @property
    def details(self) -> Mapping[WorldCell, tuple[UnitDetailReading, ...]]:
        return {anchor: pages for anchor, unit in self._units.items() if (pages := unit.details())}

    @property
    def lists(self) -> Mapping[WorldCell, SurveyedList | None]:
        return self._visited(UnitSurvey.surveyed_list)

    @property
    def abilities(self) -> Mapping[WorldCell, SurveyedAbilities | None]:
        return self._visited(UnitSurvey.surveyed_abilities)

    @property
    def combinations(self) -> Mapping[WorldCell, SurveyedCombination | None]:
        return self._visited(UnitSurvey.surveyed_combination)

    @property
    def mech_properties(self) -> Mapping[WorldCell, tuple[MechPropertyRow, ...] | None]:
        return self._visited(UnitSurvey.surveyed_properties)

    @property
    def visits(self) -> Mapping[WorldCell, int]:
        return self._visited(lambda unit: 1 + unit.revisits)

    @property
    def panels(self) -> Mapping[WorldCell, UnitPanel | None]:
        return {
            anchor: unit.panel
            for anchor, unit in self._units.items()
            if unit.controllable and (unit.visited or unit.panel is not None)
        }

    @property
    def gaps(self) -> Mapping[WorldCell, tuple[Gap, ...]]:
        if self._terrain is None:
            return {}
        judgment = self._terrain.judgment
        anchors = unit_anchors(judgment)

        def unopened(anchor: WorldCell) -> tuple[Gap, ...]:
            reason = self._unreachable.get(anchor, "the unit detail did not open")
            return (Gap(Part.SUMMARY, "unit_detail", reason, None),)

        return {
            anchors[unit_id]: unopened(anchors[unit_id])
            if (unit := self._units.get(anchors[unit_id])) is None
            else unit.gaps()
            for unit_id in judgment.units
        }

    def _visited[T](self, read: Callable[[UnitSurvey], T]) -> dict[WorldCell, T]:
        return {anchor: read(unit) for anchor, unit in self._units.items() if unit.visited}

    def _decision_records(self) -> tuple[DecisionRecord, ...]:
        if self.decisions is not None:
            return self.decisions.records
        return self._local_decisions.records

    def _record_local(self, frame_seq: int | None, action: MapSyncAction) -> None:
        if self.decisions is not None or frame_seq is None:
            return
        intent = _intent_of(action)
        self._local_decisions.record(
            DecisionRecord(
                frame_seq=frame_seq,
                step=type(action).__name__,
                intent=intent,
                excluded_frames=self._last_excluded_frames,
            )
        )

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
        self._last_excluded_frames = frozenset()
        current = belief.history[-1] if belief.history else None
        current_seq = None if current is None else current.still.frame_seq
        action = self._decide_inner(belief, current)
        self._record_local(current_seq, action)
        return action

    def _decide_inner(self, belief: Belief, current: Sensed | None) -> MapSyncAction:
        last_map: MapReading | None = None
        last_map_seq: int | None = None
        for sensed in belief.history:
            seq, reading = sensed.still.frame_seq, sensed.map
            if self._last_frame is not None and seq <= self._last_frame:
                continue
            self._last_frame = seq
            if self._active is not None:
                self._active.survey.observe(sensed)
            if self._terrain is not None:
                self._origin = self._find_place(sensed, self._terrain)
                continue
            if reading is not None and reading.cells and seq > self.start:
                last_map = reading
                last_map_seq = seq

        judgment = self._judgment
        assembly = self._assembly
        conflict_action: MapSyncAction | None = None
        if self._terrain is None and last_map is not None:
            records = self._decision_records()
            assembly = self._assembler.assemble(
                belief.history, records, extra_excluded=self._last_excluded_frames
            )
            if (
                current is not None
                and current.map is not None
                and current.map.cells
                and current.still.frame_seq > self.start
                and belief.ui is not None
                and belief.ui.screen is OVERVIEW
                and belief.ui.unit_list is not UiUnitList.OPEN
            ):
                assembly, conflict_action = self._handle_conflicts(
                    assembly, belief, current, records
                )
            self._assembly = assembly
            self._live_tap_active = assembly.live_tap_active
            judgment = None if assembly.main_group is None else assembly.main_group.judgment
            self._origin = (
                None if last_map_seq is None else assembly.frame_origins.get(last_map_seq)
            )
            if (
                judgment is not None
                and conflict_action is None
                and judgment.complete()
                and all(
                    content is not CellContent.OCCUPIED or cell in judgment.unit_cells
                    for cell, content in judgment.cells.items()
                )
                and all(self._known(unit) for unit in judgment.units.values())
            ):
                seen: dict[WorldCell, set[frozenset[Terrain]]] = {}
                for seq, (cell, terrains) in assembly.terrain_boxes.items():
                    if (start := assembly.frame_origins.get(seq)) is not None:
                        seen.setdefault(to_world(start, cell), set()).add(terrains)
                # A cell with two different boxes is left out, so that the harvest taps it.
                boxes = {cell: next(iter(both)) for cell, both in seen.items() if len(both) == 1}
                self._terrain = TerrainSurvey(judgment, boxes)
                if (
                    self._origin is not None
                    and assembly.live_tap_active
                    and last_map.tap_mark is not None
                ):
                    self._harvest_taps = 1
                    self._harvest_live_tap = 1
                    self._marked = to_world(self._origin, last_map.tap_mark.cell)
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
        if (
            current is None
            or current.map is None
            or not current.map.cells
            or current.still.frame_seq <= self.start
            or judgment is None
        ):
            return Wait()
        if conflict_action is not None:
            return conflict_action
        reading, origin, frame_seq = current.map, self._origin, current.still.frame_seq
        if origin is None:
            if self._last_move is None and self._terrain is None:
                return Wait()
            (x, y), jitter = self._last_move or (0, 0), self.MOVE_JITTER
            back = (-x + self.rng.uniform(-jitter, jitter), -y + self.rng.uniform(-jitter, jitter))
            return self._move(reading, back)
        if self._terrain is not None:
            return self._harvest_step(judgment, reading, origin, belief, current)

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
        candidate: ScreenCell | None = None
        for unit in sorted(reading.units, key=lambda u: (u.pos[1], u.pos[0])):
            # A tap on a locked unit does not show its panel again.
            if unit.cropped or unit.controllable is True or unit.selected or unit.enemy_selected:
                continue
            if unit.pos not in unit_places(reading, unit.size):
                continue
            cell = to_world(origin, unit.pos)
            if judgment.cells.get(cell) is CellContent.EMPTY:
                continue
            # In a stall, a unit gets one tap at each camera place. A unit that no earlier frame
            # let the planner tap still gets its tap, and a tap that gave no new data does not
            # repeat until the camera moves.
            if stalled and unit.pos in self._tapped_here:
                continue
            unit_id = judgment.unit_cells.get(cell)
            judged = None if unit_id is None else judgment.units[unit_id]
            if judged is None or (
                judged.controllable is not True and not self._complete(judged.brief)
            ):
                candidate = unit.pos
                self._tapped_here.add(unit.pos)
                break
        action: MapSyncAction
        if candidate is not None:
            self._mark_move = None
            action = TapEnemy(candidate)
        elif self._mark_move is not None:
            pending_move, self._mark_move = self._mark_move, None
            action = self._move(reading, pending_move.move)
        else:
            shown = frozenset(to_world(origin, cell) for cell in reading.cells)
            move = None if stalled else self.exploration_move(judgment, shown)
            if move is None:
                # The move out of a stall takes the whole limit, to a random side that the
                # exploration has not finished.
                left, top, right, bottom = self._box(shown)
                reach_x, reach_y = self._reach(shown)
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
            action = self._travel(reading, origin, move, frame_seq)
        if not isinstance(action, Wait):
            self._stalled += 1
        return action

    def _handle_conflicts(
        self,
        assembly: MapAssembly,
        belief: Belief,
        current: Sensed,
        records: Sequence[DecisionRecord],
    ) -> tuple[MapAssembly, MapSyncAction | None]:
        assert current.map is not None
        reading, frame_seq = current.map, current.still.frame_seq
        for _ in range(len(assembly.result.groups) + 1):
            conflict = _active_conflict(assembly, frame_seq)
            if conflict is None:
                if self._conflict_probe is not None:
                    self._conflict_probe = None
                    self._mark_move = None
                return assembly, None
            places_a = _distinct_places(assembly, conflict.group_a, conflict.frames_a)
            places_b = _distinct_places(assembly, conflict.group_b, conflict.frames_b)
            loser: Literal["a", "b"] | None = None
            if len(places_b) >= self.VERIFY_CONFIRM and len(places_b) > len(places_a):
                loser = "a"
            elif len(places_a) >= self.VERIFY_CONFIRM and len(places_a) > len(places_b):
                loser = "b"
            elif (
                self._conflict_probe is not None
                and self._conflict_probe.moves_tried >= self.MAX_VERIFY_MOVES
            ):
                loser = "b" if len(conflict.frames_b) <= len(conflict.frames_a) else "a"
            if loser is not None:
                dropped = offending_frames(conflict, loser, assembly, belief.history)
                self._last_excluded_frames = self._last_excluded_frames | dropped
                self._conflict_probe = None
                self._mark_move = None
                assembly = self._assembler.assemble(
                    belief.history, records, extra_excluded=self._last_excluded_frames
                )
                continue
            if self._conflict_probe is None or self._conflict_probe.side is not conflict.side:
                self._conflict_probe = _ConflictProbe(conflict.side)
                self._mark_move = None
            if self._mark_move is not None:
                pending_move, self._mark_move = self._mark_move, None
                self._live_tap_active = assembly.live_tap_active
                action = self._move(reading, pending_move.move)
                self._conflict_probe.moves_tried += 1
                self._conflict_probe.tried_dirs.add(pending_move.move)
                return assembly, action
            move = self._pick_verify_move(conflict.side, reading, self._conflict_probe)
            if move is None:
                loser = "b" if len(conflict.frames_b) <= len(conflict.frames_a) else "a"
                dropped = offending_frames(conflict, loser, assembly, belief.history)
                self._last_excluded_frames = self._last_excluded_frames | dropped
                self._conflict_probe = None
                self._mark_move = None
                assembly = self._assembler.assemble(
                    belief.history, records, extra_excluded=self._last_excluded_frames
                )
                continue
            cur_group = conflict.group_b if frame_seq in assembly.group_frame_origins[conflict.group_b] else conflict.group_a
            cur_origin = assembly.group_frame_origins[cur_group][frame_seq]
            self._live_tap_active = assembly.live_tap_active
            action = self._travel(reading, cur_origin, move, frame_seq)
            if not isinstance(action, TapEmpty):
                self._conflict_probe.moves_tried += 1
                self._conflict_probe.tried_dirs.add(move)
            return assembly, action
        return assembly, None

    def _pick_verify_move(
        self, side: Side, reading: MapReading, probe: _ConflictProbe
    ) -> Move | None:
        if side is Side.BOTTOM:
            candidates: tuple[Move, ...] = ((0, 1), (0, 2), (2, 0), (-2, 0), (0, -1))
        elif side is Side.TOP:
            candidates = ((0, -1), (0, -2), (2, 0), (-2, 0), (0, 1))
        elif side is Side.RIGHT:
            candidates = ((1, 0), (2, 0), (0, 2), (0, -2), (-1, 0))
        else:
            candidates = ((-1, 0), (-2, 0), (0, 2), (0, -2), (1, 0))
        room = self.camera_room(reading)
        for move in candidates:
            if move in probe.tried_dirs:
                continue
            if _within_room(room, move):
                return move
        return None

    def _pending_units(self, judgment: MapJudgment) -> dict[UnitId, tuple[WorldCell, bool]]:
        anchors = unit_anchors(judgment)
        pending: dict[UnitId, tuple[WorldCell, bool]] = {}
        for unit_id, unit in judgment.units.items():
            if unit.controllable is None or anchors[unit_id] in self._unreachable:
                continue
            survey = self._units.get(anchors[unit_id])
            if survey is None or not survey.visited or survey.needs_revisit(self.MAX_REVISITS):
                pending[unit_id] = (anchors[unit_id], unit.controllable)
        return pending

    def _start_active(
        self, anchor: WorldCell, controllable: bool, current: Sensed, deadline: float
    ) -> None:
        self._last_harvest_move = None
        survey = self._units.setdefault(anchor, UnitSurvey(anchor, controllable))
        survey.begin_visit(current.still.frame_seq)
        self._active = _ActiveUnit(survey, current.still.frame_seq, current.still.until + deadline)

    def _find_place(self, sensed: Sensed, terrain: TerrainSurvey) -> WorldCell | None:
        """Find the origin of the sense on the finished map, and read its tap mark."""
        reading, seq, tap = sensed.map, sensed.still.frame_seq, self._harvest_pending_tap
        if tap is not None and seq > tap.frame_seq:
            self._harvest_pending_tap = None
        else:
            tap = None

        def fail(reason: str) -> None:
            if tap is not None and tap.for_terrain and tap.world_cell is not None:
                terrain.fail(tap.world_cell, reason, tap.screen_cell, seq)

        if sensed.screen is not OVERVIEW or reading is None or not reading.cells:
            fail("the tap left the overview")
            self._harvest_live_tap, self._marked = None, None
            self._last_harvest_move = None
            return None
        mark = reading.tap_mark
        number, marked = (
            (self._harvest_live_tap, self._marked) if tap is None else (tap.number, tap.world_cell)
        )
        if mark is None:
            number, marked = None, None
        view_mark = (
            None if marked is None or number is None or mark is None else ViewMark(mark.cell, True)
        )
        view = view_of(sensed, self.stage, view_mark)
        origin = self.geometry.locate(terrain.judgment, view, marked)
        if tap is not None:
            on_cell = (
                mark is not None
                and origin is not None
                and tap.world_cell is not None
                and to_world(origin, mark.cell) == tap.world_cell
            )
            self._harvest_live_tap = tap.number if on_cell else None
            self._marked = tap.world_cell if on_cell else None
            if mark is None or not on_cell or tap.world_cell is None:
                fail("no mark on the cell")
            elif not mark.terrain:
                fail("no terrain box")
            else:
                terrain.record(tap.world_cell, frozenset(mark.terrain))
        elif mark is None and not self._mark_hidden:
            self._harvest_live_tap, self._marked = None, None
        if mark is not None or tap is not None:
            self._mark_hidden = False
        return origin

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

    def _tap_empty(
        self, cell: ScreenCell, origin: WorldCell, frame_seq: int, for_terrain: bool
    ) -> TapEmpty:
        if self._terrain is not None:
            self._harvest_taps += 1
            world_cell = to_world(origin, cell)
            self._harvest_pending_tap = _Tap(
                cell, self._harvest_taps, frame_seq, world_cell, for_terrain
            )
        return TapEmpty(cell)

    def _travel(
        self,
        reading: MapReading,
        origin: WorldCell,
        move: Move,
        frame_seq: int,
        target: WorldCell | None = None,
        count_approach: bool = False,
    ) -> TapEmpty | MoveCamera | Wait:
        # The views of an empty area hold no units to join by. A tap mark that stays in view
        # across the swipe joins the next view to this one.
        pending = _PendingMove(move, target, count_approach)
        has_live = self._harvest_live_tap is not None if self._terrain is not None else self._live_tap_active
        mark = reading.tap_mark if has_live else None
        if mark is None or not mark_stays_visible(reading, mark.cell, move):
            cell = cell_for_mark(reading, move)
            if cell is not None:
                self._mark_move = pending
                return self._tap_empty(cell, origin, frame_seq, False)
        return self._approach(reading, origin, frame_seq, pending)

    def _approach(
        self, reading: MapReading, origin: WorldCell, frame_seq: int, pending: _PendingMove
    ) -> MoveCamera | Wait:
        if pending.count_approach and pending.target is not None and self._terrain is not None:
            self._terrain.approached(pending.target)
        action = self._move(reading, pending.move)
        if (
            isinstance(action, MoveCamera)
            and pending.target is not None
            and self._terrain is not None
        ):
            self._last_harvest_move = _SentMove(
                pending.target,
                to_world_point(origin, reading.camera.centre),
                pending.count_approach,
                frame_seq,
            )
        return action

    def _harvest_step(
        self,
        judgment: MapJudgment,
        reading: MapReading,
        origin: WorldCell,
        belief: Belief,
        current: Sensed,
    ) -> MapSyncAction:
        """Read the visible units and the terrain of the empty cells on the fixed map, then move
        to the nearest gap."""
        terrain, frame_seq = self._terrain, current.still.frame_seq
        assert belief.ui is not None and terrain is not None
        if self._mark_move is not None:
            pending_move, self._mark_move = self._mark_move, None
            return self._approach(reading, origin, frame_seq, pending_move)
        if self._last_harvest_move is not None and frame_seq > self._last_harvest_move.frame_seq:
            sent, self._last_harvest_move = self._last_harvest_move, None
            now = to_world_point(origin, reading.camera.centre)
            stalled = math.dist(sent.place, now) < self.SAME_PLACE
            if sent.target in judgment.unit_cells:
                if stalled:
                    self._unit_stalls[sent.target] += 1
                else:
                    self._unit_stalls.pop(sent.target, None)
            elif stalled and not sent.counted:
                terrain.approached(sent.target)
        pending = self._pending_units(judgment)
        in_view: list[tuple[UnitReading, WorldCell, bool]] = []
        for unit in reading.units:
            unit_id = judgment.unit_cells.get(to_world(origin, unit.pos))
            if unit_id is None or unit_id not in pending or unit.cropped:
                continue
            in_view.append((unit, *pending[unit_id]))
        # A locked unit already shows its panel. Tapping an empty cell would clear the lock.
        for unit, anchor, controllable in in_view:
            # The panel and the lock show in the same frame, so the panel is the panel of this unit.
            if controllable:
                continue
            if unit.enemy_selected and reading.enemy_panel is not None:
                press = UiOperation.OVERVIEW_ENEMY_PANEL_TAP
            elif unit.selected and reading.panel is not None:
                press = UiOperation.OVERVIEW_ALLY_PANEL_TAP
            else:
                continue
            action = self._navigate(belief, (SUMMARY,), open_detail(press))
            if isinstance(action, UiAction):
                self._asked.pop(anchor, None)
                self._unit_stalls.pop(anchor, None)
                self._start_active(anchor, False, current, action.operation.deadline)
            return action
        visible = [item for item in in_view if item[0].pos in unit_places(reading, item[0].size)]
        # Tapping an empty cell keeps the camera still and stays on the overview, whereas
        # tapping a unit can shift the camera and move visible empty cells under the HUD.
        room = self.camera_room(reading)
        cell = terrain.tappable(reading, origin, room)
        if cell is not None:
            return self._tap_empty(cell, origin, frame_seq, True)
        x, y = reading.camera.centre

        def distance(cell: ScreenCell) -> float:
            return abs(cell[0] + 0.5 - x) + abs(cell[1] + 0.5 - y)

        if visible:
            # A tap on a unit that the player controls centres the camera on the unit, so
            # those units come last.
            unit, anchor, controllable = min(
                visible, key=lambda item: (item[2], distance(item[0].pos), item[1])
            )
            # A tap on a unit clears the tap mark and can shift the camera by whole cells or
            # cover the map, so the next overview sense must locate itself again.
            self._harvest_pending_tap, self._harvest_live_tap, self._marked = None, None, None
            self._mark_move = None
            self._asked.pop(anchor, None)
            self._unit_stalls.pop(anchor, None)
            if controllable:
                self._start_active(anchor, True, current, self.ALLY_TAP_DEADLINE)
                return TapAlly(unit.pos)
            return TapEnemy(unit.pos)
        unit_targets = {anchor for anchor, _ in pending.values()}
        # The cells at the borders come last. Between other targets, the camera would go to the
        # border and back again and again.
        targets = sorted(
            unit_targets | terrain.empty_cells(),
            key=lambda cell: (
                cell not in unit_targets and bool(terrain.borders(cell)),
                distance(to_screen(origin, cell)),
                cell,
            ),
        )
        for target in targets:
            at = to_screen(origin, target)
            if target in unit_targets:
                if self._unit_stalls[target] >= self.MAX_UNIT_STALLS:
                    self._give_up_unit(target)
                    continue
                if not in_frame(reading.camera, at):
                    move = move_toward(reading.camera, at)
                    if move is not None:
                        return self._travel(reading, origin, move, frame_seq, target)
                    self._give_up_unit(target)
                    continue
                move = self._unit_move(judgment, reading, room, target, at)
                if move is not None:
                    return self._travel(reading, origin, move, frame_seq, target)
                continue
            if not terrain.approach_ready(target):
                terrain.give_up((target,), "no camera place allows a tap")
                continue
            if not in_frame(reading.camera, at):
                move = move_toward(reading.camera, at)
                if move is not None:
                    return self._travel(reading, origin, move, frame_seq, target)
                terrain.give_up((target,), "no camera place allows a tap")
                continue
            to_borders = terrain.move_to_borders(target, reading.camera, room)
            if to_borders is not None:
                return self._travel(reading, origin, to_borders, frame_seq, target)
            move = terrain.move_to_box_place(reading, origin, room, target)
            if move is not None:
                return self._travel(reading, origin, move, frame_seq, target, count_approach=True)
            terrain.give_up((target,), "no camera place allows a tap")
        return SurveyDone(judgment) if self.finished() else Wait()

    def _unit_move(
        self,
        judgment: MapJudgment,
        reading: MapReading,
        room: Mapping[Edge, int],
        target: WorldCell,
        at: ScreenCell,
    ) -> Move | None:
        """Return the shortest camera move that brings the unit on 'target' from its place 'at' to
        a place where a tap locks it, or give up the unit and return None."""
        unit_id = judgment.unit_cells[target]
        footprint = [cell for cell, other in judgment.unit_cells.items() if other == unit_id]
        size = (
            max(x for x, _ in footprint) - target[0] + 1,
            max(y for _, y in footprint) - target[1] + 1,
        )
        asked = self._asked.setdefault(target, set())
        if len(asked) >= self.MAX_UNIT_MOVES:
            self._give_up_unit(target)
            return None
        moves = moves_onto(unit_places(reading, size) - asked, at, room)
        if not moves:
            self._give_up_unit(target)
            return None
        move = min(moves, key=lambda move: (length(move), move))
        asked.add(after_move(at, move))
        return move

    def _give_up_unit(self, target: WorldCell) -> None:
        self._unreachable[target] = "no camera place allows a tap on the unit"
        log.warning("unit unreachable", extra={"anchor": target})

    def _move(self, reading: MapReading, move: tuple[float, float]) -> MoveCamera | Wait:
        if move == (0, 0):
            log.warning("no valid map swipe", extra={"move": move})
            return Wait()
        self._last_move = move
        self._last_harvest_move = None
        if reading.tap_mark is not None:
            self._mark_hidden = mark_can_hide(reading, reading.tap_mark.cell, move)
        self._tapped_here.clear()
        return MoveCamera(move)

    def exploration_move(
        self, judgment: MapJudgment, shown: frozenset[WorldCell]
    ) -> Move | None:
        """Return the next move of the camera in the exploration, or None when nothing is left.

        The exploration closes the top border, then the left border, then sweeps the rows to
        the right and to the left by turns, and goes down. With every border closed it goes to
        the nearest unsettled cell. Each move takes a third to two thirds of the limit on each
        axis that moves.
        """
        reach_x, reach_y = self._reach(shown)
        columns, rows = judgment.columns, judgment.rows
        if not rows.start_closed:
            return (0, self._stride(-reach_y, reach_y))
        if not columns.start_closed:
            return (self._stride(-reach_x, reach_x), 0)
        cx, cy = view_centre(shown)
        unsettled = self._unsettled(judgment)
        if columns.end_closed and rows.end_closed:
            nearest = sorted(unsettled, key=lambda c: (abs(c[0] - cx) + abs(c[1] - cy), c))
            return self._move_toward(shown, nearest)
        if not columns.end_closed:
            unsettled |= {WorldCell((columns.length, y)) for y in range(rows.length)}
        if not rows.end_closed:
            unsettled |= {WorldCell((x, rows.length)) for x in range(columns.length)}
        _, top, _, bottom = self._box(shown)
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
        return self._move_toward(shown, [*below, *above])

    def _move_toward(
        self, shown: frozenset[WorldCell], targets: Sequence[WorldCell]
    ) -> Move | None:
        (cx, cy), (reach_x, reach_y) = view_centre(shown), self._reach(shown)
        for x, y in targets:
            move = (self._stride(x - cx, reach_x), self._stride(y - cy, reach_y))
            if move != (0, 0):
                return move
        return None

    def _unsettled(self, judgment: MapJudgment) -> set[WorldCell]:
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

    def _box(self, cells: Iterable[WorldCell]) -> tuple[int, int, int, int]:
        xs, ys = zip(*cells, strict=True)
        return min(xs), min(ys), max(xs), max(ys)

    def _reach(self, shown: Iterable[WorldCell]) -> tuple[int, int]:
        """Return half of the range of the view on each axis: the longest move of one swipe."""
        left, top, right, bottom = self._box(shown)
        return max(1, (right - left) // 2), max(1, (bottom - top) // 2)

    def _stride(self, distance: int, reach: int) -> int:
        """Return the move on one axis toward a cell at the distance: a third to two thirds of
        the reach."""
        if distance == 0:
            return 0
        shortest = max(1, -(-reach // 3))
        length = max(shortest, min(max(shortest, 2 * reach // 3), abs(distance)))
        return length if distance > 0 else -length


def _intent_of(action: MapSyncAction) -> DecisionIntent | None:
    match action:
        case TapEmpty(cell):
            return TapEmptyIntent(cell)
        case TapEnemy(cell):
            return TapEnemyIntent(cell)
        case TapAlly(cell):
            return TapAllyIntent(cell)
        case MoveCamera(move):
            return MoveCameraIntent(move)
        case _:
            return None


def _active_conflict(assembly: MapAssembly, cur_seq: int) -> Conflict | None:
    cur_group = next(
        (gi for gi, origins in enumerate(assembly.group_frame_origins) if cur_seq in origins),
        None,
    )
    if cur_group is None or cur_group == 0:
        return None
    matches = [
        conflict
        for conflict in assembly.result.conflicts
        if (conflict.group_a == 0 and conflict.group_b == cur_group)
        or (conflict.group_b == 0 and conflict.group_a == cur_group)
    ]
    if not matches:
        return None
    return min(matches, key=lambda conflict: (not conflict.by_mark, conflict.side.value))


def _distinct_places(
    assembly: MapAssembly, group_idx: int, frames: frozenset[int]
) -> set[WorldCell]:
    if group_idx >= len(assembly.group_frame_origins):
        return set()
    origins = assembly.group_frame_origins[group_idx]
    return {origins[seq] for seq in frames if seq in origins}


def _within_room(room: Mapping[Edge, int], move: Move) -> bool:
    x, y = move
    toward = (
        (Edge.RIGHT, x),
        (Edge.LEFT, -x),
        (Edge.BOTTOM, y),
        (Edge.TOP, -y),
    )
    return all(cells <= room.get(edge, cells) for edge, cells in toward)
