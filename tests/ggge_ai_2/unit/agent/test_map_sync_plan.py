from __future__ import annotations

import logging
from dataclasses import replace
from pathlib import Path
from random import Random

import numpy as np
import pytest

from ggge_ai_2.actuator.contract import Swipe, Tap
from ggge_ai_2.agent.contract import Step, UnreachableGoal
from ggge_ai_2.agent.map_swipe import CELL_PIXELS, SWIPE_CENTRE
from ggge_ai_2.agent.map_sync_plan import WAIT, MapSyncPlan
from ggge_ai_2.belief.contract import (
    Belief,
    CameraView,
    CellPlace,
    CellReading,
    Edge,
    MapReading,
    MechPanel,
    NameTemplate,
    PanelIcon,
    PilotPanel,
    PilotState,
    Sensed,
    TapMarkReading,
    Terrain,
    UiBasis,
    UiSource,
    UnitPanel,
    UnitReading,
)
from ggge_ai_2.belief.decisions import MoveCameraIntent, TapEmptyIntent, TapEnemyIntent
from ggge_ai_2.cells import ScreenCell
from ggge_ai_2.mapgeom.stitch import StitchMapGeometry
from ggge_ai_2.planner.map_moves import MoveCamera
from ggge_ai_2.planner.map_sync import MapSyncAction, MapSyncPlanner
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisim.chart_sim import ChartUiSim
from ggge_ai_2.uisim.contract import UiScreen, UiState, UiUnitList
from ggge_ai_2.uisim.stages import load_chart
from tests.ggge_ai_2.fakes.domain import FakeDomain

REAL_STAGES = Path(__file__).resolve().parents[4] / "assets" / "ui_stages" / "stages.json"
BATTLE_SIM = ChartUiSim(load_chart(REAL_STAGES))
SCREEN = (2340, 1080)
STAGE = "story-1-1-hard"
OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW


def still(at: float) -> StillWindow:
    return StillWindow(at - 0.5, at, int(at))


def on(screen: UiScreen, at: float) -> Belief:
    return Belief(
        UiState(screen),
        UiBasis(UiSource.SEEN, int(at)),
        FakeDomain(),
        history=(Sensed(still(at), screen),),
    )


def given(belief: Belief, senses: tuple[Sensed, ...]) -> Belief:
    (current,) = belief.history
    if senses and senses[-1].still == current.still:
        return replace(belief, history=senses)
    return replace(belief, history=(*senses, current))


def unit(
    pos: ScreenCell, controllable: bool | None = False, enemy_selected: bool = False
) -> UnitReading:
    return UnitReading(pos, (1, 1), controllable, False, enemy_selected)


def panel(seed: int) -> UnitPanel:
    def mask(offset: int) -> NameTemplate:
        rng = np.random.default_rng(seed + offset)
        return NameTemplate(rng.integers(0, 2, (14, 60), np.uint8) * 255)

    return UnitPanel(
        MechPanel(PanelIcon.RED, mask(0), 5000, 120, None, None, None),
        PilotPanel(PanelIcon.GRAY, mask(100), 30, 40, PilotState.STRONG, None, None),
    )


def cell_center(cell: ScreenCell) -> tuple[int, int]:
    return (300 + cell[0] * 125, 250 + cell[1] * 125)


def board(
    width: int,
    height: int,
    units: tuple[UnitReading, ...] = (),
    borders: frozenset[Edge] = frozenset({Edge.LEFT, Edge.TOP}),
    enemy_panel: UnitPanel | None = None,
    with_places: bool = True,
) -> MapReading:
    cells = {ScreenCell((x, y)): CellReading.EMPTY for x in range(width) for y in range(height)}
    for item in units:
        cells[item.pos] = CellReading.OCCUPIED
    places = (
        {cell: CellPlace(cell_center(cell), ((0, 0), (0, 0), (0, 0), (0, 0))) for cell in cells}
        if with_places
        else {}
    )
    camera = CameraView((width / 2, height / 2), width, width, height)
    return MapReading(cells, borders, units, {}, places, None, enemy_panel, camera)


