from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from random import Random

import numpy as np
import pytest

from ggge_ai_2.belief.contract import (
    Belief,
    CameraView,
    CellPlace,
    CellReading,
    Edge,
    FactionLabel,
    MapReading,
    MechPanel,
    PilotPanel,
    Sensed,
    TapMarkReading,
    Terrain,
    TerrainAdaptability,
    UiBasis,
    UiSource,
    UnitDetailReading,
    UnitPanel,
    UnitReading,
)
from ggge_ai_2.cells import ScreenCell, WorldCell
from ggge_ai_2.mapgeom.contract import (
    Axis,
    CellContent,
    JoinedViews,
    MapJudgment,
    MapUnit,
    NameMask,
    PilotState,
    UnitBrief,
    UnitRole,
    View,
)
from ggge_ai_2.mapgeom.stitch import StitchMapGeometry
from ggge_ai_2.planner.map_moves import (
    MoveCamera,
    TapEmpty,
    TapEnemy,
    UiAction,
    cell_for_mark,
    mark_stays_visible,
)
from ggge_ai_2.planner.map_sync import MapSyncAction, MapSyncPlanner, SurveyDone
from ggge_ai_2.planner.unit_survey import UnitSurvey
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisim.chart_sim import ChartUiSim
from ggge_ai_2.uisim.contract import UiScreen, UiState
from ggge_ai_2.uisim.stages import load_chart
from tests.ggge_ai_2.fakes.domain import FakeDomain

STAGES = Path(__file__).resolve().parents[4] / "assets" / "ui_stages" / "stages.json"
SIM = ChartUiSim(load_chart(STAGES))
OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW
AIR, GROUND, SPACE = Terrain.ATMOSPHERIC, Terrain.GROUND, Terrain.SPACE
COLUMNS, ROWS = 6, 4
ENEMY, ALLY = WorldCell((1, 1)), WorldCell((4, 2))
EVERY = frozenset(WorldCell((x, y)) for x in range(COLUMNS) for y in range(ROWS))
PANEL = UnitPanel(
    MechPanel(None, None, 5000, 120, None, None, None),
    PilotPanel(None, None, 30, 40, None, None, None),
)


# The camera is at each border that a terrain box needs.
AT_BORDERS = {Edge.TOP: 0, Edge.LEFT: 0, Edge.RIGHT: 0}


def judgment() -> MapJudgment:
    units = {ENEMY: 0, ALLY: 1}
    return MapJudgment(
        stage=None,
        turn=None,
        phase=None,
        columns=Axis(COLUMNS, True, True),
        rows=Axis(ROWS, True, True),
        cells={
            cell: CellContent.OCCUPIED if cell in units else CellContent.EMPTY for cell in EVERY
        },
        uncertain=frozenset(),
        unit_cells=units,
        units={0: MapUnit(False, True, brief()), 1: MapUnit(True, None, None)},
    )


def brief() -> UnitBrief:
    name = NameMask(np.zeros((4, 4), np.uint8))
    role = UnitRole.NO_ROLE
    return UnitBrief(role, name, 5000, 120, role, name, 0, 12, PilotState.NORMAL)


@dataclass
class FinishedGeometry(StitchMapGeometry):
    """Give the finished map on the first judgment. The real rule gives the place of a view."""

    calls: int = 0

    def judge(self, views: Sequence[View]) -> JoinedViews:
        self.calls += 1
        found = judgment()
        earlier = {index: WorldCell((0, 0)) for index in range(-len(EVERY), len(views) - 1)}
        last = self.locate(found, views[-1], None)
        return JoinedViews(found, earlier if last is None else earlier | {len(views) - 1: last})


def page(current: Terrain | None, label: FactionLabel = FactionLabel.ENEMY) -> UnitDetailReading:
    return UnitDetailReading(
        None,
        None,
        None,
        None,
        None,
        terrain_adaptability=TerrainAdaptability({AIR: 3}, current),
        faction_label=label,
    )


def visited_unit(
    anchor: WorldCell, controllable: bool, terrain: Terrain | None, label: FactionLabel
) -> UnitSurvey:
    unit = UnitSurvey(anchor, controllable, visited=True, revisits=MapSyncPlanner.MAX_REVISITS)
    unit.observe(
        Sensed(StillWindow(0.0, 0.5, 1), UiScreen.UNIT_DETAIL_SUMMARY, detail=page(terrain, label))
    )
    return unit


