"""The terrain and the units that the harvest still needs, on a finished map."""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace
from random import Random

import pytest

from ggge_ai_2.agent.camera_room import camera_room
from ggge_ai_2.belief.contract import (
    CameraView,
    CellReading,
    Edge,
    MapReading,
    Sensed,
    TapMarkReading,
    Terrain,
    UnitReading,
)
from ggge_ai_2.cells import ScreenCell, WorldCell, to_screen, to_world
from ggge_ai_2.mapgeom.contract import (
    Axis,
    CellContent,
    GeometryResult,
    MapJudgment,
    MapUnit,
    View,
    ViewGroup,
)
from ggge_ai_2.planner.map_moves import MoveCamera, TapAlly, TapEmpty, UiAction
from ggge_ai_2.planner.map_sync import MapSyncAction, MapSyncPlanner
from ggge_ai_2.planner.screen_places import Move
from ggge_ai_2.planner.terrain_survey import TerrainSurvey
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from tests.ggge_ai_2.unit.planner.survey_scenes import BATTLE_SIM, OVERVIEW, given, on, panel, still

# A map of 20 by 12 cells, and a screen of 9 by 5 squares.
COLUMNS, ROWS = 20, 12
WIDTH, HEIGHT = 9, 5
EVERY = frozenset(WorldCell((x, y)) for x in range(COLUMNS) for y in range(ROWS))
SQUARES = frozenset(ScreenCell((x, y)) for x in range(WIDTH) for y in range(HEIGHT))
BOX = frozenset({Terrain.GROUND})
# The camera stops when a border is on the middle square of the screen.
TOP, LEFT, RIGHT = -(HEIGHT // 2), -(WIDTH // 2), COLUMNS - 1 - WIDTH // 2
MIDDLE = WorldCell((6, 4))


def frame(
    origin: WorldCell, covered: Collection[tuple[int, int]] = (), ally: WorldCell | None = None
) -> MapReading:
    """The frame whose top left square is the world cell 'origin'. The HUD covers 'covered'."""
    hud = frozenset(map(ScreenCell, covered))
    shown = {cell: to_world(origin, cell) for cell in SQUARES - hud}
    ends = {
        Edge.LEFT: -origin[0],
        Edge.TOP: -origin[1],
        Edge.RIGHT: COLUMNS - origin[0],
        Edge.BOTTOM: ROWS - origin[1],
    }
    size = {Edge.LEFT: WIDTH, Edge.TOP: HEIGHT, Edge.RIGHT: WIDTH, Edge.BOTTOM: HEIGHT}
    return MapReading(
        {
            cell: CellReading.OCCUPIED if world == ally else CellReading.EMPTY
            for cell, world in shown.items()
            if world in EVERY
        },
        frozenset(edge for edge, end in ends.items() if 0 <= end <= size[edge]),
        tuple(
            UnitReading(cell, (1, 1), True, False, False)
            for cell, world in shown.items()
            if world == ally
        ),
        {},
        {},
        None,
        None,
        CameraView((WIDTH / 2, HEIGHT / 2), WIDTH, WIDTH, HEIGHT),
        covered_cells=hud,
        max_covered_cells=hud,
    )


def finished(ally: WorldCell | None = None) -> MapJudgment:
    return MapJudgment(
        stage=None,
        turn=None,
        phase=None,
        columns=Axis(COLUMNS, True, True),
        rows=Axis(ROWS, True, True),
        cells={cell: CellContent.OCCUPIED if cell == ally else CellContent.EMPTY for cell in EVERY},
        uncertain=frozenset(),
        unit_cells={} if ally is None else {ally: 0},
        units={} if ally is None else {0: MapUnit(True, None, None)},
    )


def survey(*missing: tuple[int, int]) -> TerrainSurvey:
    """A survey that has the box of each cell that is not in 'missing'."""
    return TerrainSurvey(finished(), dict.fromkeys(EVERY - set(missing), BOX))


def tap(terrain: TerrainSurvey, origin: WorldCell, reading: MapReading) -> ScreenCell | None:
    return terrain.tappable(reading, origin, camera_room(reading))


def test_a_missing_cell_is_tapped_where_the_screen_shows_it() -> None:
    assert tap(survey((9, 6)), MIDDLE, frame(MIDDLE)) == (3, 2)


def test_a_missing_cell_whose_box_the_frame_cuts_or_the_hud_covers_gets_no_tap() -> None:
    # The cell (9, 4) is in the top row of the screen.
    assert tap(survey((9, 4)), MIDDLE, frame(MIDDLE)) is None
    assert tap(survey((9, 6)), MIDDLE, frame(MIDDLE, covered=[(2, 1)])) is None


@pytest.mark.parametrize(
    ("target", "away", "there"),
    [
        ((9, 0), (6, TOP + 1), (6, TOP)),
        ((0, 6), (LEFT + 1, 4), (LEFT, 4)),
        ((19, 6), (RIGHT - 1, 4), (RIGHT, 4)),
        ((0, 0), (LEFT, TOP + 1), (LEFT, TOP)),
    ],
    ids=["top", "left", "right", "corner"],
)
def test_a_cell_at_a_border_is_tapped_only_with_the_camera_at_the_border(
    target: WorldCell, away: WorldCell, there: WorldCell
) -> None:
    terrain = survey(target)

    assert tap(terrain, away, frame(away)) is None
    assert tap(terrain, there, frame(there)) == to_screen(there, target)


# A move asks for one cell more than the way to a border that shows, and for the range of the screen
# to a border that does not show.
@pytest.mark.parametrize(
    ("target", "origin", "move"),
    [
        ((9, 0), (6, TOP + 2), (0, -3)),
        ((0, 1), (LEFT + 2, 0), (-3, 0)),
        ((19, 5), (RIGHT - 1, 4), (2, 0)),
        ((0, 0), (LEFT + 1, TOP + 1), (-2, -2)),
        ((0, 0), (LEFT, TOP + 1), (0, -2)),
        ((9, 0), (6, TOP), None),
        ((9, 6), (6, 4), None),
    ],
)
def test_one_move_goes_to_the_borders_that_the_box_crosses(
    target: WorldCell, origin: WorldCell, move: Move | None
) -> None:
    reading = frame(origin)

    assert survey(target).move_to_borders(target, reading.camera, camera_room(reading)) == move


def test_a_border_that_does_not_show_is_the_range_of_the_screen_away() -> None:
    assert survey((9, 0)).move_to_borders(WorldCell((9, 0)), frame(MIDDLE).camera, {}) == (0, -2)


def box_move(
    terrain: TerrainSurvey, target: WorldCell, origin: WorldCell, reading: MapReading
) -> Move | None:
    return terrain.move_to_box_place(reading, origin, camera_room(reading), target)


def test_the_camera_takes_the_shortest_move_that_shows_the_box() -> None:
    # The target shows at (3, 2), and the HUD covers the square above left of it.
    reading = frame(MIDDLE, covered=[(2, 1)])

    assert box_move(survey((9, 6)), WorldCell((9, 6)), MIDDLE, reading) == (-1, 0)


def test_along_a_border_the_camera_stays_there_and_shows_the_most_boxes() -> None:
    # The HUD covers the squares of the three cells left. One cell to the right shows one box, and
    # the move that shows all three is longer.
    origin = WorldCell((6, TOP))
    reading = frame(origin, covered=[(x, 2) for x in range(4)])
    targets = (WorldCell((7, 0)), WorldCell((8, 0)), WorldCell((9, 0)))

    move = box_move(survey(*targets), targets[2], origin, reading)

    assert move == (-4, 0)


def test_a_failed_cell_gets_its_next_tap_at_another_place_on_the_screen() -> None:
    terrain, target = survey((9, 6)), WorldCell((9, 6))
    terrain.fail(target, "no terrain box", ScreenCell((3, 2)), 1)

    assert tap(terrain, MIDDLE, frame(MIDDLE)) is None
    move = box_move(terrain, target, MIDDLE, frame(MIDDLE))
    assert move is not None and abs(move[0]) + abs(move[1]) == 1
    after = WorldCell((MIDDLE[0] + move[0], MIDDLE[1] + move[1]))
    assert tap(terrain, after, frame(after)) == to_screen(after, target)


@pytest.mark.parametrize(
    ("target", "origin"),
    [((9, 0), (6, TOP)), ((0, 6), (LEFT, 4)), ((19, 6), (RIGHT, 4))],
    ids=["top", "left", "right"],
)
def test_a_failed_border_cell_gets_its_next_tap_at_another_place_along_the_border(
    target: WorldCell, origin: WorldCell
) -> None:
    terrain, failed = survey(target), to_screen(origin, target)
    terrain.fail(target, "no terrain box", failed, 1)

    assert tap(terrain, origin, frame(origin)) is None
    move = box_move(terrain, target, origin, frame(origin))
    assert move is not None
    after = WorldCell((origin[0] + move[0], origin[1] + move[1]))
    # The tap also needs the camera at the border, so the move did not leave it.
    assert tap(terrain, after, frame(after)) == to_screen(after, target) != failed


def test_a_failed_corner_cell_gets_its_next_tap_at_the_same_place() -> None:
    # The camera must be at both borders, so the corner has no other place.
    terrain, target, corner = survey((0, 0)), WorldCell((0, 0)), WorldCell((LEFT, TOP))
    terrain.fail(target, "no terrain box", to_screen(corner, target), 1)

    assert tap(terrain, corner, frame(corner)) == to_screen(corner, target)
    terrain.fail(target, "no terrain box", to_screen(corner, target), 2)
    assert terrain.unread == {target: "no terrain box"}


def test_the_other_cells_are_tapped_before_a_failed_cell() -> None:
    origin = WorldCell((6, TOP))
    terrain = survey((8, 0), (10, 0))
    terrain.fail(WorldCell((8, 0)), "no terrain box", ScreenCell((2, 2)), 1)

    assert tap(terrain, origin, frame(origin)) == (4, 2)


@dataclass
class Device:
    """Show the planner a frame after each of its actions. A camera move is exact, stops at the
    borders, and is not possible with 'stuck'. The geometry knows the origin of each frame: these
    tests are not about how mapgeom finds it."""

    judgment: MapJudgment
    origin: WorldCell
    covered: Collection[tuple[int, int]] = ()
    ally: WorldCell | None = None
    stuck: bool = False
    mark: WorldCell | None = None
    taps: list[tuple[WorldCell, WorldCell]] = field(
        default_factory=list[tuple[WorldCell, WorldCell]]
    )
    senses: list[Sensed] = field(default_factory=list[Sensed])

    def judge(self, views: Sequence[View]) -> GeometryResult:
        return GeometryResult((ViewGroup(self.judgment, {len(views) - 1: self.origin}),), ())

    def locate(
        self, judgment: MapJudgment, view: View, marked: WorldCell | None
    ) -> WorldCell | None:
        return self.origin

    def see(self, plan: MapSyncPlanner) -> MapSyncAction:
        reading = frame(self.origin, self.covered, self.ally)
        if self.mark is not None:
            at = to_screen(self.origin, self.mark)
            shows = at in SQUARES and at not in reading.covered_cells
            reading = replace(
                reading, tap_mark=TapMarkReading(at, (Terrain.GROUND,)) if shows else None
            )
        seq = float(len(self.senses) + 1)
        self.senses.append(Sensed(still(seq), OVERVIEW, map=reading))
        return plan.decide(given(on(OVERVIEW, seq), tuple(self.senses)))

    def act(self, action: MapSyncAction) -> None:
        if isinstance(action, TapEmpty):
            self.mark = to_world(self.origin, action.cell)
            self.taps.append((self.origin, self.mark))
        elif isinstance(action, MoveCamera) and not self.stuck:
            x = self.origin[0] + round(action.move[0])
            y = self.origin[1] + round(action.move[1])
            bottom = ROWS - 1 - HEIGHT // 2
            self.origin = WorldCell((min(max(x, LEFT), RIGHT), min(max(y, TOP), bottom)))


def planner(device: Device, *missing: tuple[int, int]) -> MapSyncPlanner:
    plan = MapSyncPlanner(
        "stage", 0, device, BATTLE_SIM, BfsUiSearch(BATTLE_SIM), Random(0), camera_room
    )
    boxes = dict.fromkeys(EVERY - device.judgment.unit_cells.keys() - set(missing), BOX)
    plan._terrain = TerrainSurvey(device.judgment, boxes)
    plan._judgment = device.judgment
    return plan


def run(plan: MapSyncPlanner, device: Device, limit: int = 60) -> list[MapSyncAction]:
    """Run the harvest to its end, and return its actions."""
    actions: list[MapSyncAction] = []
    while not plan.finished():
        assert len(actions) < limit, actions[-6:]
        actions.append(device.see(plan))
        device.act(actions[-1])
    return actions


CORNERS = ((0, 0), (19, 0), (0, 11), (19, 11))


@pytest.mark.parametrize("target", [*CORNERS, (9, 0), (0, 6), (19, 6), (9, 11), (9, 6)])
def test_the_harvest_reads_a_missing_cell_from_the_other_side_of_the_map(
    target: WorldCell,
) -> None:
    start = WorldCell((LEFT if target[0] > 9 else RIGHT, TOP if target[1] > 5 else 7))
    device = Device(finished(), start, covered=[(0, 0), (1, 0), (8, 4)])
    plan = planner(device, target)

    run(plan, device)

    assert plan.terrain_boxes[target] == BOX
    assert plan.terrain_unread == {}


def test_a_cell_is_given_up_when_the_camera_does_not_move() -> None:
    device = Device(finished(), WorldCell((6, TOP + 1)), stuck=True)
    plan = planner(device, (9, 0))

    run(plan, device)

    assert plan.terrain_unread == {(9, 0): "no camera place allows a tap"}


def test_the_cells_at_the_borders_come_last() -> None:
    device = Device(finished(), WorldCell((3, TOP + 1)))
    plan = planner(device, (7, 0), (15, 8))

    run(plan, device)

    order = [cell for _, cell in device.taps if cell in {(7, 0), (15, 8)}]
    assert order == [(15, 8), (7, 0)]


def test_a_unit_at_the_edge_of_the_screen_moves_to_where_a_tap_reaches_it() -> None:
    ally = WorldCell((9, 4))
    device = Device(finished(ally), MIDDLE, ally=ally)
    plan = planner(device)

    first = device.see(plan)
    while isinstance(first, TapEmpty):
        device.act(first)
        first = device.see(plan)
    assert first == MoveCamera((0, -1))
    device.act(first)

    assert device.see(plan) == TapAlly(ScreenCell((3, 1)))


def test_a_unit_that_no_camera_place_lets_a_tap_reach_is_given_up() -> None:
    ally = WorldCell((9, 6))
    # The HUD leaves no square with a free square on each side.
    hud = [(x, y) for x in range(WIDTH) for y in (1, 3)]
    device = Device(finished(ally), MIDDLE, covered=hud, ally=ally)
    plan = planner(device)

    run(plan, device)

    assert [gap.reason for gap in plan.gaps[ally]] == ["no camera place allows a tap on the unit"]


def test_a_unit_is_given_up_when_the_camera_does_not_move() -> None:
    ally = WorldCell((9, 4))
    device = Device(finished(ally), MIDDLE, ally=ally, stuck=True)
    plan = planner(device)

    actions = run(plan, device)

    assert [gap.reason for gap in plan.gaps[ally]] == ["no camera place allows a tap on the unit"]
    assert sum(isinstance(a, MoveCamera) for a in actions) == MapSyncPlanner.MAX_UNIT_STALLS


def test_a_cell_outside_the_frame_is_given_up_when_the_camera_does_not_move() -> None:
    target = WorldCell((19, 11))
    device = Device(finished(), WorldCell((0, 0)), stuck=True)
    plan = planner(device, target)

    actions = run(plan, device)

    assert plan.terrain_unread == {target: "no camera place allows a tap"}
    assert sum(isinstance(a, MoveCamera) for a in actions) <= TerrainSurvey.MAX_TRIES


def test_a_unit_outside_the_frame_is_given_up_when_the_camera_does_not_move() -> None:
    ally = WorldCell((19, 11))
    device = Device(finished(ally), WorldCell((0, 0)), ally=ally, stuck=True)
    plan = planner(device)

    actions = run(plan, device)

    assert [gap.reason for gap in plan.gaps[ally]] == ["no camera place allows a tap on the unit"]
    assert sum(isinstance(a, MoveCamera) for a in actions) == MapSyncPlanner.MAX_UNIT_STALLS


def test_a_missing_unit_in_the_frame_is_given_up_after_max_unit_moves() -> None:
    ally = WorldCell((9, 4))
    device = Device(finished(ally), MIDDLE, ally=None)
    plan = planner(device)

    actions = run(plan, device)

    assert [gap.reason for gap in plan.gaps[ally]] == ["no camera place allows a tap on the unit"]
    assert sum(isinstance(a, MoveCamera) for a in actions) == MapSyncPlanner.MAX_UNIT_MOVES


def test_a_locked_unit_outside_unit_places_still_opens_its_panel() -> None:
    enemy = to_world(MIDDLE, ScreenCell((0, 2)))
    judgment = replace(finished(enemy), units={0: MapUnit(False, True, None)})
    device = Device(judgment, MIDDLE)
    plan = planner(device, (9, 6))
    base = frame(MIDDLE)
    edge_enemy = UnitReading(ScreenCell((0, 2)), (1, 1), False, False, True)
    reading = replace(
        base,
        cells={**base.cells, ScreenCell((0, 2)): CellReading.OCCUPIED},
        units=(edge_enemy,),
        enemy_panel=panel(5),
    )

    action = plan.decide(given(on(OVERVIEW, 1.0), (Sensed(still(1.0), OVERVIEW, map=reading),)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__enemy_panel_tap"


def _step_reading(plan: MapSyncPlanner, device: Device, reading: MapReading) -> MapSyncAction:
    seq = float(len(device.senses) + 1)
    device.senses.append(Sensed(still(seq), OVERVIEW, map=reading))
    return plan.decide(given(on(OVERVIEW, seq), tuple(device.senses)))


def test_a_border_move_detects_a_stall_when_origin_jitters_around_the_same_centre() -> None:
    target = WorldCell((9, 0))
    jitter = ((WorldCell((6, TOP + 2)), (4.5, 2.5)), (WorldCell((6, TOP + 1)), (4.5, 3.5)))
    device = Device(finished(), jitter[0][0])
    plan = planner(device, target)
    moves = 0
    for step in range(10):
        if plan.finished():
            break
        origin, centre = jitter[step % 2]
        device.origin = origin
        reading = replace(frame(origin), camera=CameraView(centre, WIDTH, WIDTH, HEIGHT))
        action = _step_reading(plan, device, reading)
        if isinstance(action, MoveCamera):
            moves += 1

    assert plan.terrain_unread == {target: "no camera place allows a tap"}
    assert moves == TerrainSurvey.MAX_TRIES


def _step_to_move(
    plan: MapSyncPlanner,
    device: Device,
    origin: WorldCell,
    centre: tuple[float, float] = (WIDTH / 2, HEIGHT / 2),
) -> MoveCamera:
    device.origin = origin
    base = replace(frame(origin), camera=CameraView(centre, WIDTH, WIDTH, HEIGHT))
    action = _step_reading(plan, device, base)
    while isinstance(action, TapEmpty):
        at = action.cell
        action = _step_reading(plan, device, replace(base, tap_mark=TapMarkReading(at, None)))
    assert isinstance(action, MoveCamera), action
    return action


def test_a_sub_cell_border_move_does_not_burn_an_approach() -> None:
    target = WorldCell((9, 0))
    start = WorldCell((6, TOP + 2))
    device = Device(finished(), start)
    plan = planner(device, target)

    _step_to_move(plan, device, start, (4.5, 2.5))
    _step_to_move(plan, device, start, (4.5, 1.8))
    _step_to_move(plan, device, start, (4.5, 1.8))
    device.origin = WorldCell((6, TOP))
    tap_action = _step_reading(plan, device, frame(device.origin))
    assert tap_action == TapEmpty(to_screen(device.origin, target))
    final = replace(
        frame(device.origin),
        tap_mark=TapMarkReading(to_screen(device.origin, target), (Terrain.GROUND,)),
    )
    _step_reading(plan, device, final)

    assert plan.terrain_boxes[target] == BOX
    assert plan.terrain_unread == {}


def test_starting_another_border_move_from_the_same_origin_is_not_stuck() -> None:
    top_target, left_target = WorldCell((4, 0)), WorldCell((0, 2))
    same_origin = WorldCell((0, TOP + 1))
    device = Device(finished(), same_origin)
    plan = planner(device, top_target, left_target)

    # First border move starts from 'same_origin' and reaches the top border.
    _step_to_move(plan, device, same_origin)
    device.origin = WorldCell((0, TOP))
    action = _step_reading(plan, device, frame(device.origin))
    assert action == TapEmpty(to_screen(device.origin, top_target))
    at = to_screen(device.origin, top_target)
    marked = replace(frame(device.origin), tap_mark=TapMarkReading(at, (Terrain.GROUND,)))

    # Record the top border cell, then start the left border move from the same origin.
    _step_reading(plan, device, marked)
    _step_to_move(plan, device, same_origin)
    # One real stall leaves one retry before reaching the left border.
    _step_to_move(plan, device, same_origin)
    device.origin = WorldCell((LEFT, TOP + 1))
    left_tap = _step_reading(plan, device, frame(device.origin))
    assert left_tap == TapEmpty(to_screen(device.origin, left_target))
    left_at = to_screen(device.origin, left_target)
    _step_reading(
        plan,
        device,
        replace(frame(device.origin), tap_mark=TapMarkReading(left_at, (Terrain.GROUND,))),
    )

    assert plan.terrain_boxes[top_target] == BOX
    assert plan.terrain_boxes[left_target] == BOX
    assert plan.terrain_unread == {}