def sync_plan() -> MapSyncPlan:
    planner = MapSyncPlanner(
        STAGE,
        0,
        StitchMapGeometry(),
        BATTLE_SIM,
        BfsUiSearch(BATTLE_SIM),
        Random(0),
        lambda latest: {},
    )
    return MapSyncPlan(planner, BATTLE_SIM, SCREEN)


def test_translates_ui_action_into_an_operation_step():
    belief = replace(on(OVERVIEW, 1.0), ui=UiState(OVERVIEW, unit_list=UiUnitList.OPEN))
    sensed = Sensed(still(1.0), OVERVIEW, map=board(4, 3, (unit(ScreenCell((1, 1))),)))

    step = sync_plan().next(given(belief, (sensed,)))

    assert step.name == "player_phase_overview__unit_list"
    assert [expected.ui for expected in step.expected] == [
        UiState(OVERVIEW, unit_list=UiUnitList.CLOSED)
    ]


def test_translates_enemy_tap_into_a_tap_on_the_cell_center():
    belief = given(
        on(OVERVIEW, 1.0),
        (Sensed(still(1.0), OVERVIEW, map=board(4, 3, (unit(ScreenCell((1, 1))),))),),
    )

    step = sync_plan().next(belief)

    assert (step.name, step.gesture) == ("map_sync_tap_enemy", Tap(cell_center(ScreenCell((1, 1)))))
    assert (step.deadline, step.expected) == (MapSyncPlan.TAP_DEADLINE, (belief,))


def test_untappable_cell_logs_and_sends_nothing(caplog: pytest.LogCaptureFixture):
    caplog.set_level(logging.INFO, logger="ggge_ai_2.agent.map_sync_plan")
    belief = given(
        on(OVERVIEW, 1.0),
        (
            Sensed(
                still(1.0),
                OVERVIEW,
                map=board(4, 3, (unit(ScreenCell((1, 1))),), with_places=False),
            ),
        ),
    )

    step = sync_plan().next(belief)

    assert step == Step(
        "map_sync_tap_enemy", None, (), 0.0, (), intent=TapEnemyIntent(ScreenCell((1, 1)))
    )
    [record] = [r for r in caplog.records if r.getMessage() == "cell not tappable"]
    assert record.__dict__["step"] == "map_sync_tap_enemy"
    assert record.__dict__["cell"] == (1, 1)


def test_translates_empty_tap_and_swipe_into_steps():
    plan = sync_plan()
    start = board(
        6,
        3,
        (unit(ScreenCell((0, 0)), True), unit(ScreenCell((2, 2)), True)),
        frozenset({Edge.LEFT}),
    )
    first = given(on(OVERVIEW, 1.0), (Sensed(still(1.0), OVERVIEW, map=start),))

    tap = plan.next(first)
    assert tap.name == "map_sync_tap_empty"
    assert isinstance(tap.gesture, Tap)
    assert (tap.deadline, tap.expected) == (MapSyncPlan.TAP_DEADLINE, (first,))
    tapped_cell = next(
        cell for cell, place in start.places.items() if place.center == tap.gesture.point
    )
    assert tap.intent == TapEmptyIntent(tapped_cell)

    marked = replace(start, tap_mark=TapMarkReading(tapped_cell, None))
    second = given(
        on(OVERVIEW, 2.0),
        (Sensed(still(1.0), OVERVIEW, map=start), Sensed(still(2.0), OVERVIEW, map=marked)),
    )
    swipe = plan.next(second)
    assert swipe.name == "map_sync_swipe"
    assert isinstance(swipe.gesture, Swipe)
    assert (swipe.deadline, swipe.expected) == (MapSyncPlan.SWIPE_DEADLINE, (second,))


class MovesRight(MapSyncPlanner):
    """A planner that moves the camera one column to the right."""

    def decide(self, belief: Belief) -> MapSyncAction:
        return MoveCamera((1, 0))


