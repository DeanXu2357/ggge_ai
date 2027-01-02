from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from random import Random
from typing import Any

from ggge_ai_2.belief.contract import CellReading, Edge, MapReading, TapMarkReading, UnitPanel
from ggge_ai_2.cells import ScreenCell, WorldCell
from ggge_ai_2.mapgeom.contract import Axis, CellContent, MapJudgment, MapUnit
from ggge_ai_2.mapgeom.stitch import StitchMapGeometry
from ggge_ai_2.belief.decisions import DecisionLog, DecisionRecord, TapEmptyIntent
from ggge_ai_2.planner.map_assembly import reconstruct_map
from ggge_ai_2.planner.map_moves import MoveCamera, TapEmpty, TapEnemy, UiAction, Wait
from ggge_ai_2.planner.map_sync import MapSyncAction, MapSyncPlanner
from ggge_ai_2.planner.screen_places import Move
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisearch.contract import Unreachable
from ggge_ai_2.uisim.contract import UiScreen, UiState, UiUnitList
from tests.ggge_ai_2.unit.planner.survey_scenes import (
    BATTLE_SIM,
    OVERVIEW,
    STAGE,
    board,
    full_map,
    given,
    history,
    on,
    panel,
    move_of,
    on_map,
    terrain_read,
    unit,
)

# The top, the left and the bottom border show, so the survey moves right.
SIDES = frozenset({Edge.TOP, Edge.LEFT, Edge.BOTTOM})


def planner(start: int = 0, rng: Random | None = None) -> MapSyncPlanner:
    return MapSyncPlanner(
        STAGE,
        start,
        StitchMapGeometry(),
        BATTLE_SIM,
        BfsUiSearch(BATTLE_SIM),
        rng or Random(0),
        lambda latest: {},
    )


class Run:
    """Give the planner one map reading at a time, keeping each prior frame's screen."""

    def __init__(self, plan: MapSyncPlanner | None = None) -> None:
        self.plan = plan or planner()
        self.at = 0.0
        self.readings: list[tuple[float, MapReading]] = []
        self.screens: dict[int, UiScreen] = {}

    def see(self, item: MapReading, screen: UiScreen = OVERVIEW) -> MapSyncAction:
        self.at += 1.0
        self.readings.append((self.at, item))
        self.screens[int(self.at)] = screen
        senses = tuple(
            replace(sensed, screen=self.screens[sensed.still.frame_seq])
            for sensed in history(*self.readings)
        )
        return self.plan.decide(given(on(screen, self.at), senses))

    @property
    def readings_sensed(self) -> tuple[Any, ...]:
        return tuple(
            replace(sensed, screen=self.screens[sensed.still.frame_seq])
            for sensed in history(*self.readings)
        )

    @property
    def judgment(self) -> MapJudgment:
        judgment = self.plan.judgment
        assert judgment is not None
        return judgment


def test_on_another_screen_the_planner_goes_back_to_the_overview():
    action = planner().decide(given(on(UiScreen.SELECT_ACTION_IN_BATTLE, 1.0), history()))

    assert isinstance(action, UiAction)
    assert action.operation.name == "select_action_in_battle__back"


def test_the_planner_does_not_end_the_action_of_a_unit_to_reach_the_overview():
    action = planner().decide(given(on(UiScreen.SELECT_WEAPON_IN_BATTLE, 1.0), history()))

    assert isinstance(action, UiAction)
    assert action.operation.name == "select_weapon_in_battle__back"


def test_on_a_screen_without_a_way_back_the_planner_gives_up_the_survey():
    action = planner().decide(given(on(UiScreen.STORY_STAGE_LIST, 1.0), history()))

    assert action == Unreachable(OVERVIEW)


def test_on_the_overview_the_planner_closes_an_open_unit_list_first():
    belief = replace(on(OVERVIEW, 1.0), ui=UiState(OVERVIEW, unit_list=UiUnitList.OPEN))

    action = planner().decide(
        given(belief, history((1.0, board(5, 3, (unit(ScreenCell((1, 1))),)))))
    )

    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__unit_list"


def test_without_a_reading_of_this_cycle_the_planner_waits():
    seen = history((1.0, board(5, 3, (unit(ScreenCell((1, 1))),))))

    action = planner().decide(given(on(OVERVIEW, 2.0), seen))

    assert action == Wait()