def survey(
    missing: set[WorldCell],
    frames: dict[WorldCell, Terrain] | None = None,
    unvisited: set[WorldCell] = set(),
    room: dict[Edge, int] | None = None,
) -> MapSyncPlanner:
    """A planner whose units are visited unless in 'unvisited'. Only the cells in 'missing'
    have no terrain box. The first sense finishes the map. The camera has the room 'room' in
    each frame, and no limit toward a border without an entry."""
    frames = {ENEMY: AIR, ALLY: SPACE} if frames is None else frames
    plan = MapSyncPlanner(
        "stage",
        0,
        FinishedGeometry(),
        SIM,
        BfsUiSearch(SIM),
        Random(0),
        lambda latest: room or {},
    )
    if ENEMY not in unvisited:
        plan._units[ENEMY] = visited_unit(ENEMY, False, frames.get(ENEMY), FactionLabel.ENEMY)
    if ALLY not in unvisited:
        plan._units[ALLY] = visited_unit(ALLY, True, frames.get(ALLY), FactionLabel.PLAYER)
    known = sorted(EVERY - missing - {ENEMY, ALLY})
    plan._boxes.update(
        (-index, (ScreenCell(cell), frozenset({SPACE}))) for index, cell in enumerate(known, 1)
    )
    return plan


def reading(
    top: int = 300,
    left: int = 400,
    origin: WorldCell = WorldCell((0, 0)),
    mark: TapMarkReading | None = None,
    borders: frozenset[Edge] = frozenset(Edge),
    locked: bool = False,
) -> MapReading:
    """The view of the world cells from 'origin' to the bottom right. 'top' and 'left' place
    the world cell (0, 0) on the frame."""
    cells = {
        ScreenCell((x - origin[0], y - origin[1]))
        for x, y in EVERY
        if x >= origin[0] and y >= origin[1]
    }

    def place(cell: ScreenCell) -> CellPlace:
        x = left + (cell[0] + origin[0]) * 125
        y = top + (cell[1] + origin[1]) * 125
        corners = ((x, y), (x + 125, y), (x + 125, y + 125), (x, y + 125))
        return CellPlace((x + 62, y + 62), corners)

    units = tuple(
        UnitReading(ScreenCell((x - origin[0], y - origin[1])), (1, 1), (x, y) == ALLY, False, hit)
        for (x, y), hit in ((ENEMY, locked), (ALLY, False))
        if (x - origin[0], y - origin[1]) in cells
    )
    occupied = {unit.pos for unit in units}
    return MapReading(
        {c: CellReading.OCCUPIED if c in occupied else CellReading.EMPTY for c in cells},
        borders,
        units,
        {},
        {cell: place(cell) for cell in cells},
        None,
        PANEL if locked else None,
        CameraView(
            ((1170 - left) / 125 - origin[0], (540 - top) / 125 - origin[1]),
            (1170 / 125, 540 / 125),
        ),
        mark,
    )


def sensed(at: int, item: MapReading) -> Sensed:
    return Sensed(StillWindow(at - 0.5, at, at), OVERVIEW, map=item)


def belief(*senses: Sensed) -> Belief:
    last = senses[-1]
    assert last.screen is not None
    return Belief(
        UiState(last.screen),
        UiBasis(UiSource.SEEN, last.still.frame_seq),
        FakeDomain(),
        history=senses,
    )


def box(cell: ScreenCell, *terrains: Terrain) -> TapMarkReading:
    return TapMarkReading(cell, terrains or None)


def first_tap(plan: MapSyncPlanner, start: MapReading) -> MapSyncAction:
    return plan.decide(belief(sensed(1, start)))


def assert_only_a_mark_tap(
    plan: MapSyncPlanner, start: MapReading, caplog: pytest.LogCaptureFixture
) -> None:
    """The survey can put a mark on any empty cell before a swipe. The mark uses no try."""
    mark = first_tap(plan, start)
    assert isinstance(mark, TapEmpty)
    after = replace(start, tap_mark=box(mark.cell))

    action = plan.decide(belief(sensed(1, start), sensed(2, after)))

    assert isinstance(action, MoveCamera)
    assert "terrain tap failed" not in [record.getMessage() for record in caplog.records]


