from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from random import Random

import numpy as np
import pytest

from ggge_ai_2.belief.contract import (
    Belief,
    CellPlace,
    CellReading,
    Edge,
    MapReading,
    MechPanel,
    NameTemplate,
    PanelIcon,
    Phase,
    PilotPanel,
    Sensed,
    TapMarkReading,
    UiBasis,
    UiSource,
    UnitDetailReading,
    UnitPanel,
    UnitReading,
)
from ggge_ai_2.belief.contract import PilotState as PanelPilotState
from ggge_ai_2.mapgeom.contract import (
    CellSeen,
    PilotState,
    Side,
    TapMark,
    UnitRole,
    ViewPhase,
    ViewUnit,
)
from ggge_ai_2.mapgeom.stitch import StitchMapGeometry
from ggge_ai_2.planner.map_sync import (
    MapSyncAction,
    MapSyncPlanner,
    SurveyDone,
    SwipeMap,
    TapAlly,
    TapEmpty,
    TapEnemy,
    UiAction,
    Wait,
    view_of,
)
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisearch.contract import Unreachable
from ggge_ai_2.uisim.chart_sim import ChartUiSim
from ggge_ai_2.uisim.contract import UiScreen, UiState, UiUnitList
from ggge_ai_2.uisim.stages import load_chart
from tests.ggge_ai_2.fakes.domain import FakeDomain

REAL_STAGES = Path(__file__).resolve().parents[4] / "assets" / "ui_stages" / "stages.json"
BATTLE_SIM = ChartUiSim(load_chart(REAL_STAGES))
STAGE = "story-1-1-hard"
OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW


def name(seed: int) -> NameTemplate:
    return NameTemplate(np.random.default_rng(seed).integers(0, 2, (14, 60), np.uint8) * 255)


def panel(seed: int, hp: int = 5000) -> UnitPanel:
    return UnitPanel(
        MechPanel(PanelIcon.RED, name(seed), hp, 120, None, None, None),
        PilotPanel(PanelIcon.GRAY, name(seed + 1000), 30, 40, PanelPilotState.STRONG, None, None),
    )


def unit(
    pos: tuple[int, int],
    controllable: bool | None = False,
    selected: bool = False,
    enemy_selected: bool = False,
    cropped: bool = False,
) -> UnitReading:
    return UnitReading(pos, (1, 1), controllable, selected, enemy_selected, cropped)


def record(item: MapReading) -> Sensed:
    return Sensed(still(1.0), map=item)


def reading(
    units: tuple[UnitReading, ...] = (),
    panel_right: UnitPanel | None = None,
    panel_left: UnitPanel | None = None,
    width: int = 4,
) -> MapReading:
    cells = {(x, y): CellReading.EMPTY for x in range(width) for y in range(3)}
    for item in units:
        cells[item.pos] = CellReading.OCCUPIED
    cells[(3, 2)] = CellReading.UNREADABLE
    return MapReading(
        cells, frozenset({Edge.LEFT, Edge.TOP}), units, {}, {}, panel_right, panel_left
    )


def test_a_view_keeps_the_cells_the_borders_the_phase_and_the_turn_of_the_record():
    view = view_of(Sensed(still(1.0), phase=Phase.PLAYER, turn=1, map=reading()), STAGE)

    assert (view.stage, view.turn, view.phase) == (STAGE, 1, ViewPhase.PLAYER)
    assert view.borders == frozenset({Side.LEFT, Side.TOP})
    assert view.cells[(0, 0)] is CellSeen.EMPTY
    assert view.cells[(3, 2)] is CellSeen.UNREADABLE
    assert len(view.cells) == 12
    assert view.tap_mark is None


def test_the_left_panel_goes_to_the_enemy_selected_unit_as_an_attackable_brief():
    enemy = panel(1)
    view = view_of(
        record(reading((unit((1, 1), enemy_selected=True), unit((2, 0))), None, enemy)), STAGE
    )

    selected, other = view.units
    assert (selected.pos, selected.attackable) == ((1, 1), True)
    assert selected.brief is not None
    assert (selected.brief.mech_role, selected.brief.hp, selected.brief.en) == (
        UnitRole.ATTACK,
        5000,
        120,
    )
    assert (selected.brief.pilot_role, selected.brief.mp, selected.brief.mp_max) == (
        UnitRole.NO_ROLE,
        30,
        40,
    )
    assert selected.brief.state is PilotState.STRONG
    assert selected.brief.mech_name is not None and enemy.mech.name is not None
    assert selected.brief.mech_name.mask is enemy.mech.name.mask
    assert other == ViewUnit((2, 0), (1, 1), False, None, None)