def test_a_reading_without_cells_makes_the_planner_wait():
    action = planner().decide(given(on(OVERVIEW, 1.0), history((1.0, board(0, 0)))))

    assert action == Wait()


def test_the_planner_taps_a_unit_candidate_without_a_chevron():
    action = Run().see(board(5, 3, (unit(ScreenCell((1, 1))),)))

    assert action == TapEnemy(ScreenCell((1, 1)))


def test_the_planner_taps_a_unit_candidate_of_unknown_control():
    action = Run().see(board(5, 3, (unit(ScreenCell((1, 1)), controllable=None),)))

    assert action == TapEnemy(ScreenCell((1, 1)))


def test_the_planner_does_not_tap_a_unit_with_a_chevron():
    action = Run().see(board(5, 3, (unit(ScreenCell((1, 1)), controllable=True),)))

    assert not isinstance(action, TapEnemy)


def test_the_planner_does_not_tap_a_unit_that_the_frame_cuts():
    action = Run().see(board(5, 3, (unit(ScreenCell((1, 1)), cropped=True),)))

    assert not isinstance(action, TapEnemy)


# Two units with a chevron let the shape join the frames of one camera place.
ANCHORS = (unit(ScreenCell((3, 0)), controllable=True), unit(ScreenCell((0, 2)), controllable=True))


def test_the_left_panel_after_the_tap_makes_the_candidate_an_attackable_unit():
    run = Run()
    assert run.see(board(5, 3, (unit(ScreenCell((1, 1))), *ANCHORS))) == TapEnemy(
        ScreenCell((1, 1))
    )

    locked = unit(ScreenCell((1, 1)), enemy_selected=True)
    action = run.see(board(5, 3, (locked, *ANCHORS), enemy_panel=panel(1)))

    unit_id = run.judgment.unit_cells[WorldCell((1, 1))]
    assert run.judgment.units[unit_id].attackable is True
    assert run.judgment.units[unit_id].brief is not None
    assert action != TapEnemy(ScreenCell((1, 1)))


def test_the_right_panel_after_the_tap_makes_the_candidate_a_unit_that_cannot_be_attacked():
    run = Run()
    run.see(board(5, 3, (unit(ScreenCell((1, 1))), *ANCHORS)))

    run.see(board(5, 3, (unit(ScreenCell((1, 1)), selected=True), *ANCHORS), ally_panel=panel(2)))

    unit_id = run.judgment.unit_cells[WorldCell((1, 1))]
    assert run.judgment.units[unit_id].attackable is False


def test_the_command_menu_after_the_tap_makes_the_candidate_a_controllable_unit():
    # Run 20261219-045333: the chevron reader missed an ally, and each tap opened its menu.
    run = Run()
    candidate = board(5, 3, (unit(ScreenCell((1, 1))), *ANCHORS))
    assert run.see(candidate) == TapEnemy(ScreenCell((1, 1)))

    selected = unit(ScreenCell((1, 1)), controllable=None, selected=True)
    run.see(
        board(5, 3, (selected, *ANCHORS), ally_panel=panel(2)), UiScreen.SELECT_ACTION_IN_BATTLE
    )
    action = run.see(candidate)

    unit_id = run.judgment.unit_cells[WorldCell((1, 1))]
    assert run.judgment.units[unit_id].controllable is True
    assert action != TapEnemy(ScreenCell((1, 1)))


def test_a_tap_mark_on_the_candidate_after_the_tap_makes_its_cell_empty():
    run = Run()
    candidate = board(5, 3, (unit(ScreenCell((1, 1))), *ANCHORS))
    assert run.see(candidate) == TapEnemy(ScreenCell((1, 1)))

    # The parser still reads a unit on the cell.
    action = run.see(replace(candidate, tap_mark=TapMarkReading(ScreenCell((1, 1)), None)))

    assert run.judgment.cells[WorldCell((1, 1))] is CellContent.EMPTY
    assert (1, 1) not in run.judgment.unit_cells
    assert action != TapEnemy(ScreenCell((1, 1)))


def test_a_candidate_without_its_panel_or_a_mark_after_the_tap_is_tapped_again():
    run = Run()
    candidate = board(5, 3, (unit(ScreenCell((1, 1))), *ANCHORS))
    run.see(candidate)

    assert run.see(candidate) == TapEnemy(ScreenCell((1, 1)))