def test_a_survey_without_a_missing_terrain_is_done() -> None:
    plan = survey(set())

    assert isinstance(first_tap(plan, reading()), SurveyDone)
    assert plan.finished()


def test_the_cells_are_tapped_row_by_row() -> None:
    plan = survey({WorldCell((3, 0)), WorldCell((2, 2)), WorldCell((5, 0))}, room=AT_BORDERS)

    assert first_tap(plan, reading()) == TapEmpty(ScreenCell((3, 0)))
    second = plan.decide(
        belief(sensed(1, reading()), sensed(2, reading(mark=box(ScreenCell((3, 0)), AIR))))
    )

    assert second == TapEmpty(ScreenCell((5, 0)))


def test_the_box_of_the_tapped_cell_is_recorded_with_every_terrain() -> None:
    plan = survey({WorldCell((3, 0))}, room=AT_BORDERS)
    first_tap(plan, reading())

    done = plan.decide(
        belief(sensed(1, reading()), sensed(2, reading(mark=box(ScreenCell((3, 0)), AIR, GROUND))))
    )

    assert isinstance(done, SurveyDone)
    assert plan.terrain_boxes[WorldCell((3, 0))] == {AIR, GROUND}
    assert plan.terrain_unread == {}


def test_a_mark_on_another_cell_records_nothing() -> None:
    plan = survey({WorldCell((3, 0))})
    first_tap(plan, reading())

    plan.decide(belief(sensed(1, reading()), sensed(2, reading(mark=box(ScreenCell((2, 0)), AIR)))))

    assert (3, 0) not in plan.terrain_boxes


def test_a_failed_cell_is_tried_from_another_camera_place_then_given_up() -> None:
    plan = survey({WorldCell((3, 1))})
    first_tap(plan, reading())
    senses = [sensed(1, reading()), sensed(2, reading(mark=box(ScreenCell((3, 1)))))]

    # The same camera place does not get a second tap on the cell.
    again = plan.decide(belief(*senses))
    assert again != TapEmpty(ScreenCell((3, 1)))
    assert (3, 1) not in plan.terrain_unread

    seen: list[MapSyncAction] = [again]
    for at in range(3, 30):
        senses.append(sensed(at, reading()))
        seen.append(plan.decide(belief(*senses)))
        if plan.finished():
            break

    assert plan.finished()
    assert (3, 1) not in plan.terrain_boxes
    assert (3, 1) in plan.terrain_unread