def moves_right() -> MapSyncPlan:
    planner = MovesRight(
        STAGE,
        0,
        StitchMapGeometry(),
        BATTLE_SIM,
        BfsUiSearch(BATTLE_SIM),
        Random(0),
        lambda latest: {},
    )
    return MapSyncPlan(planner, BATTLE_SIM, SCREEN)


def test_translates_a_camera_move_into_a_swipe_from_an_empty_cell():
    start = board(6, 3, (unit(ScreenCell((2, 1))),))
    belief = given(on(OVERVIEW, 1.0), (Sensed(still(1.0), OVERVIEW, map=start),))

    step = moves_right().next(belief)

    assert step.name == "map_sync_swipe"
    assert isinstance(step.gesture, Swipe)
    empty = {place.center for cell, place in start.places.items() if cell != (2, 1)}
    assert step.gesture.start in empty
    # The camera moves right, so the finger moves left by one cell.
    drag = (
        step.gesture.end[0] - step.gesture.start[0],
        step.gesture.end[1] - step.gesture.start[1],
    )
    assert drag == (-CELL_PIXELS, 0)
    assert (step.deadline, step.expected) == (MapSyncPlan.SWIPE_DEADLINE, (belief,))


def test_a_camera_move_without_a_safe_swipe_logs_and_sends_nothing(
    caplog: pytest.LogCaptureFixture,
):
    caplog.set_level(logging.INFO, logger="ggge_ai_2.agent.map_sync_plan")
    # The only cell holds a unit and covers the middle of the swipe area, so a swipe would start
    # on the unit.
    x, y = SWIPE_CENTRE
    corners = ((x - 60, y - 60), (x + 60, y - 60), (x + 60, y + 60), (x - 60, y + 60))
    unit_only = MapReading(
        {ScreenCell((0, 0)): CellReading.OCCUPIED},
        frozenset(),
        (unit(ScreenCell((0, 0))),),
        {},
        {ScreenCell((0, 0)): CellPlace(SWIPE_CENTRE, corners)},
        None,
        None,
        CameraView((0.5, 0.5), 1.0, 1.0, 1.0),
    )
    belief = given(on(OVERVIEW, 1.0), (Sensed(still(1.0), OVERVIEW, map=unit_only),))

    step = moves_right().next(belief)

    assert step == Step("map_sync_swipe", None, (), 0.0, (), intent=MoveCameraIntent((1, 0)))
    [record] = [r for r in caplog.records if r.getMessage() == "no valid map swipe"]
    assert record.__dict__["move"] == (1, 0)


def test_translates_wait_and_survey_done_into_wait_step_and_marks_plan_invalid():
    plan = sync_plan()
    first = on(OVERVIEW, 1.0)
    assert plan.next(first) == WAIT
    assert plan.still_valid(first)

    done = board(4, 3, (), frozenset(Edge))
    boxes = tuple(
        Sensed(
            still(float(at)),
            OVERVIEW,
            map=replace(done, tap_mark=TapMarkReading(cell, (Terrain.SPACE,))),
        )
        for at, cell in enumerate(sorted(done.cells), 2)
    )
    last = boxes[-1].still.until
    belief = given(on(OVERVIEW, last), (*first.history, *boxes))
    assert plan.next(belief) == WAIT
    assert plan.finished()
    assert not plan.still_valid(belief)


def test_raises_unreachable_goal_when_planner_returns_unreachable():
    with pytest.raises(UnreachableGoal) as raised:
        sync_plan().next(on(UiScreen.STORY_STAGE_LIST, 1.0))

    assert raised.value.goal is OVERVIEW


def test_next_is_traced_at_debug_level(caplog: pytest.LogCaptureFixture):
    with caplog.at_level(logging.DEBUG, logger="ggge_ai_2.agent.trace"):
        sync_plan().next(on(OVERVIEW, 1.0))

    messages = [record.getMessage() for record in caplog.records]
    assert messages == ["plan input", "plan output"]