def test_the_planner_does_not_tap_the_selected_unit_again():
    unread = UnitPanel(panel(3).mech, replace(panel(3).pilot, mp=None))
    locked = unit(ScreenCell((1, 1)), enemy_selected=True)

    action = Run().see(board(5, 3, (locked, *ANCHORS), enemy_panel=unread))

    assert action != TapEnemy(ScreenCell((1, 1)))


def test_a_unit_with_part_of_its_brief_unread_is_tapped_again():
    run = Run()
    unread = UnitPanel(panel(3).mech, replace(panel(3).pilot, mp=None))
    run.see(
        board(5, 3, (unit(ScreenCell((1, 1)), enemy_selected=True), *ANCHORS), enemy_panel=unread)
    )

    action = run.see(board(5, 3, (unit(ScreenCell((1, 1))), *ANCHORS)))

    assert action == TapEnemy(ScreenCell((1, 1)))


def test_before_a_swipe_the_planner_taps_an_empty_cell_that_stays_in_view_after_the_move():
    action = Run().see(board(10, 6, ANCHORS, SIDES))

    assert isinstance(action, TapEmpty)
    reach = 4
    assert action.cell[0] - reach >= 0


def test_after_the_tap_for_the_mark_the_planner_swipes_without_waiting_for_the_mark():
    run = Run()
    run.see(board(10, 6, ANCHORS, SIDES))

    action = run.see(board(10, 6, ANCHORS, SIDES))

    move_x, move_y = move_of(action)
    assert move_x > 0
    assert move_y == 0


def test_with_a_live_mark_that_stays_in_view_the_planner_swipes_without_a_new_tap():
    run = Run()
    mark = run.see(board(10, 6, ANCHORS, SIDES))
    assert isinstance(mark, TapEmpty)
    marked = replace(board(10, 6, ANCHORS, SIDES), tap_mark=TapMarkReading(mark.cell, None))
    run.see(marked)

    action = run.see(marked)

    assert isinstance(action, MoveCamera)


def test_a_live_mark_that_one_more_cell_of_the_move_takes_out_of_view_gets_a_new_mark():
    # In run 20261204-235128 a swipe of three rows moved the camera four rows (frame 219).
    run = Run()
    mark = run.see(board(10, 6, ANCHORS, SIDES))
    assert isinstance(mark, TapEmpty)
    run.see(replace(board(10, 6, ANCHORS, SIDES), tap_mark=TapMarkReading(mark.cell, None)))

    # The move of two columns to the right puts the mark on the left column.
    edge = replace(board(10, 6, ANCHORS, SIDES), tap_mark=TapMarkReading(ScreenCell((2, 3)), None))
    action = run.see(edge)

    assert isinstance(action, TapEmpty)


def test_the_views_hold_each_overview_frame_of_the_exploration_in_order():
    run = Run()
    first, second = board(10, 6, ANCHORS, SIDES), board(3, 3)

    run.see(first)
    run.see(second)

    assert [set(view.cells) for view in run.plan.views] == [set(first.cells), set(second.cells)]


def test_a_frame_that_joins_nothing_keeps_the_map_of_the_earlier_frames():
    run = Run()
    run.see(board(10, 6, ANCHORS, SIDES))

    run.see(board(3, 3))

    assert (run.judgment.columns.length, run.judgment.rows.length) == (10, 6)
    assert run.plan.origin is None


# A sparse map of 16 columns, as in run 20261205-000256 (frames 164 to 168): one unit with a
# chevron and one unit candidate. The frames show 10 columns and 6 rows, and only the top
# border and the map's left border join them, so only a tap can join two frames.
SPARSE = {(2, 1): True, (10, 4): False}


def sparse(left: int, mark: ScreenCell | None = None, locked: bool = False) -> MapReading:
    """Return the frame whose first column is the map column 'left'. With 'locked', the
    candidate shows its panel, which covers the cells in the top left corner."""
    hidden = {(x, y) for x in range(4) for y in range(3)} if locked else set[tuple[int, int]]()
    units = tuple(
        unit(ScreenCell((x - left, y)), controllable, enemy_selected=locked and not controllable)
        for (x, y), controllable in SPARSE.items()
        if 0 <= x - left < 10 and (x - left, y) not in hidden
    )
    borders = frozenset({Edge.TOP, Edge.LEFT}) if left == 0 else frozenset({Edge.TOP})
    frame = board(10, 6, units, borders, enemy_panel=panel(1) if locked else None)
    cells = {cell: seen for cell, seen in frame.cells.items() if cell not in hidden}
    return replace(
        frame, cells=cells, tap_mark=None if mark is None else TapMarkReading(mark, None)
    )


