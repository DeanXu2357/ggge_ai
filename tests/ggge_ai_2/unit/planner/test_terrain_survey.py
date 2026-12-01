from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from random import Random

import numpy as np
import pytest

from ggge_ai_2.belief.contract import (
    Belief,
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
from ggge_ai_2.mapgeom.contract import (
    Axis,
    CellContent,
    Faction,
    MapCell,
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
    CELL_PIXELS,
    SwipeMap,
    TapAlly,
    TapEmpty,
    TapEnemy,
    UiAction,
)
from ggge_ai_2.planner.map_sync import MapSyncAction, MapSyncPlanner, SurveyDone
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
ENEMY, ALLY = (1, 1), (4, 2)
EVERY = frozenset((x, y) for x in range(COLUMNS) for y in range(ROWS))
PANEL = UnitPanel(
    MechPanel(None, None, 5000, 120, None, None, None),
    PilotPanel(None, None, 30, 40, None, None, None),
)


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
        units={0: MapUnit(False, Faction.ENEMY, brief()), 1: MapUnit(True, None, None)},
        current=None,
    )


def brief() -> UnitBrief:
    name = NameMask(np.zeros((4, 4), np.uint8))
    role = UnitRole.NO_ROLE
    return UnitBrief(role, name, 5000, 120, role, name, 0, 12, PilotState.NORMAL)


@dataclass
class FinishedGeometry(StitchMapGeometry):
    """Give the finished map on the first judgment. The real rule gives the place of a view."""

    calls: int = 0

    def judge(self, views: Sequence[View]) -> MapJudgment | None:
        self.calls += 1
        found = judgment()
        shift = self.locate(found, views[-1], None)
        current = (
            None
            if shift is None
            else frozenset((x + shift[0], y + shift[1]) for x, y in views[-1].cells)
        )
        return replace(found, current=current)

    def placement(self, views: Sequence[View]) -> dict[int, tuple[int, int]]:
        return {index: (0, 0) for index in range(-len(EVERY), len(views))}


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


def survey(missing: set[MapCell], frames: dict[MapCell, Terrain] | None = None) -> MapSyncPlanner:
    """A planner that visited both units. Only the cells in 'missing' have no terrain box, and
    only the units in 'frames' have a terrain. The first sense finishes the map."""
    frames = {ENEMY: AIR, ALLY: SPACE} if frames is None else frames
    plan = MapSyncPlanner("stage", 0, FinishedGeometry(), SIM, BfsUiSearch(SIM), Random(0))
    plan._details[ENEMY] = (page(frames.get(ENEMY)),)
    plan._controlled[ALLY] = page(frames.get(ALLY), FactionLabel.PLAYER)
    known = sorted(EVERY - missing - {ENEMY, ALLY})
    plan._boxes.update((-index, (cell, frozenset({SPACE}))) for index, cell in enumerate(known, 1))
    return plan


