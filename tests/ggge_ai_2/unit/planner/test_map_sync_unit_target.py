"""The camera moves of the harvest toward a unit target that a tap cannot reach yet."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from random import Random

import numpy as np
import pytest

from ggge_ai_2.belief.contract import (
    Belief,
    CameraView,
    CellPlace,
    CellReading,
    Edge,
    MapReading,
    Sensed,
    TapMarkReading,
    Terrain,
    UiBasis,
    UiSource,
    UnitReading,
)
from ggge_ai_2.mapgeom.contract import (
    Axis,
    CellContent,
    MapCell,
    MapJudgment,
    MapUnit,
    NameMask,
    PilotState,
    UnitBrief,
    UnitRole,
    View,
)
from ggge_ai_2.planner.map_moves import Move, MoveCamera, TapEmpty, TapEnemy
from ggge_ai_2.planner.map_sync import MapSyncAction, MapSyncPlanner, SurveyDone
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisim.contract import UiScreen, UiState
from tests.ggge_ai_2.fakes.domain import FakeDomain
from tests.ggge_ai_2.unit.planner.survey_scenes import BATTLE_SIM

OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW
COLUMNS, ROWS = 12, 10
# The view shows 9 columns and 7 rows of the map.
WIDTH, HEIGHT = 9, 7
EVERY = frozenset((x, y) for x in range(COLUMNS) for y in range(ROWS))
# The view at this camera place shows the right border of the map and not the top border.
AT = (3, 1)
RIGHT_STOP = {Edge.RIGHT: 0}
# The target in the middle of the view, at view cell (4, 3), and the cells over it that a HUD
# rectangle hides.
MIDDLE, OVER_MIDDLE = (7, 4), ((3, 2), (4, 2), (5, 2))
# The target in the last column but one, at view cell (7, 3).
EDGE, OVER_EDGE = (10, 4), ((6, 2), (7, 2))


def brief() -> UnitBrief:
    name = NameMask(np.zeros((4, 4), np.uint8))
    role = UnitRole.NO_ROLE
    return UnitBrief(role, name, 5000, 120, role, name, 0, 12, PilotState.NORMAL)


def finished(target: MapCell) -> MapJudgment:
    """The finished map with one enemy, on 'target', that the harvest has not visited."""
    return MapJudgment(
        stage=None,
        turn=None,
        phase=None,
        columns=Axis(COLUMNS, True, True),
        rows=Axis(ROWS, True, True),
        cells={
            cell: CellContent.OCCUPIED if cell == target else CellContent.EMPTY for cell in EVERY
        },
        uncertain=frozenset(),
        unit_cells={target: 0},
        units={0: MapUnit(False, True, brief())},
        current=None,
    )


@dataclass
class PlacedGeometry:
    """Give the finished map, with each view at the camera place 'at'."""

    map: MapJudgment
    at: Move

    def judge(self, views: Sequence[View]) -> MapJudgment | None:
        x, y = self.at
        return replace(self.map, current=frozenset((cx + x, cy + y) for cx, cy in views[-1].cells))

    def placement(self, views: Sequence[View]) -> dict[int, tuple[int, int]]:
        # The terrain boxes of the map come from views before the first view of the test.
        return {index: (0, 0) for index in range(-len(EVERY), 0)}

    def locate(self, judgment: MapJudgment, view: View, marked: MapCell | None) -> Move | None:
        return self.at


def survey(
    target: MapCell, room: Mapping[Edge, int] = RIGHT_STOP
) -> tuple[MapSyncPlanner, PlacedGeometry]:
    """A planner whose map has the terrain of each empty cell. The camera has the room 'room'
    in each frame, and no limit toward a border without an entry."""
    geometry = PlacedGeometry(finished(target), AT)
    plan = MapSyncPlanner(
        "stage", 0, geometry, BATTLE_SIM, BfsUiSearch(BATTLE_SIM), Random(0), lambda latest: room
    )
    known = sorted(EVERY - {target})
    plan._boxes.update(
        (-index, (cell, frozenset({Terrain.SPACE}))) for index, cell in enumerate(known, 1)
    )
    return plan, geometry


def reading(target: MapCell, at: Move, hidden: Sequence[tuple[int, int]]) -> MapReading:
    """The view of the map at the camera place 'at'. A HUD rectangle hides the view cells in
    'hidden'."""
    cells: dict[tuple[int, int], CellReading] = {}
    for x in range(WIDTH):
        for y in range(HEIGHT):
            cell = (x + at[0], y + at[1])
            if cell not in EVERY:
                continue
            seen = CellReading.OCCUPIED if cell == target else CellReading.EMPTY
            cells[(x, y)] = CellReading.UNREADABLE if (x, y) in hidden else seen
    view = (target[0] - at[0], target[1] - at[1])
    units = (UnitReading(view, (1, 1), False, False, False),) if view in cells else ()
    borders = {
        Edge.LEFT: at[0] <= 0,
        Edge.TOP: at[1] <= 0,
        Edge.RIGHT: at[0] + WIDTH >= COLUMNS,
        Edge.BOTTOM: at[1] + HEIGHT >= ROWS,
    }

    def place(cell: tuple[int, int]) -> CellPlace:
        x, y = 400 + cell[0] * 125, 100 + cell[1] * 125
        return CellPlace((x + 62, y + 62), ((x, y), (x + 125, y), (x + 125, y + 125), (x, y + 125)))

    return MapReading(
        cells,
        frozenset(edge for edge, shows in borders.items() if shows),
        units,
        {},
        {cell: place(cell) for cell in cells},
        None,
        None,
        CameraView(((1170 - 400) / 125, (540 - 100) / 125), (1170 / 125, 540 / 125)),
    )


def sensed(at: int, item: MapReading) -> Sensed:
    return Sensed(StillWindow(at - 0.5, at, at), OVERVIEW, map=item)


def belief(senses: Sequence[Sensed]) -> Belief:
    return Belief(
        UiState(OVERVIEW),
        UiBasis(UiSource.SEEN, senses[-1].still.frame_seq),
        FakeDomain(),
        history=tuple(senses),
    )


class Camera:
    """Give the planner one frame after each action. The camera stays where the test puts it."""

    def __init__(self, plan: MapSyncPlanner, geometry: PlacedGeometry, target: MapCell) -> None:
        self.plan, self.geometry, self.target = plan, geometry, target
        self.senses: list[Sensed] = []

    def see(self, hidden: Sequence[tuple[int, int]], mark: TapMarkReading | None = None) -> None:
        item = reading(self.target, self.geometry.at, hidden)
        self.senses.append(sensed(len(self.senses) + 1, replace(item, tap_mark=mark)))

    def decide(self) -> MapSyncAction:
        return self.plan.decide(belief(self.senses))

    def next_move(self, hidden: Sequence[tuple[int, int]]) -> MapSyncAction:
        """Decide on a new frame. After a tap for the mark, decide again on the frame with the
        mark. Return the first action that is not a tap for the mark."""
        self.see(hidden)
        action = self.decide()
        if isinstance(action, TapEmpty):
            self.see(hidden, TapMarkReading(action.cell, None))
            action = self.decide()
        return action


def first_move(target: MapCell, hidden: Sequence[tuple[int, int]]) -> MapSyncAction:
    plan, geometry = survey(target)
    return Camera(plan, geometry, target).next_move(hidden)


def test_a_unit_in_the_middle_of_the_view_moves_to_where_a_tap_reaches_it() -> None:
    # The target is the middle of the view, so a move toward the middle is no move. The cells
    # over it are hidden, so a tap does not reach it. The right border stops the camera.
    action = first_move(MIDDLE, OVER_MIDDLE)

    # The camera moves up one row, so the target shows at (4, 4), under the hidden cells.
    assert action == MoveCamera((0, -1))


def test_a_unit_at_the_border_moves_inside_the_camera_room_and_is_tapped() -> None:
    # A move toward the middle of the view moves the camera right, but the right border stops
    # the camera.
    plan, geometry = survey(EDGE)
    camera = Camera(plan, geometry, EDGE)

    assert camera.next_move(OVER_EDGE) == MoveCamera((0, -1))

    geometry.at = (AT[0], AT[1] - 1)
    assert camera.next_move(OVER_EDGE) == TapEnemy((7, 4))


# The target at (7, 3) needs the cells (6, 2) to (8, 4). The cells right of it are hidden, so a
# tap reaches it one cell left, on (6, 3), or two cells down, on (7, 5).
@pytest.mark.parametrize(("room", "move"), [(1, (1, 0)), (0, (0, -2))], ids=["room", "stop"])
def test_a_unit_moves_to_a_tap_place_that_the_camera_can_reach(room: int, move: Move) -> None:
    plan, geometry = survey(EDGE, {Edge.RIGHT: room})

    action = Camera(plan, geometry, EDGE).next_move(((8, 2), (8, 3)))

    assert action == MoveCamera(move)


def test_a_unit_that_no_camera_place_lets_a_tap_reach_is_unreachable() -> None:
    plan, geometry = survey(MIDDLE, dict.fromkeys(Edge, 0))

    action = Camera(plan, geometry, MIDDLE).next_move(OVER_MIDDLE)

    assert isinstance(action, SurveyDone)
    assert [gap.reason for gap in plan.gaps[MIDDLE]] == ["no camera place allows a tap on the unit"]


def test_a_camera_place_that_the_camera_did_not_reach_is_not_asked_again() -> None:
    # The room allows only the move one row up. The camera does not move.
    room = {Edge.TOP: 1, Edge.BOTTOM: 0, Edge.LEFT: 0, Edge.RIGHT: 0}
    plan, geometry = survey(MIDDLE, room)
    camera = Camera(plan, geometry, MIDDLE)

    assert camera.next_move(OVER_MIDDLE) == MoveCamera((0, -1))
    again = camera.next_move(OVER_MIDDLE)

    assert isinstance(again, SurveyDone)
    assert MIDDLE in plan.gaps