def to_the_candidate(run: Run) -> ScreenCell:
    """Move the camera two columns to the right with a mark, and return the cell of the mark
    in the new frame."""
    tap = run.see(sparse(0))
    assert isinstance(tap, TapEmpty)
    assert isinstance(run.see(sparse(0, tap.cell)), MoveCamera)
    moved = ScreenCell((tap.cell[0] - 2, tap.cell[1]))
    assert run.see(sparse(2, moved)) == TapEnemy(ScreenCell((8, 4)))
    return moved


def test_the_frame_after_a_tap_on_a_candidate_joins_the_map_while_the_camera_stays():
    run = Run()
    to_the_candidate(run)

    run.see(sparse(2, locked=True))

    assert run.judgment.columns.length == 12
    unit_id = run.judgment.unit_cells[WorldCell((10, 4))]
    assert run.judgment.units[unit_id].attackable is True


def test_a_new_mark_of_a_camera_place_joins_the_frame_after_the_next_swipe():
    run = Run()
    to_the_candidate(run)
    tap = run.see(sparse(2, locked=True))
    assert isinstance(tap, TapEmpty)
    assert isinstance(run.see(sparse(2, tap.cell)), MoveCamera)

    run.see(sparse(4, ScreenCell((tap.cell[0] - 2, tap.cell[1]))))

    assert run.judgment.columns.length == 14
    assert run.plan.origin is not None


def scene(rows: Sequence[str]) -> dict[WorldCell, bool]:
    """Return the control state of each unit by its world cell: '#' is a unit with a chevron and
    'U' is a unit candidate."""
    return {
        WorldCell((x, y)): seen == "#"
        for y, row in enumerate(rows)
        for x, seen in enumerate(row)
        if seen != "."
    }


def frame(
    units: dict[WorldCell, bool],
    origin: WorldCell,
    size: tuple[int, int],
    borders: frozenset[Edge],
    mark: WorldCell | None = None,
    locked: WorldCell | None = None,
) -> MapReading:
    """Return the frame whose cell (0, 0) is the world cell 'origin'."""
    (left, top), (width, height) = origin, size
    seen = tuple(
        unit(ScreenCell((x - left, y - top)), controllable, enemy_selected=(x, y) == locked)
        for (x, y), controllable in units.items()
        if 0 <= x - left < width and 0 <= y - top < height
    )
    reading = board(width, height, seen, borders, enemy_panel=panel(1) if locked else None)
    shown = (
        None if mark is None else TapMarkReading(ScreenCell((mark[0] - left, mark[1] - top)), None)
    )
    return replace(reading, tap_mark=shown)


# Many units with a chevron: a frame that numbers its cells from the next column agrees with the
# frame before it on fewer than a third of the cells. The candidate at (4, 1) is a cell without
# a unit, and the candidate at (7, 3) is an enemy.
DENSE = scene(
    (
        "#.#..##.#.",
        ".#..U#..#.",
        "#..#...#.#",
        ".##..#.U..",
        "#...#.#..#",
        ".#.#..#.#.",
    )
)


def test_a_frame_that_numbers_its_cells_from_another_origin_keeps_the_units_of_the_place():
    # Run 20261220-162734, frames 1468299 and 1468360: after a tap the camera stayed, but the
    # parser left out the first column, and the unit at (20, 6) left the map.
    run = Run()
    seen = {cell: control for cell, control in DENSE.items() if cell != (4, 1)}
    assert run.see(frame(DENSE, WorldCell((0, 0)), (10, 6), SIDES)) == TapEnemy(ScreenCell((4, 1)))
    assert run.see(
        frame(seen, WorldCell((0, 0)), (10, 6), SIDES, mark=WorldCell((4, 1)))
    ) == TapEnemy(ScreenCell((7, 3)))

    run.see(
        frame(
            seen,
            WorldCell((1, 0)),
            (9, 6),
            frozenset({Edge.TOP, Edge.BOTTOM}),
            locked=WorldCell((7, 3)),
        )
    )

    assert run.judgment.cells[WorldCell((4, 1))] is CellContent.EMPTY
    assert run.judgment.cells[WorldCell((5, 1))] is CellContent.OCCUPIED
    assert (5, 1) in run.judgment.unit_cells
    assert run.judgment.units[run.judgment.unit_cells[WorldCell((7, 3))]].attackable is True