def test_the_right_panel_goes_to_the_selected_unit_as_a_unit_that_cannot_be_attacked():
    view = view_of(
        record(reading((unit((0, 1), controllable=True, selected=True),), panel(2))), STAGE
    )

    [selected] = view.units
    assert selected.attackable is False
    assert selected.brief is not None and selected.brief.hp == 5000


def test_a_view_leaves_out_a_unit_that_the_frame_cuts():
    view = view_of(record(reading((unit((2, 0)), unit((0, 1), cropped=True)))), STAGE)

    assert view.units == (ViewUnit((2, 0), (1, 1), False, None, None),)


def test_the_cells_of_a_cut_large_unit_are_no_evidence():
    large = UnitReading((0, 0), (2, 2), False, False, False, True)
    start = reading((large,))
    cells = {**start.cells, **{cell: CellReading.OCCUPIED for cell in ((1, 0), (0, 1), (1, 1))}}

    view = view_of(record(replace(start, cells=cells)), STAGE)

    assert view.units == ()
    assert {view.cells[cell] for cell in ((0, 0), (1, 0), (0, 1), (1, 1))} == {CellSeen.UNREADABLE}
    assert view.cells[(2, 0)] is CellSeen.EMPTY


def test_the_cells_of_a_whole_large_unit_and_of_a_cut_small_unit_stay_evidence():
    large = UnitReading((0, 0), (2, 1), False, False, False, False)
    small = unit((3, 1), cropped=True)
    start = reading((large, small))

    view = view_of(record(start), STAGE)

    assert view.cells[(0, 0)] is CellSeen.OCCUPIED
    assert view.cells[(3, 1)] is CellSeen.OCCUPIED


def test_a_panel_without_its_unit_on_the_map_is_dropped():
    view = view_of(record(reading((unit((2, 0)),), None, panel(3))), STAGE)

    assert view.units == (ViewUnit((2, 0), (1, 1), False, None, None),)


def still(at: float) -> StillWindow:
    return StillWindow(at - 0.5, at, int(at))


def on(screen: UiScreen, at: float) -> Belief:
    return Belief(
        UiState(screen),
        UiBasis(UiSource.SEEN, int(at)),
        FakeDomain(),
        history=(Sensed(still(at), screen),),
    )


def history(
    *readings: tuple[float, MapReading],
    details: tuple[tuple[float, UnitDetailReading], ...] = (),
) -> tuple[Sensed, ...]:
    senses = [Sensed(still(at), OVERVIEW, map=item) for at, item in readings]
    senses.extend(Sensed(still(at), detail=item) for at, item in details)
    return tuple(sorted(senses, key=lambda sensed: sensed.still.frame_seq))


def given(belief: Belief, history: tuple[Sensed, ...]) -> Belief:
    """Put the senses before the current sense of the belief. A sense of the same frame takes
    its place."""
    (current,) = belief.history
    if history and history[-1].still == current.still:
        return replace(belief, history=(*history[:-1], replace(history[-1], screen=current.screen)))
    return replace(belief, history=(*history, current))


class MockRandom(Random):
    def __init__(self, pick: Callable[[int, int], int]) -> None:
        super().__init__()
        self.pick = pick

    def randint(self, a: int, b: int) -> int:
        return self.pick(a, b)


def planner(start: int = 0, rng: Random | None = None) -> MapSyncPlanner:
    return MapSyncPlanner(
        STAGE,
        start,
        StitchMapGeometry(),
        BATTLE_SIM,
        BfsUiSearch(BATTLE_SIM),
        rng or Random(),
    )


def board(
    width: int,
    height: int,
    units: tuple[UnitReading, ...] = (),
    borders: frozenset[Edge] = frozenset(),
    unreadable: tuple[tuple[int, int], ...] = (),
    enemy_panel: UnitPanel | None = None,
) -> MapReading:
    cells = {(x, y): CellReading.EMPTY for x in range(width) for y in range(height)}
    for item in units:
        cells[item.pos] = CellReading.OCCUPIED
    for cell in unreadable:
        cells[cell] = CellReading.UNREADABLE
    return MapReading(cells, borders, units, {}, {}, None, enemy_panel)