def reading(
    top: int = 300,
    left: int = 400,
    origin: MapCell = (0, 0),
    mark: TapMarkReading | None = None,
    borders: frozenset[Edge] = frozenset(Edge),
    locked: bool = False,
) -> MapReading:
    """The view of the map cells from 'origin' to the bottom right. 'top' and 'left' place
    the map cell (0, 0) on the frame."""
    cells = {(x - origin[0], y - origin[1]) for x, y in EVERY if x >= origin[0] and y >= origin[1]}

    def place(cell: tuple[int, int]) -> CellPlace:
        x = left + (cell[0] + origin[0]) * 125
        y = top + (cell[1] + origin[1]) * 125
        corners = ((x, y), (x + 125, y), (x + 125, y + 125), (x, y + 125))
        return CellPlace((x + 62, y + 62), corners)

    units = tuple(
        UnitReading((x - origin[0], y - origin[1]), (1, 1), (x, y) == ALLY, False, hit)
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


def box(cell: tuple[int, int], *terrains: Terrain) -> TapMarkReading:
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

    assert isinstance(action, SwipeMap)
    assert "terrain tap failed" not in [record.getMessage() for record in caplog.records]


def test_a_survey_without_a_missing_terrain_is_done() -> None:
    plan = survey(set())

    assert isinstance(first_tap(plan, reading()), SurveyDone)
    assert plan.finished()


def test_the_cells_are_tapped_row_by_row() -> None:
    plan = survey({(3, 0), (2, 2), (5, 0)})

    assert first_tap(plan, reading()) == TapEmpty((3, 0))
    second = plan.decide(belief(sensed(1, reading()), sensed(2, reading(mark=box((3, 0), AIR)))))

    assert second == TapEmpty((5, 0))


def test_the_box_of_the_tapped_cell_is_recorded_with_every_terrain() -> None:
    plan = survey({(3, 0)})
    first_tap(plan, reading())

    done = plan.decide(
        belief(sensed(1, reading()), sensed(2, reading(mark=box((3, 0), AIR, GROUND))))
    )

    assert isinstance(done, SurveyDone)
    assert plan.terrain_boxes[(3, 0)] == {AIR, GROUND}
    assert plan.terrain_unread == {}


def test_a_mark_on_another_cell_records_nothing() -> None:
    plan = survey({(3, 0)})
    first_tap(plan, reading())

    plan.decide(belief(sensed(1, reading()), sensed(2, reading(mark=box((2, 0), AIR)))))

    assert (3, 0) not in plan.terrain_boxes


def test_a_camera_that_moved_after_the_tap_records_nothing() -> None:
    plan = survey({(3, 0)})
    first_tap(plan, reading())

    moved = reading(left=460, mark=box((3, 0), AIR))
    plan.decide(belief(sensed(1, reading()), sensed(2, moved)))

    assert (3, 0) not in plan.terrain_boxes


def test_a_view_origin_that_moves_under_a_still_camera_keeps_the_cell() -> None:
    plan = survey({(3, 1)})
    first_tap(plan, reading())

    # The first column is hidden now, so the view cell of (3, 1) is (2, 1).
    shifted = reading(origin=(1, 0), mark=box((2, 1), GROUND))
    plan.decide(belief(sensed(1, reading()), sensed(2, shifted)))

    assert plan.terrain_boxes[(3, 1)] == {GROUND}


def test_a_failed_cell_is_tried_from_another_camera_place_then_given_up() -> None:
    plan = survey({(3, 1)})
    first_tap(plan, reading())
    senses = [sensed(1, reading()), sensed(2, reading(mark=box((3, 1))))]

    # The same camera place does not get a second tap on the cell.
    again = plan.decide(belief(*senses))
    assert again != TapEmpty((3, 1))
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


@pytest.mark.parametrize(
    "start",
    [reading(top=40), reading(left=-100), reading(left=2300)],
    ids=["above_the_frame", "left_edge", "right_edge"],
)
def test_a_cell_whose_box_does_not_fit_gets_no_try(
    start: MapReading, caplog: pytest.LogCaptureFixture
) -> None:
    assert_only_a_mark_tap(survey({(0, 0)}), start, caplog)


@pytest.mark.parametrize("left", [1105, 1900], ids=["objective_text", "buttons"])
def test_a_cell_whose_box_is_under_the_hud_gets_no_try(
    left: int, caplog: pytest.LogCaptureFixture
) -> None:
    assert_only_a_mark_tap(survey({(0, 0)}), reading(top=155, left=left), caplog)


def test_a_cell_at_the_row_of_the_ruled_frame_is_tapped() -> None:
    assert first_tap(survey({(3, 0)}), reading(top=99)) == TapEmpty((3, 0))


def without(start: MapReading, *cells: tuple[int, int]) -> MapReading:
    """The view when the HUD or the frame edge takes 'cells' out of the map region."""
    return replace(
        start, cells={cell: seen for cell, seen in start.cells.items() if cell not in cells}
    )


# The map cell (3, 2) has its top edge at the row 'top' + 250. The cell above it can be outside
# the region at each row.
@pytest.mark.parametrize("top", [300, -60, -150], ids=["low", "row_190", "row_100"])
def test_a_cell_under_a_hidden_cell_of_the_map_gets_no_try(
    top: int, caplog: pytest.LogCaptureFixture
) -> None:
    start = without(reading(top=top), (3, 1))

    assert_only_a_mark_tap(survey({(3, 2)}), start, caplog)


def test_the_camera_first_moves_up_to_show_the_cell_above_the_target() -> None:
    # The target (3, 2) is below the middle row of the view, so a move toward it goes down.
    start = without(reading(), (3, 1))
    plan = survey({(3, 2)})
    senses = [sensed(1, start)]
    swipes: list[SwipeMap] = []
    for at in range(2, 8):
        action = plan.decide(belief(*senses))
        if isinstance(action, SwipeMap):
            swipes.append(action)
        mark = box(action.cell) if isinstance(action, TapEmpty) else None
        senses.append(sensed(at, replace(start, tap_mark=mark)))
        if len(swipes) == 2:
            break

    # The finger moves down one cell, so the camera moves up. The camera does not move in this
    # test, so the second approach moves toward the target.
    first, second = swipes
    assert first.end[0] == first.start[0]
    assert first.end[1] - first.start[1] == CELL_PIXELS
    assert second.end[1] < second.start[1]


def test_a_cell_under_a_readable_cell_is_tapped() -> None:
    assert first_tap(survey({(3, 2)}), reading(top=-60)) == TapEmpty((3, 2))


def test_a_mark_tap_that_shows_a_box_records_it() -> None:
    plan = survey({(0, 0)})
    start = reading(left=-100)
    mark = first_tap(plan, start)
    assert mark == TapEmpty((0, 0))
    seen = replace(start, tap_mark=box((0, 0), GROUND))
    plan.decide(belief(sensed(1, start), sensed(2, seen)))

    assert plan.terrain_boxes[(0, 0)] == {GROUND}


def test_a_view_without_a_known_place_gets_no_tap() -> None:
    lost = replace(reading(borders=frozenset()), cells={(0, 0): CellReading.EMPTY})

    assert isinstance(first_tap(survey({(3, 0)}), lost), SwipeMap)


def test_swipes_without_a_new_terrain_end_the_survey_with_the_reasons() -> None:
    plan = survey({(0, 0), (3, 0)})
    lost = replace(reading(borders=frozenset()), cells={(0, 0): CellReading.EMPTY})
    senses: list[Sensed] = []
    actions: list[MapSyncAction] = []
    for at in range(1, 7):
        senses.append(sensed(at, lost))
        actions.append(plan.decide(belief(*senses)))

    assert [type(action) for action in actions] == [SwipeMap] * 5 + [SurveyDone]
    assert plan.terrain_unread.keys() == {(0, 0), (3, 0)}
    assert plan.finished()


def test_a_unit_that_the_player_controls_gets_a_visit_from_its_menu() -> None:
    plan = survey(set(), {ENEMY: AIR})

    assert first_tap(plan, reading()) == TapAlly(ALLY)


def test_another_unit_is_locked_then_its_panel_is_pressed() -> None:
    plan = survey(set(), {ALLY: SPACE})

    assert first_tap(plan, reading()) == TapEnemy(ENEMY)
    press = plan.decide(belief(sensed(1, reading()), sensed(2, reading(locked=True))))

    assert isinstance(press, UiAction)
    assert press.operation.name == "player_phase_overview__enemy_panel_tap"


def test_the_blue_frame_of_a_visit_gives_the_terrain_of_the_unit() -> None:
    plan = survey(set(), {ALLY: SPACE})
    first_tap(plan, reading())
    senses = [sensed(1, reading()), sensed(2, reading(locked=True))]
    plan.decide(belief(*senses))
    found = page(AIR)
    senses.append(Sensed(StillWindow(2.5, 3.0, 3), UiScreen.UNIT_DETAIL_SUMMARY, detail=found))
    close = plan.decide(belief(*senses))
    senses.append(sensed(4, reading()))
    done = plan.decide(belief(*senses))

    assert isinstance(close, UiAction) and close.operation.name == "unit_detail_summary__close"
    assert isinstance(done, SurveyDone)
    assert plan.unit_terrain[ENEMY] is AIR
    assert plan.details[ENEMY][-1] is found


def test_after_a_tap_on_a_unit_the_place_of_the_view_is_found_again() -> None:
    plan = survey({(3, 0)}, {ALLY: SPACE})
    assert first_tap(plan, reading()) == TapEnemy(ENEMY)

    # The camera moved by one whole column, so the cells are on the same places of the frame.
    # Only the content and the borders of the view show the move. With the old place, the
    # enemy is on no unit of the map, and the survey taps a wrong empty cell.
    moved = reading(left=275, origin=(1, 0), borders=frozenset(Edge) - {Edge.LEFT})
    second = plan.decide(belief(sensed(1, reading()), sensed(2, moved)))

    assert second == TapEnemy((ENEMY[0] - 1, ENEMY[1]))


def test_after_the_map_is_finished_the_planner_joins_no_view() -> None:
    plan = survey({(3, 0), (5, 0)})
    geometry = plan.geometry
    assert isinstance(geometry, FinishedGeometry)
    first_tap(plan, reading())

    plan.decide(belief(sensed(1, reading()), sensed(2, reading(mark=box((3, 0), AIR)))))

    assert geometry.calls == 1
    assert len(plan.views) == 1


def test_a_view_of_the_fixed_map_updates_only_the_current_range() -> None:
    plan = survey({(3, 0), (5, 0)})
    first_tap(plan, reading())
    before = plan.judgment

    moved = reading(origin=(1, 0), mark=box((2, 0), AIR))
    plan.decide(belief(sensed(1, reading()), sensed(2, moved)))

    assert before is not None and plan.judgment is not None
    assert plan.judgment.current == frozenset(cell for cell in EVERY if cell[0] >= 1)
    assert replace(plan.judgment, current=None) == replace(before, current=None)


def test_a_unit_that_the_first_visit_missed_gets_two_more_visits() -> None:
    plan = survey(set(), {ENEMY: AIR})
    senses: list[Sensed] = []
    taps = 0
    for at in range(1, 40):
        # The senses are 5 s apart, so each tap that opens nothing misses its deadline.
        window = StillWindow(at * 5 - 0.5, at * 5.0, at)
        senses.append(Sensed(window, OVERVIEW, map=reading()))
        taps += isinstance(plan.decide(belief(*senses)), TapAlly)
        if plan.finished():
            break

    assert taps == 2
    assert plan.terrain_unread == {ALLY: "no blue frame on the summary page"}


def visit_our_unit_again(
    plan: MapSyncPlanner, found: UnitDetailReading | None
) -> UnitDetailReading:
    """Let the terrain step visit our unit, whose full first visit read no blue frame. The
    visit opens the summary page 'found', or no page. Return the page of the first visit."""
    first = page(None, FactionLabel.PLAYER)
    plan._details[ALLY] = (first,)
    plan._controlled[ALLY] = first
    senses = [sensed(1, reading())]
    assert isinstance(plan.decide(belief(*senses)), TapAlly)
    menu, summary = UiScreen.SELECT_ACTION_IN_BATTLE, UiScreen.UNIT_DETAIL_SUMMARY
    steps = [(menu, None), (summary, found), (menu, None)] if found else [(menu, None)] * 3
    for at, (screen, detail) in enumerate(steps, 2):
        # The menu senses are 30 s apart, so each press that opens nothing misses its deadline.
        window = StillWindow(at * 30 - 0.5, at * 30.0, at)
        senses.append(Sensed(window, screen, detail=detail))
        plan.decide(belief(*senses))
    senses.append(Sensed(StillWindow(199.5, 200.0, 9), OVERVIEW, map=reading()))
    plan.decide(belief(*senses))
    return first


def test_a_terrain_visit_that_reads_nothing_keeps_the_first_visit_of_our_unit() -> None:
    plan = survey(set(), {ENEMY: AIR})

    first = visit_our_unit_again(plan, None)

    assert plan.details[ALLY] == (first,)
    assert plan.controlled[ALLY] is first
    assert ALLY not in plan.unit_terrain


def test_a_terrain_visit_gives_the_terrain_of_our_unit_and_keeps_its_first_pages() -> None:
    plan = survey(set(), {ENEMY: AIR})

    first = visit_our_unit_again(plan, page(SPACE, FactionLabel.PLAYER))

    assert plan.unit_terrain[ALLY] is SPACE
    assert plan.details[ALLY] == (first,)