# A sparse map. The frames after the first show no border of the rows. The candidate at (12, 2)
# is a cell without a unit, and the candidate at (12, 4) is an enemy.
SPARSE_ROWS = scene(
    (
        "....................",
        "....................",
        "....#.......U.......",
        "....................",
        ".....#......U.......",
        "........#...........",
        "....................",
        "....................",
    )
)


def test_a_frame_that_numbers_its_rows_from_another_origin_does_not_stop_the_map():
    # Run 20261221-062457, frame 2755960: after a tap the camera stayed, but the parser left out
    # the first row. The view joined the map one row off, so the stitch left it out, and each
    # later view joined it first and was left out too.
    run = Run()
    top_left, none = frozenset({Edge.TOP, Edge.LEFT}), frozenset[Edge]()
    tap = run.see(frame(SPARSE_ROWS, WorldCell((0, 0)), (10, 6), top_left))
    assert isinstance(tap, TapEmpty)
    mark = WorldCell(tap.cell)
    assert isinstance(
        run.see(frame(SPARSE_ROWS, WorldCell((0, 0)), (10, 6), top_left, mark)), MoveCamera
    )
    assert isinstance(
        run.see(frame(SPARSE_ROWS, WorldCell((2, 1)), (10, 6), none, mark)), MoveCamera
    )
    assert run.see(frame(SPARSE_ROWS, WorldCell((4, 1)), (10, 6), none, mark)) == TapEnemy(
        ScreenCell((8, 1))
    )
    seen = {cell: control for cell, control in SPARSE_ROWS.items() if cell != (12, 2)}
    assert run.see(frame(seen, WorldCell((4, 1)), (10, 6), none, WorldCell((12, 2)))) == TapEnemy(
        ScreenCell((8, 3))
    )
    run.see(frame(seen, WorldCell((4, 2)), (10, 5), none, locked=WorldCell((12, 4))))

    run.see(frame(seen, WorldCell((2, 1)), (10, 6), none))

    assert run.plan.judgment is not None
    assert run.plan.origin is not None
    assert set(run.plan.origins) == {s.still.frame_seq for s in run.readings_sensed}


class PickDown(Random):
    """Pick the move that takes the camera down."""

    def choice(self, seq: Any) -> Any:
        return next(move for move in seq if move[1] > 0)


def test_after_three_exploration_actions_without_new_data_the_planner_moves_to_an_open_side():
    run = Run(planner(rng=PickDown()))
    # The top and the bottom stay open; the camera does not move.
    stuck = board(10, 6, ANCHORS, frozenset({Edge.LEFT, Edge.RIGHT}))
    moves = [
        move_of(action)
        for action in (run.see(stuck) for _ in range(8))
        if isinstance(action, MoveCamera)
    ]

    assert moves[0][1] < 0
    assert any(move_y > 0 for _, move_y in moves)
    # Only the move out of a stall uses the whole limit of the camera.
    assert max(move_y for _, move_y in moves if move_y > 0) > -moves[0][1]


def test_in_a_stall_the_planner_taps_a_candidate_that_no_frame_let_it_tap_before():
    # Run 20261223-214943: no frame let the planner tap the last enemy without its brief while the
    # actions without new data reached the stall, and the planner tapped no unit after that.
    run = Run()
    free = full_map((unit(on_map(1, 1)), unit(on_map(2, 0), True)), None)
    under_the_panel = replace(free, max_covered_cells=frozenset({on_map(1, 2)}))
    for _ in range(MapSyncPlanner.STALL_ACTIONS + 1):
        assert not isinstance(run.see(under_the_panel), TapEnemy)

    assert run.see(free) == TapEnemy(on_map(1, 1))