def swipe_of(action: MapSyncAction) -> tuple[int, int]:
    assert isinstance(action, SwipeMap)
    (start_x, start_y), (end_x, end_y) = action.start, action.end
    return end_x - start_x, end_y - start_y


def survey_swipe(plan: MapSyncPlanner, *readings: tuple[float, MapReading]) -> MapSyncAction:
    """Return the swipe of the planner. A tap on an empty cell before it gets its mark."""
    at = readings[-1][0]
    action = plan.decide(given(on(OVERVIEW, at), history(*readings)))
    if not isinstance(action, TapEmpty):
        return action
    marked = replace(readings[-1][1], tap_mark=TapMarkReading(action.cell, None))
    return plan.decide(given(on(OVERVIEW, at + 1), history(*readings, (at + 1, marked))))


def full_map(units: tuple[UnitReading, ...], enemy_panel: UnitPanel | None) -> MapReading:
    cells = {(x, y): CellReading.EMPTY for x in range(4) for y in range(3)}
    for item in units:
        cells[item.pos] = CellReading.OCCUPIED
    borders = frozenset(Edge)
    return MapReading(cells, borders, units, {}, {}, None, enemy_panel)


def test_on_another_screen_the_planner_goes_back_to_the_overview():
    action = planner().decide(given(on(UiScreen.SELECT_ACTION_IN_BATTLE, 1.0), history()))

    assert isinstance(action, UiAction)
    assert action.operation.name == "select_action_in_battle__back"


def test_on_the_overview_the_planner_closes_an_open_unit_list_first():
    belief = on(OVERVIEW, 1.0)
    belief = replace(belief, ui=UiState(OVERVIEW, unit_list=UiUnitList.OPEN))

    action = planner().decide(given(belief, history((1.0, reading((unit((1, 1)),))))))

    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__unit_list"
    assert [outcome.then for outcome in action.operation.outcomes] == [
        UiState(OVERVIEW, unit_list=UiUnitList.CLOSED)
    ]


def test_with_the_unit_list_closed_the_planner_surveys_the_map():
    belief = on(OVERVIEW, 1.0)
    belief = replace(belief, ui=UiState(OVERVIEW, unit_list=UiUnitList.CLOSED))

    action = planner().decide(given(belief, history((1.0, reading((unit((1, 1)),))))))

    assert action == TapEnemy((1, 1))


def test_without_a_reading_of_this_cycle_the_planner_waits():
    action = planner().decide(given(on(OVERVIEW, 2.0), history((1.0, reading((unit((1, 1)),))))))

    assert action == Wait()


def test_the_planner_taps_a_visible_enemy_without_a_brief():
    belief = given(on(OVERVIEW, 1.0), history((1.0, reading((unit((1, 1)),)))))

    action = planner().decide(belief)

    assert action == TapEnemy((1, 1))


def test_the_planner_does_not_tap_a_unit_that_it_controls():
    ally = unit((1, 1), controllable=True)
    action = planner().decide(given(on(OVERVIEW, 1.0), history((1.0, reading((ally,))))))

    assert not isinstance(action, TapEnemy)


def test_the_planner_does_not_tap_a_unit_that_the_frame_cuts():
    cut = unit((1, 1), cropped=True)
    action = planner().decide(given(on(OVERVIEW, 1.0), history((1.0, reading((cut,))))))

    assert not isinstance(action, TapEnemy)


def test_the_planner_taps_the_enemy_again_while_its_panel_has_not_shown():
    plan = planner()
    # The shape join needs 12 overlapping cells and 2 occupied cells.
    units = (unit((1, 1)), unit((2, 0), True))
    first = (1.0, reading(units, width=5))
    plan.decide(given(on(OVERVIEW, 1.0), history(first)))

    action = plan.decide(given(on(OVERVIEW, 2.0), history(first, (2.0, reading(units, width=5)))))

    assert action == TapEnemy((1, 1))


def test_with_every_visible_enemy_known_the_planner_swipes_toward_an_open_side():
    known = reading((unit((1, 1), enemy_selected=True),), None, panel(4))

    action = survey_swipe(planner(), (1.0, known))

    assert isinstance(action, SwipeMap)
    (start_x, start_y), (end_x, end_y) = action.start, action.end
    assert end_x < start_x
    assert end_y == start_y