def test_a_cell_under_a_covered_square_beyond_the_border_gets_no_try(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # The top left corner of the map is on the middle of the screen.
    start = replace(reading(top=540, left=1170), covered_cells=frozenset({(0, -1)}))

    room = {Edge.TOP: 0, Edge.LEFT: 0}
    assert_only_a_mark_tap(survey({WorldCell((0, 0))}, room=room), start, caplog)


@pytest.mark.parametrize(
    "start",
    [reading(top=40), reading(left=-100), reading(left=2300), reading(top=155, left=1900)],
    ids=["above_the_frame", "left_edge", "right_edge", "buttons"],
)
def test_only_the_reading_says_where_a_box_is_hidden(
    start: MapReading, caplog: pytest.LogCaptureFixture
) -> None:
    # The reader knows the zoom of the frame, and the planner does not.
    plan = survey({WorldCell((0, 0))}, room=AT_BORDERS)
    assert first_tap(plan, start) == TapEmpty(ScreenCell((0, 0)))
    after = replace(start, tap_mark=TapMarkReading(ScreenCell((0, 0)), None))

    plan.decide(belief(sensed(1, start), sensed(2, after)))

    assert "terrain tap failed" in [record.getMessage() for record in caplog.records]


def test_a_cell_at_the_row_of_the_ruled_frame_is_tapped() -> None:
    assert first_tap(survey({WorldCell((3, 0))}, room=AT_BORDERS), reading(top=99)) == TapEmpty(
        ScreenCell((3, 0))
    )


def without(start: MapReading, *cells: ScreenCell) -> MapReading:
    """The view when the HUD or the frame edge takes 'cells' out of the map region."""
    return replace(
        start, cells={cell: seen for cell, seen in start.cells.items() if cell not in cells}
    )


# The world cell (3, 2) has its top edge at the row 'top' + 250. The cell above it can be outside
# the region at each row.
@pytest.mark.parametrize("top", [300, -60, -150], ids=["low", "row_190", "row_100"])
def test_a_cell_under_a_hidden_cell_of_the_map_gets_no_try(
    top: int, caplog: pytest.LogCaptureFixture
) -> None:
    start = without(reading(top=top), ScreenCell((3, 1)))

    assert_only_a_mark_tap(survey({WorldCell((3, 2))}), start, caplog)


@pytest.mark.parametrize("hidden", [(2, 1), (4, 1), (2, 2), (4, 2)])
def test_a_cell_beside_a_hidden_cell_of_the_map_gets_no_try(
    hidden: ScreenCell, caplog: pytest.LogCaptureFixture
) -> None:
    start = without(reading(), hidden)

    assert_only_a_mark_tap(survey({WorldCell((3, 2))}), start, caplog)


def test_the_camera_first_moves_up_to_show_the_cell_above_the_target() -> None:
    # The target (3, 2) is below the middle row of the view, so a move toward it goes down. The
    # HUD hides the box of each screen cell, so no move puts the target where its box fits.
    start = without(reading(), ScreenCell((3, 1)))
    start = replace(start, covered_cells=frozenset(start.cells))
    plan = survey({WorldCell((3, 2))})
    senses = [sensed(1, start)]
    moves: list[MoveCamera] = []
    for at in range(2, 8):
        action = plan.decide(belief(*senses))
        if isinstance(action, MoveCamera):
            moves.append(action)
        mark = box(action.cell) if isinstance(action, TapEmpty) else None
        senses.append(sensed(at, replace(start, tap_mark=mark)))
        if len(moves) == 2:
            break

    # The camera moves up one cell. The camera does not move in this test, so the second
    # approach moves toward the target.
    first, second = moves
    assert first.move == (0, -1)
    assert second.move[1] > 0


# The open enemy panel takes the top left cells out of the region. The middle of the view, (2, 1),
# is in the area, so a move toward a target there is no move.
PANEL_AREA = tuple(ScreenCell((x, y)) for x in range(4) for y in range(2))


def moves_until(
    plan: MapSyncPlanner, start: MapReading, count: int, *before: Sensed
) -> list[MoveCamera]:
    """Decide after 'before' on 'start' again and again, with the mark of each empty tap, until
    'count' camera moves. The camera does not move."""
    senses = [*before] or [sensed(1, start)]
    moves: list[MoveCamera] = []
    for at in range(len(senses) + 1, 20):
        action = plan.decide(belief(*senses))
        if isinstance(action, MoveCamera):
            moves.append(action)
        if len(moves) == count or plan.finished():
            break
        mark = box(action.cell) if isinstance(action, TapEmpty) else None
        senses.append(sensed(at, replace(start, tap_mark=mark)))
    return moves


def test_a_target_in_the_panel_area_moves_to_the_nearest_cell_that_shows_its_box() -> None:
    (move,) = moves_until(survey({WorldCell((2, 1))}), without(reading(), *PANEL_AREA), 1)

    # The camera moves up two cells, so the target shows at (2, 3).
    assert move.move == (0, -2)


def test_a_target_whose_box_does_not_fit_moves_to_the_nearest_cell_where_it_fits() -> None:
    # The target (2, 1) is in the middle of the view. The cells left and above left of it are
    # hidden, so its box does not fit. The box fits one cell right.
    start = without(
        reading(), ScreenCell((0, 0)), ScreenCell((1, 0)), ScreenCell((0, 1)), ScreenCell((1, 1))
    )

    (move,) = moves_until(survey({WorldCell((2, 1))}), start, 1)

    assert move.move == (-1, 0)


def test_a_readable_target_moves_to_where_its_box_fits_before_it_moves_toward_the_middle() -> None:
    # The target (3, 2) is right of and below the middle (2, 1), so a move toward it moves the
    # camera right and down. The cell above left of it is hidden, so its box does not fit. The
    # box fits one cell right, on (4, 2).
    start = without(reading(), ScreenCell((2, 1)))

    (move,) = moves_until(survey({WorldCell((3, 2))}), start, 1)

    # The camera moves left one cell, so the target shows at (4, 2).
    assert move.move == (-1, 0)


# The target (2, 1) is in the middle of the view. The cell above left of it is hidden, so its box
# does not fit. The box fits one cell right, on (3, 1), and one cell down, on (2, 2).
@pytest.mark.parametrize(("room", "camera"), [(1, (-1, 0)), (0, (0, -1))], ids=["room", "stop"])
def test_a_target_moves_to_a_box_place_that_the_camera_can_reach(
    room: int, camera: tuple[int, int]
) -> None:
    start = without(reading(), ScreenCell((1, 0)))

    (move,) = moves_until(survey({WorldCell((2, 1))}, room={Edge.LEFT: room}), start, 1)

    # With room on the left, the camera moves left, so the target shows at (3, 1). With no room,
    # the camera moves up, so the target shows at (2, 2).
    assert move.move == camera


def test_a_failed_target_in_the_middle_moves_one_cell_to_another_camera_place() -> None:
    plan = survey({WorldCell((2, 1))})
    assert first_tap(plan, reading()) == TapEmpty(ScreenCell((2, 1)))
    failed = [sensed(1, reading()), sensed(2, reading(mark=box(ScreenCell((2, 1)))))]

    (move,) = moves_until(plan, reading(), 1, *failed)

    assert abs(move.move[0]) + abs(move.move[1]) == 1


def test_a_target_that_stays_in_the_panel_area_is_given_up() -> None:
    plan = survey({WorldCell((2, 1))})

    moves_until(plan, without(reading(), *PANEL_AREA), 3)

    assert plan.terrain_unread.get(WorldCell((2, 1))) == "no camera place allows a tap"


def test_a_cell_under_a_readable_cell_is_tapped() -> None:
    assert first_tap(survey({WorldCell((3, 2))}), reading(top=-60)) == TapEmpty(ScreenCell((3, 2)))


def test_a_mark_tap_that_shows_a_box_records_it() -> None:
    # The camera is one cell from the left border, so the tap on (0, 1) is only the mark for the
    # move.
    plan = survey({WorldCell((0, 1))}, room={Edge.LEFT: 1})
    start = reading(left=1045)
    mark = first_tap(plan, start)
    assert mark == TapEmpty(ScreenCell((0, 1)))
    seen = replace(start, tap_mark=box(ScreenCell((0, 1)), GROUND))
    plan.decide(belief(sensed(1, start), sensed(2, seen)))

    assert plan.terrain_boxes[WorldCell((0, 1))] == {GROUND}


def test_a_view_without_a_known_place_gets_no_tap() -> None:
    lost = replace(reading(borders=frozenset()), cells={(0, 0): CellReading.EMPTY})

    assert isinstance(first_tap(survey({WorldCell((3, 0))}), lost), MoveCamera)


def zoomed_right() -> MapReading:
    """The view of the map columns 3 to 5 at a zoom where the screen is 5 cells wide, so the
    columns 0 to 2 are past the left edge of the screen."""
    view = reading(origin=WorldCell((3, 0)), borders=frozenset(Edge) - {Edge.LEFT})
    return replace(view, camera=CameraView((2.5, 1.5), (2.5, 2.5)))


def test_swipes_without_a_new_terrain_keep_searching_for_remaining_cells() -> None:
    plan = survey({WorldCell((0, 0)), WorldCell((1, 0))})
    view_right = zoomed_right()
    senses: list[Sensed] = []
    swipes = 0
    for at in range(1, 20):
        senses.append(sensed(at, view_right))
        action = plan.decide(belief(*senses))
        if isinstance(action, MoveCamera):
            swipes += 1
        if swipes >= 6:
            break

    assert swipes >= 6
    assert plan.terrain_unread == {}
    assert not plan.finished()


def test_visible_empty_cells_are_tapped_before_an_unlocked_unit() -> None:
    plan = survey({WorldCell((3, 0))}, unvisited={ENEMY, ALLY}, room=AT_BORDERS)

    first = first_tap(plan, reading())
    second = plan.decide(
        belief(sensed(1, reading()), sensed(2, reading(mark=box(ScreenCell((3, 0)), AIR))))
    )

    assert first == TapEmpty(ScreenCell((3, 0)))
    assert second == TapEnemy(ScreenCell(ENEMY))


def test_a_locked_unit_with_a_panel_opens_before_visible_empty_cells() -> None:
    plan = survey({WorldCell((3, 0))}, unvisited={ENEMY})

    action = first_tap(plan, reading(locked=True))

    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__enemy_panel_tap"


def test_with_nothing_tappable_in_view_the_planner_swipes_toward_the_nearest_gap() -> None:
    view_right = zoomed_right()
    # From the middle of the screen, (5.5, 1.5), empty cell (2, 1) is nearer than ENEMY (1, 1).
    plan = survey({WorldCell((2, 1))}, unvisited={ENEMY})
    first = first_tap(plan, view_right)
    assert isinstance(first, TapEmpty)
    after = replace(view_right, tap_mark=box(first.cell))
    move = plan.decide(belief(sensed(1, view_right), sensed(2, after)))

    assert isinstance(move, MoveCamera)
    assert move.move[0] < 0


def test_an_enemy_that_the_panel_can_cover_gets_no_tap() -> None:
    start = reading()

    assert first_tap(survey(set(), unvisited={ENEMY}), start) == TapEnemy(ScreenCell(ENEMY))
    covered = replace(start, max_covered_cells=frozenset({ScreenCell(ENEMY)}))
    assert first_tap(survey(set(), unvisited={ENEMY}), covered) != TapEnemy(ScreenCell(ENEMY))


# The swipe asks for one cell to the right, and the camera can move two. The mark on (3, 1) then
# lands on (2, 1) or (1, 1).
@pytest.mark.parametrize(
    ("covered", "stays"), [((2, 1), False), ((1, 1), False), ((3, 1), True), ((0, 1), True)]
)
def test_a_mark_must_stay_visible_at_both_ends_of_a_move(covered: ScreenCell, stays: bool) -> None:
    start = replace(reading(), max_covered_cells=frozenset({covered}))

    assert mark_stays_visible(start, ScreenCell((3, 1)), (1, 0)) is stays


# The screen is 5 squares wide, and the squares 3 and 4 are beyond the right border of the map. The
# camera moves two or three cells left, so the mark on (0, 1) lands on (2, 1) or (3, 1), and the
# mark on (2, 1) lands on (4, 1) or (5, 1).
@pytest.mark.parametrize(
    ("mark", "covered", "stays"),
    [((0, 1), None, True), ((0, 1), (3, 1), False), ((0, 1), (4, 1), True), ((2, 1), None, False)],
    ids=["free", "under_the_hud", "beside_the_hud", "off_the_screen"],
)
def test_a_mark_stays_visible_where_the_screen_is_free_after_the_move(
    mark: ScreenCell, covered: ScreenCell | None, stays: bool
) -> None:
    hud = frozenset[ScreenCell]() if covered is None else frozenset({covered})
    start = replace(zoomed_right(), covered_cells=hud, max_covered_cells=hud)

    assert mark_stays_visible(start, mark, (-2, 0)) is stays


def test_the_mark_for_a_move_avoids_the_squares_that_the_hud_can_cover() -> None:
    free = cell_for_mark(reading(), (1, 0))
    assert free is not None
    landing = ScreenCell((free[0] - 1, free[1]))
    start = replace(reading(), max_covered_cells=frozenset({landing}))

    other = cell_for_mark(start, (1, 0))

    assert other is not None and other != free
    assert mark_stays_visible(start, other, (1, 0))


# After the move the mark stands on (2, 1), or one cell from it.
@pytest.mark.parametrize(
    ("covered", "kept"),
    [(frozenset({(2, 1)}), True), (frozenset({(1, 0)}), True), (frozenset(), False)],
)
def test_a_mark_that_a_move_can_hide_stays_the_live_mark(
    covered: frozenset[ScreenCell], kept: bool
) -> None:
    plan = survey({WorldCell((3, 1)), WorldCell((5, 3))})
    assert first_tap(plan, reading()) == TapEmpty(ScreenCell((3, 1)))
    marked = replace(reading(mark=box(ScreenCell((3, 1)), AIR)), max_covered_cells=covered)
    plan.decide(belief(sensed(1, reading()), sensed(2, marked)))
    plan._pending_tap = None
    plan._move(marked, (1, 0))

    plan.decide(belief(sensed(2, marked), sensed(3, reading())))

    assert (plan._marked == (3, 1)) is kept


@pytest.mark.parametrize(
    ("target", "border", "move"),
    [
        ((3, 0), Edge.TOP, (0, -1)),
        ((0, 2), Edge.LEFT, (-1, 0)),
        ((5, 1), Edge.RIGHT, (1, 0)),
        ((0, 0), Edge.TOP, (0, -1)),
        ((0, 0), Edge.LEFT, (-1, 0)),
        ((5, 0), Edge.RIGHT, (1, 0)),
    ],
)
@pytest.mark.parametrize("shown", [True, False], ids=["border_shown", "border_not_shown"])
def test_a_cell_at_a_border_gets_no_try_before_the_camera_is_at_the_border(
    target: WorldCell,
    border: Edge,
    move: tuple[int, int],
    shown: bool,
    caplog: pytest.LogCaptureFixture,
) -> None:
    room = {edge: cells for edge, cells in AT_BORDERS.items() if edge is not border}
    if shown:
        room[border] = 1

    (first,) = moves_until(survey({target}, room=room), reading(), 1)

    assert tuple(np.sign(first.move)) == move
    assert "terrain tap failed" not in [record.getMessage() for record in caplog.records]


@pytest.mark.parametrize("target", [(3, 0), (0, 2), (5, 1), (0, 0), (5, 0)])
def test_a_cell_at_a_border_is_tapped_when_the_camera_is_at_the_border(target: WorldCell) -> None:
    assert first_tap(survey({target}, room=AT_BORDERS), reading()) == TapEmpty(ScreenCell(target))


def test_the_way_to_a_border_uses_no_approach() -> None:
    room = {**AT_BORDERS, Edge.TOP: 4}
    plan = survey({WorldCell((3, 0))}, room=room)
    senses = [sensed(1, reading(top=10))]
    moves = 0
    for at in range(2, 20):
        action = plan.decide(belief(*senses))
        if action == TapEmpty(ScreenCell((3, 0))) and room[Edge.TOP] == 0:
            break
        mark = None
        if isinstance(action, MoveCamera):
            moves += 1
            room[Edge.TOP] -= 1
        elif isinstance(action, TapEmpty):
            mark = box(action.cell)
        senses.append(sensed(at, reading(top=10 + 125 * moves, mark=mark)))

    assert (moves, room[Edge.TOP]) == (4, 0)
    assert plan.terrain_unread == {}


# The screen edges are 9.36 columns and 4.32 rows from the middle of the screen. A move past the
# border does no harm, because the camera stops there.
@pytest.mark.parametrize(
    ("target", "room", "move"),
    [
        ((3, 0), {Edge.TOP: 3}, (0, -4)),
        ((0, 2), {Edge.LEFT: 2}, (-3, 0)),
        ((5, 1), {Edge.RIGHT: 2}, (3, 0)),
        ((0, 0), {Edge.TOP: 0, Edge.LEFT: 2}, (-3, 0)),
        ((0, 2), {}, (-9, 0)),
        ((5, 1), {}, (9, 0)),
        ((3, 0), {}, (0, -4)),
    ],
)
def test_one_move_goes_to_a_border_or_to_the_edge_of_the_view_when_the_border_does_not_show(
    target: WorldCell, room: dict[Edge, int], move: tuple[int, int]
) -> None:
    (first,) = moves_until(survey({target}, room=room), reading(), 1)

    assert first.move == move


def test_a_cell_is_given_up_when_the_camera_does_not_come_to_its_border() -> None:
    plan = survey({WorldCell((3, 0))}, room={**AT_BORDERS, Edge.TOP: 1})

    moves_until(plan, reading(), 9)

    assert plan.terrain_unread == {(3, 0): "no camera place allows a tap"}


def test_a_failed_cell_at_a_border_is_tried_again_at_the_same_camera_place() -> None:
    plan = survey({WorldCell((0, 0))}, room=AT_BORDERS)
    assert first_tap(plan, reading()) == TapEmpty(ScreenCell((0, 0)))
    failed = reading(mark=box(ScreenCell((0, 0))))
    senses = [sensed(1, reading()), sensed(2, failed)]

    assert plan.decide(belief(*senses)) == TapEmpty(ScreenCell((0, 0)))
    plan.decide(belief(*senses, sensed(3, failed)))

    assert plan.terrain_unread == {(0, 0): "no terrain box"}


def test_the_other_cells_are_tapped_before_a_failed_cell_at_a_border() -> None:
    plan = survey({WorldCell((2, 0)), WorldCell((3, 0))}, room=AT_BORDERS)
    assert first_tap(plan, reading()) == TapEmpty(ScreenCell((2, 0)))

    action = plan.decide(
        belief(sensed(1, reading()), sensed(2, reading(mark=box(ScreenCell((2, 0))))))
    )

    assert action == TapEmpty(ScreenCell((3, 0)))


# The view shows the top left corner of the map before and after the move, so the first cell of
# the view stays the world cell (0, 0). Only the places on the screen tell that the camera moved.
@pytest.mark.parametrize(("moved", "again"), [(125, True), (4, False)])
def test_a_failed_cell_is_tried_again_only_at_another_place_on_the_screen(
    moved: int, again: bool
) -> None:
    plan = survey({WorldCell((3, 1))})
    assert first_tap(plan, reading()) == TapEmpty(ScreenCell((3, 1)))
    senses = [sensed(1, reading()), sensed(2, reading(mark=box(ScreenCell((3, 1)))))]
    plan.decide(belief(*senses))
    plan._mark_move = None

    action = plan.decide(belief(*senses, sensed(3, reading(top=300 + moved))))

    assert (action == TapEmpty(ScreenCell((3, 1)))) is again


def test_a_box_place_of_a_cell_at_a_border_keeps_the_camera_at_the_border() -> None:
    # The nearest place that shows the box of (2, 0) is one row down, but there the camera is
    # not at the top border. On the border, the box fits two cells right.
    start = without(reading(), ScreenCell((1, 0)), ScreenCell((2, 1)))
    start = replace(start, covered_cells=frozenset({(2, -1)}))

    (move,) = moves_until(survey({WorldCell((2, 0))}, room={Edge.TOP: 0}), start, 1)

    assert move.move[1] == 0


def test_the_cells_at_the_borders_come_after_the_other_cells() -> None:
    # The middle of the view is (4, 1). The border cell (4, 0) is nearer than (2, 2).
    view_right = reading(origin=WorldCell((3, 0)), borders=frozenset(Edge) - {Edge.LEFT})
    plan = survey({WorldCell((4, 0)), WorldCell((2, 2))}, room={Edge.TOP: 2, Edge.RIGHT: 0})

    (move,) = moves_until(plan, view_right, 1)

    assert move.move[0] < 0


def test_a_move_along_a_border_goes_to_where_the_most_boxes_show() -> None:
    # The first two cells of the top row are hidden, so no box of the two targets shows. One cell
    # to the left shows the box of (2, 0) only. Two cells to the left show both boxes.
    start = without(reading(), ScreenCell((0, 0)), ScreenCell((1, 0)))

    (move,) = moves_until(
        survey({WorldCell((1, 0)), WorldCell((2, 0))}, room={Edge.TOP: 0}), start, 1
    )

    assert move.move == (-2, 0)


def test_a_target_in_columns_that_the_hud_covers_moves_to_where_its_box_fits() -> None:
    # The HUD covers the columns 4 and 5 of the view. The target (4, 1) is between the screen
    # edges, so the move takes it to the nearest cell that shows its box, on (2, 1).
    covered = [ScreenCell((x, y)) for x in (4, 5) for y in range(ROWS)]
    seen = reading(borders=frozenset({Edge.TOP, Edge.LEFT, Edge.BOTTOM}))
    start = replace(without(seen, *covered), covered_cells=frozenset(covered))

    (move,) = moves_until(survey({WorldCell((4, 1))}), start, 1)

    assert move.move == (2, 0)