def test_a_cell_that_a_sprite_hides_does_not_stop_the_tap_on_the_unit_beside_it():
    # Run 20261223-214943: the planner did not tap the last enemy for this reason.
    seen = full_map((unit(on_map(1, 1)), unit(on_map(2, 0), True)), None)
    seen = replace(seen, cells={**seen.cells, on_map(1, 2): CellReading.UNREADABLE})

    assert Run().see(seen) == TapEnemy(on_map(1, 1))


def test_in_a_stall_the_planner_taps_a_candidate_again_only_after_a_camera_move():
    # Run 20261220-225718: the tap locked the last enemy without its brief, but the frame cut
    # the locked unit, so the tap gave no new data.
    run = Run()
    candidate = full_map((unit(on_map(1, 1)), unit(on_map(2, 0), True)), None)
    for _ in range(MapSyncPlanner.STALL_ACTIONS):
        assert run.see(candidate) == TapEnemy(on_map(1, 1))

    after = [run.see(candidate) for _ in range(3)]

    moved = next(i for i, action in enumerate(after) if isinstance(action, MoveCamera))
    assert not any(isinstance(action, TapEnemy) for action in after[:moved])
    assert after[moved + 1] == TapEnemy(on_map(1, 1))


def test_with_every_border_closed_and_every_unit_known_the_planner_starts_the_harvest():
    done = full_map((unit(on_map(1, 1), enemy_selected=True), unit(on_map(2, 0), True)), panel(5))

    action = Run().see(done)

    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__enemy_panel_tap"


def test_a_survey_with_an_unconfirmed_unit_candidate_is_not_finished():
    run = Run()

    action = run.see(full_map((unit(on_map(1, 1)), unit(on_map(2, 0), True)), None))

    assert action == TapEnemy(on_map(1, 1))
    assert not run.plan.finished()


def test_a_survey_without_a_reading_is_not_finished():
    assert not planner().finished()


def test_the_planner_judges_only_the_readings_after_the_survey_start():
    every_side = frozenset(Edge)
    before = board(4, 3, (unit(ScreenCell((1, 1))), unit(ScreenCell((0, 2)))), every_side)
    after = board(
        4, 3, (unit(ScreenCell((1, 1)), enemy_selected=True),), every_side, enemy_panel=panel(8)
    )
    both = given(on(OVERVIEW, 2.0), history((1.0, before), (2.0, after)))
    from_start, after_start = planner(start=0), planner(start=1)
    from_start.decide(both)
    after_start.decide(both)

    assert from_start.judgment is not None and after_start.judgment is not None
    assert (0, 2) in from_start.judgment.unit_cells
    assert after_start.judgment.cells[WorldCell((0, 2))] is CellContent.EMPTY


def test_a_unit_with_a_chevron_is_tapped_after_the_other_units_in_view():
    # On a 4x3 map the centre is (1, 1), so the unit with a chevron there is nearer.
    locked = full_map((unit(on_map(3, 2), enemy_selected=True), unit(on_map(1, 1), True)), panel(5))
    unlocked = full_map((unit(on_map(3, 2)), unit(on_map(1, 1), True)), None)

    senses = (*terrain_read(unlocked), *history((1.0, locked), (2.0, unlocked)))
    action = planner(start=-100).decide(given(on(OVERVIEW, 2.0), senses))

    assert action == TapEnemy(on_map(3, 2))


def judged(
    width: int,
    height: int,
    closed: frozenset[Edge],
    unknown: Sequence[WorldCell] = (),
    candidates: Sequence[WorldCell] = (),
) -> MapJudgment:
    """Return a judgment of empty cells. 'candidates' are occupied cells without a unit."""
    cells = {
        WorldCell((x, y)): CellContent.OCCUPIED if (x, y) in candidates else CellContent.EMPTY
        for x in range(width)
        for y in range(height)
        if (x, y) not in unknown
    }
    return MapJudgment(
        None,
        None,
        None,
        Axis(width, Edge.LEFT in closed, Edge.RIGHT in closed),
        Axis(height, Edge.TOP in closed, Edge.BOTTOM in closed),
        cells,
        frozenset(unknown),
        {},
        dict[int, MapUnit](),
    )


# The view of 19 by 13 cells lets the camera move 9 columns and 6 rows with the mark in view:
# a move of a third to two thirds of that limit is 3 to 6 columns and 2 to 4 rows.
WIDE = (0, 0, 18, 12)