def test_a_survey_with_both_axes_closed_and_every_enemy_known_needs_the_unit_details():
    done = full_map((unit((1, 1), enemy_selected=True), unit((2, 0), True)), panel(5))

    plan, belief = planner(), given(on(OVERVIEW, 1.0), history((1.0, done)))
    action = plan.decide(belief)

    assert not isinstance(action, SurveyDone)
    assert not plan.finished()


def test_a_survey_with_an_enemy_without_a_brief_is_not_finished():
    open_enemy = full_map((unit((1, 1), enemy_selected=True), unit((3, 2))), panel(6))

    plan, belief = planner(), given(on(OVERVIEW, 1.0), history((1.0, open_enemy)))
    plan.decide(belief)

    assert not plan.finished()


def test_a_survey_with_a_unit_of_unknown_control_is_not_finished():
    unknown = full_map((unit((1, 1), enemy_selected=True), unit((3, 2), None)), panel(7))

    plan, belief = planner(), given(on(OVERVIEW, 1.0), history((1.0, unknown)))
    plan.decide(belief)

    assert not plan.finished()


def test_in_the_enemy_turn_the_planner_waits_for_the_game_to_reach_the_overview():
    action = planner().decide(given(on(UiScreen.NON_PLAYER_PHASE_BATTLE_VIEW, 1.0), history()))

    assert isinstance(action, UiAction)
    assert action.operation.name == "non_player_phase_battle_view__wait"
    assert action.operation.gesture is None


def test_the_planner_does_not_end_the_action_of_a_unit_to_reach_the_overview():
    action = planner().decide(given(on(UiScreen.SELECT_WEAPON_IN_BATTLE, 1.0), history()))

    assert isinstance(action, UiAction)
    assert action.operation.name == "select_weapon_in_battle__back"


def test_on_a_screen_without_a_way_back_the_planner_returns_unreachable():
    action = planner().decide(given(on(UiScreen.STORY_STAGE_LIST, 1.0), history()))

    assert action == Unreachable(OVERVIEW)


def test_a_reading_without_cells_makes_the_planner_wait():
    action = planner().decide(given(on(OVERVIEW, 1.0), history((1.0, board(0, 0)))))

    assert action == Wait()


def test_a_survey_without_a_reading_is_not_finished():
    assert not planner().finished()


def test_the_planner_judges_only_the_readings_after_the_survey_start():
    every_side = frozenset(Edge)
    before = board(4, 3, (unit((1, 1)), unit((0, 2))), every_side)
    after = board(4, 3, (unit((1, 1), enemy_selected=True),), every_side, enemy_panel=panel(8))
    both = given(on(OVERVIEW, 2.0), history((1.0, before), (2.0, after)))
    from_start, after_start = planner(start=0), planner(start=1)
    from_start.decide(both)
    after_start.decide(both)

    assert from_start.judgment is not None and after_start.judgment is not None
    # The unit at (0, 2) of the reading before the start leaves an uncertain cell.
    assert (from_start.judgment.uncertain, after_start.judgment.uncertain) == (
        frozenset({(0, 2)}),
        frozenset(),
    )


def test_the_planner_does_not_tap_the_selected_enemy_again():
    unread = UnitPanel(panel(9).mech, replace(panel(9).pilot, mp=None))
    selected = reading((unit((1, 1), enemy_selected=True),), None, unread)

    action = planner().decide(given(on(OVERVIEW, 1.0), history((1.0, selected))))

    assert not isinstance(action, TapEnemy)


def test_the_planner_swipes_toward_a_known_enemy_out_of_view():
    side = frozenset({Edge.TOP, Edge.BOTTOM})
    allies = (unit((4, 0), True), unit((5, 3), True))
    left = board(7, 4, (unit((0, 1)), *allies), side | {Edge.LEFT})
    right = board(7, 4, (unit((1, 0), True), unit((2, 3), True)), side | {Edge.RIGHT})

    action = survey_swipe(planner(), (1.0, left), (2.0, right))

    move_x, move_y = swipe_of(action)
    assert move_x > 0
    assert move_y == 0


def test_with_both_axes_closed_the_planner_swipes_toward_an_uncertain_cell():
    hidden = board(4, 3, (unit((0, 0), True),), frozenset(Edge), unreadable=((3, 2),))

    action = survey_swipe(planner(), (1.0, hidden))

    move_x, move_y = swipe_of(action)
    assert move_x < 0
    assert move_y < 0


def test_a_long_swipe_stays_inside_the_swipe_area():
    wide = board(30, 3, (unit((0, 0), True), unit((1, 2), True)), frozenset({Edge.LEFT}))

    action = survey_swipe(planner(), (1.0, wide))

    assert isinstance(action, SwipeMap)
    assert action.end[0] == MapSyncPlanner.SWIPE_AREA.left


@pytest.mark.parametrize("pick", [min, max])
def test_after_a_view_that_joins_nothing_the_planner_swipes_back_within_the_jitter(
    pick: Callable[[int, int], int],
):
    plan = planner(rng=MockRandom(pick))
    start = board(6, 3, (unit((0, 0), True), unit((2, 2), True)), frozenset({Edge.LEFT}))
    first = survey_swipe(plan, (1.0, start))
    marked = replace(start, tap_mark=TapMarkReading((5, 2), None))
    lost = board(6, 3, (unit((5, 1), True),))

    back = plan.decide(given(on(OVERVIEW, 3.0), history((1.0, start), (2.0, marked), (3.0, lost))))

    jitter = pick(-MapSyncPlanner.SWIPE_JITTER, MapSyncPlanner.SWIPE_JITTER)
    assert swipe_of(back) == (-swipe_of(first)[0] + jitter, -swipe_of(first)[1] + jitter)


def test_a_view_that_joins_nothing_before_any_swipe_makes_the_planner_wait():
    start = board(6, 3, (unit((0, 0), True), unit((2, 2), True)), frozenset({Edge.LEFT}))
    lost = board(6, 3, (unit((5, 1), True),))

    action = planner().decide(given(on(OVERVIEW, 2.0), history((1.0, start), (2.0, lost))))

    assert action == Wait()


def test_before_a_swipe_the_planner_taps_an_empty_cell_that_stays_in_view():
    start = board(6, 3, (unit((0, 0), True), unit((2, 2), True)), frozenset({Edge.LEFT}))

    action = planner().decide(given(on(OVERVIEW, 1.0), history((1.0, start))))

    assert isinstance(action, TapEmpty)
    assert start.cells[action.cell] is CellReading.EMPTY


def test_a_swipe_back_keeps_the_record_of_the_mark_tap():
    plan = planner()
    start = board(6, 3, (unit((0, 0), True), unit((2, 2), True)), frozenset({Edge.LEFT}))
    lost = board(6, 3, (unit((5, 1), True),))
    views = (start, start, start, lost, start, start)
    actions: list[MapSyncAction] = []
    seen: list[tuple[float, MapReading]] = []
    for at, view in enumerate(views, 1):
        seen.append((float(at), view))
        actions.append(plan.decide(given(on(OVERVIEW, float(at)), history(*seen))))

    # tap for a mark, swipe, tap again, lost: swipe back, then swipe without one more tap.
    assert [type(action) for action in actions] == [
        TapEmpty,
        SwipeMap,
        TapEmpty,
        SwipeMap,
        SwipeMap,
        TapEmpty,
    ]


def test_a_view_without_units_joins_by_the_mark_of_the_numbered_tap():
    plan = planner()
    start = board(6, 3, (unit((0, 0), True), unit((2, 2), True)), frozenset({Edge.LEFT}))
    tap = plan.decide(given(on(OVERVIEW, 1.0), history((1.0, start))))
    assert isinstance(tap, TapEmpty)
    marked = replace(start, tap_mark=TapMarkReading(tap.cell, None))
    moved = board(6, 3)
    moved = replace(moved, tap_mark=TapMarkReading((0, 1), None))

    swipe = plan.decide(given(on(OVERVIEW, 2.0), history((1.0, start), (2.0, marked))))
    plan.decide(given(on(OVERVIEW, 3.0), history((1.0, start), (2.0, marked), (3.0, moved))))
    judgment = plan.judgment

    assert isinstance(swipe, SwipeMap)
    assert judgment is not None and judgment.current is not None
    assert view_of(record(marked), STAGE, 1).tap_mark == TapMark(tap.cell, 1)