def move(judgment: MapJudgment, view: tuple[int, int, int, int] = WIDE) -> Move | None:
    """Return the move from a frame that reads each cell of 'view': the left, top, right and
    bottom."""
    left, top, right, bottom = view
    shown = frozenset(
        WorldCell((x, y)) for x in range(left, right + 1) for y in range(top, bottom + 1)
    )
    return planner().exploration_move(judgment, shown)


def test_with_the_top_open_the_survey_moves_up():
    assert move(judged(40, 30, frozenset({Edge.LEFT}))) == (0, -4)


def test_with_the_top_closed_and_the_left_open_the_survey_moves_left():
    assert move(judged(40, 30, frozenset({Edge.TOP}))) == (-6, 0)


def test_with_the_right_open_the_survey_moves_right_along_the_rows_in_view():
    assert move(judged(40, 13, frozenset({Edge.TOP, Edge.LEFT}))) == (6, 0)


def test_with_the_rows_in_view_known_the_survey_moves_down():
    closed = frozenset({Edge.TOP, Edge.LEFT, Edge.RIGHT})

    assert move(judged(19, 20, closed)) == (0, 4)


def test_after_a_move_down_the_survey_first_sweeps_the_unseen_cells_of_the_rows_in_view():
    closed = frozenset({Edge.TOP, Edge.LEFT, Edge.RIGHT})
    unseen = [WorldCell((x, y)) for x in range(19) for y in (18, 19)]

    assert move(judged(38, 20, closed, unseen), (19, 7, 37, 19)) == (-6, 0)


def test_with_every_border_closed_the_survey_moves_to_the_nearest_uncertain_cell():
    far, near = WorldCell((39, 0)), WorldCell((30, 8))

    assert move(judged(40, 13, frozenset(Edge), [far, near])) == (6, 2)


def test_with_every_border_closed_the_survey_moves_to_a_candidate_out_of_view():
    found = judged(40, 13, frozenset(Edge), candidates=[WorldCell((30, 8))])

    assert move(found) == (6, 2)


def test_with_nothing_left_to_explore_the_survey_does_not_move():
    assert move(judged(10, 6, frozenset(Edge)), (0, 0, 9, 5)) is None


def test_toward_a_near_cell_the_survey_moves_at_least_a_third_of_the_limit():
    assert move(judged(40, 30, frozenset(Edge), [WorldCell((10, 7))])) == (3, 2)


def test_toward_a_far_cell_the_survey_moves_at_most_two_thirds_of_the_limit():
    assert move(judged(40, 30, frozenset(Edge), [WorldCell((35, 25))])) == (6, 4)


def test_overhang_conflict_is_verified_and_excluded_without_losing_mainland():
    run = Run(planner())
    base = board(10, 6, ANCHORS, frozenset({Edge.LEFT, Edge.TOP}))
    tap = run.see(base)
    assert isinstance(tap, TapEmpty)
    marked = replace(base, tap_mark=TapMarkReading(tap.cell, None))
    run.see(marked)

    # Frame 3 overhangs bottom row (7 rows, no BOTTOM border); frame 4 asserts BOTTOM at row 5.
    overhang = replace(
        board(10, 7, ANCHORS, frozenset({Edge.LEFT, Edge.TOP})),
        tap_mark=TapMarkReading(tap.cell, None),
    )
    run.see(overhang)
    bounded_1 = replace(
        board(10, 6, ANCHORS, frozenset({Edge.LEFT, Edge.TOP, Edge.BOTTOM})),
        tap_mark=TapMarkReading(tap.cell, None),
    )
    verify_action = run.see(bounded_1)
    assert isinstance(verify_action, (TapEmpty, MoveCamera))
    assert run.plan.judgment is not None
    assert run.plan.judgment.columns.length == 10

    # A second distinct camera place confirming BOTTOM resolves 2 vs 1 and excludes frame 3.
    shifted_units = tuple(
        unit(ScreenCell((u.pos[0], u.pos[1] - 1)), u.controllable) for u in ANCHORS
    )
    bounded_2 = replace(
        board(10, 5, shifted_units, frozenset({Edge.LEFT, Edge.BOTTOM})),
        tap_mark=TapMarkReading(ScreenCell((tap.cell[0], tap.cell[1] - 1)), None),
    )
    run.see(bounded_2)
    assert run.plan.last_excluded_frames == frozenset({3})
    assert run.plan.judgment is not None
    assert run.plan.judgment.rows.end_closed is True