def test_a_mark_that_the_sense_right_after_the_tap_does_not_show_gets_no_number():
    plan = planner()
    start = board(6, 3, (unit((0, 0), True), unit((2, 2), True)), frozenset({Edge.LEFT}))
    tap = plan.decide(given(on(OVERVIEW, 1.0), history((1.0, start))))
    assert isinstance(tap, TapEmpty)
    marked = replace(start, tap_mark=TapMarkReading(tap.cell, None))
    moved = replace(board(6, 3), tap_mark=TapMarkReading((0, 1), None))
    without_map = Sensed(still(2.0), OVERVIEW)
    senses = (*history((1.0, start)), without_map, *history((3.0, marked)))

    swipe = plan.decide(given(on(OVERVIEW, 3.0), senses))
    plan.decide(given(on(OVERVIEW, 4.0), (*senses, *history((4.0, moved)))))
    judgment = plan.judgment

    assert isinstance(swipe, SwipeMap)
    assert judgment is not None and judgment.current is None


@pytest.mark.parametrize("screen", [UiScreen.UNIT_DETAIL_STATE, UiScreen.SELECT_ACTION_IN_BATTLE])
def test_after_a_sense_off_the_overview_the_mark_of_the_tap_has_no_number(screen: UiScreen):
    plan = planner()
    start = board(6, 3, (unit((0, 0), True), unit((2, 2), True)), frozenset({Edge.LEFT}))
    tap = plan.decide(given(on(OVERVIEW, 1.0), history((1.0, start))))
    assert isinstance(tap, TapEmpty)
    marked = replace(start, tap_mark=TapMarkReading(tap.cell, None))
    moved = replace(board(6, 3), tap_mark=TapMarkReading((0, 1), None))
    senses = history((1.0, start), (2.0, marked))

    swipe = plan.decide(given(on(OVERVIEW, 2.0), senses))
    off = Sensed(still(3.0), screen, map=None if screen is UiScreen.UNIT_DETAIL_STATE else marked)
    plan.decide(given(on(OVERVIEW, 4.0), (*senses, off, *history((4.0, moved)))))
    judgment = plan.judgment

    assert isinstance(swipe, SwipeMap)
    assert judgment is not None and judgment.current is None


def test_a_swipe_starts_on_the_empty_cell_nearest_the_centre():
    start = board(6, 3, (unit((0, 0), True), unit((2, 2), True)), frozenset({Edge.LEFT}))
    places = {
        cell: CellPlace(
            (1170 + 125 * (cell[0] - 2), 450 + 125 * (cell[1] - 1)),
            ((0, 0), (0, 0), (0, 0), (0, 0)),
        )
        for cell in start.cells
    }
    occupied_centre = replace(
        start,
        units=(*start.units, unit((2, 1), True)),
        cells={**start.cells, (2, 1): CellReading.OCCUPIED},
        places=places,
    )

    action = survey_swipe(planner(), (1.0, occupied_centre))

    assert isinstance(action, SwipeMap)
    # (2, 1) holds a unit and (2, 2) another; the empty cells next to the centre are nearest.
    assert action.start in {
        places[(1, 1)].center,
        places[(3, 1)].center,
        places[(2, 0)].center,
    }


def test_tap_mark_tracking_uses_frame_seq_even_when_old_history_is_dropped():
    plan = planner()
    start = board(6, 3, (unit((0, 0), True), unit((2, 2), True)), frozenset({Edge.LEFT}))
    tap = plan.decide(given(on(OVERVIEW, 1.0), history((1.0, start))))
    assert isinstance(tap, TapEmpty)
    marked = replace(start, tap_mark=TapMarkReading(tap.cell, None))
    moved = replace(board(6, 3), tap_mark=TapMarkReading((0, 1), None))

    swipe = plan.decide(given(on(OVERVIEW, 2.0), history((2.0, marked))))
    plan.decide(given(on(OVERVIEW, 3.0), history((3.0, moved))))
    judgment = plan.judgment

    assert isinstance(swipe, SwipeMap)
    assert judgment is not None and judgment.current is not None
    assert [view.tap_mark for view in plan.views] == [
        None,
        TapMark(tap.cell, 1),
        TapMark((0, 1), 1),
    ]


def test_a_controlled_unit_nearest_the_centre_is_visited_before_an_unlocked_enemy():
    # On a 4x3 map the centre is (1, 1), so the controlled unit there is closer than (3, 2).
    ally_near = full_map((unit((3, 2)), unit((1, 1), True)), None)
    locked_before = full_map((unit((3, 2), enemy_selected=True), unit((1, 1), True)), panel(5))

    action = planner().decide(
        given(on(OVERVIEW, 2.0), history((1.0, locked_before), (2.0, ally_near)))
    )

    assert action == TapAlly((1, 1))