def test_false_border_conflict_is_excluded_when_continuation_confirmed():
    run = Run(planner())
    base = board(10, 6, ANCHORS, frozenset({Edge.LEFT, Edge.TOP}))
    tap = run.see(base)
    assert isinstance(tap, TapEmpty)
    marked = replace(base, tap_mark=TapMarkReading(tap.cell, None))
    run.see(marked)

    # Frame 3 asserts a false BOTTOM border at row 5; frame 4 continues to row 6.
    false_border = replace(
        board(10, 6, ANCHORS, frozenset({Edge.LEFT, Edge.TOP, Edge.BOTTOM})),
        tap_mark=TapMarkReading(tap.cell, None),
    )
    run.see(false_border)
    cont_1 = replace(
        board(10, 7, ANCHORS, frozenset({Edge.LEFT, Edge.TOP})),
        tap_mark=TapMarkReading(tap.cell, None),
    )
    verify_action = run.see(cont_1)
    assert isinstance(verify_action, (TapEmpty, MoveCamera))
    assert run.plan.judgment is not None

    # A second distinct camera place confirming row 6 resolves 2 vs 1 and excludes frame 3.
    shifted_units = tuple(
        unit(ScreenCell((u.pos[0], u.pos[1] - 1)), u.controllable) for u in ANCHORS
    )
    cont_2 = replace(
        board(10, 6, shifted_units, frozenset({Edge.LEFT})),
        tap_mark=TapMarkReading(ScreenCell((tap.cell[0], tap.cell[1] - 1)), None),
    )
    run.see(cont_2)
    assert run.plan.last_excluded_frames == frozenset({3})
    assert run.plan.judgment is not None
    assert run.plan.judgment.rows.end_closed is False
    assert run.plan.judgment.rows.length == 7


def test_conflict_verification_converges_after_max_verify_moves_with_mark_taps():
    plan = planner()
    run = Run(plan)
    overhang = board(10, 7, ANCHORS)
    bounded = board(10, 6, ANCHORS, frozenset({Edge.BOTTOM}))

    # Seed mainland with 8 identical overhang frames (1 place) so bounded stays in group 1.
    for _ in range(8):
        run.see(overhang)

    # Without a visible mark, each verification move emits TapEmpty then MoveCamera.
    probe_actions: list[MapSyncAction] = []
    for _ in range(plan.MAX_VERIFY_MOVES):
        probe_actions.append(run.see(bounded))
        probe_actions.append(run.see(bounded))

    assert all(isinstance(action, TapEmpty) for action in probe_actions[0::2])
    assert all(isinstance(action, MoveCamera) for action in probe_actions[1::2])
    assert plan.last_excluded_frames == frozenset()

    # The next conflicting frame hits MAX_VERIFY_MOVES and drops the smaller side.
    run.see(bounded)
    assert plan.last_excluded_frames == frozenset(range(9, 16))
    assert plan._conflict_probe is None
    assert plan.judgment is not None
    assert plan.judgment.rows.length == 7


def test_external_decision_log_is_read_only_and_reconstruct_matches_planner():
    log = DecisionLog()
    p = MapSyncPlanner(
        STAGE,
        0,
        StitchMapGeometry(),
        BATTLE_SIM,
        BfsUiSearch(BATTLE_SIM),
        Random(0),
        lambda latest: {},
        decisions=log,
    )
    run = Run(p)
    first = board(10, 6, ANCHORS, SIDES)
    action1 = run.see(first)
    assert isinstance(action1, TapEmpty)
    assert log.records == ()
    log.record(DecisionRecord(1, "map_sync_tap_empty", TapEmptyIntent(action1.cell)))
    marked = replace(first, tap_mark=TapMarkReading(action1.cell, None))
    run.see(marked)
    assert len(log.records) == 1

    rebuilt = reconstruct_map(
        run.readings_sensed, log.records, 0, STAGE, StitchMapGeometry()
    )
    assert rebuilt.main_group is not None and p.judgment is not None
    assert rebuilt.main_group.judgment.cells == p.judgment.cells
    assert rebuilt.frame_origins == p.origins
