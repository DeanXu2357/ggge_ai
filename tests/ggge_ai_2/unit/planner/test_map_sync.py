from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from random import Random

import numpy as np
import pytest

from ggge_ai_2.belief.contract import (
    AbilityList,
    AbilitySection,
    Belief,
    CellPlace,
    CellReading,
    CombinationInfo,
    CombinationSection,
    CombinationSeries,
    CombinationTag,
    DamageType,
    Edge,
    FactionLabel,
    ListHeader,
    ListSection,
    MapReading,
    MechCondition,
    MechPanel,
    MechParameters,
    MechPropertyList,
    MechPropertyRow,
    ModifierEffects,
    ModifierEffectState,
    NameTemplate,
    PanelIcon,
    Parameter,
    ParameterKind,
    Phase,
    PilotCondition,
    PilotPanel,
    PilotParameters,
    SectionSlice,
    Sensed,
    TapMarkReading,
    Terrain,
    TerrainAdaptability,
    TextCrop,
    UiBasis,
    UiSource,
    UnitDetailReading,
    UnitNames,
    UnitPanel,
    UnitReading,
    WeaponCard,
    WeaponCategory,
    WeaponInfo,
    WeaponSkillList,
    slice_by_headers,
)
from ggge_ai_2.belief.contract import PilotState as DetailPilotState
from ggge_ai_2.belief.contract import PilotState as PanelPilotState
from ggge_ai_2.mapgeom.contract import (
    CellSeen,
    Faction,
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
from ggge_ai_2.planner.unit_gaps import Part
from ggge_ai_2.planner.unit_survey import UnitSurvey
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


def test_the_left_panel_goes_to_the_enemy_selected_unit_as_an_enemy_brief():
    enemy = panel(1)
    view = view_of(
        record(reading((unit((1, 1), enemy_selected=True), unit((2, 0))), None, enemy)), STAGE
    )

    selected, other = view.units
    assert (selected.pos, selected.faction) == ((1, 1), Faction.ENEMY)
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


def test_the_right_panel_goes_to_the_selected_unit_without_a_faction():
    view = view_of(
        record(reading((unit((0, 1), controllable=True, selected=True),), panel(2))), STAGE
    )

    [selected] = view.units
    assert selected.faction is None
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


MENU = UiScreen.SELECT_ACTION_IN_BATTLE
SUMMARY = UiScreen.UNIT_DETAIL_SUMMARY
TAB = UiScreen.UNIT_DETAIL_ACTION
WEAPON_INFO_PAGE = UiScreen.WEAPON_INFO_IN_UNIT_DETAIL
LIST_VIEW = np.random.default_rng(1).integers(0, 255, (688, 300), dtype=np.uint8)
WEAPONS_HEADER = (ListHeader(ListSection.WEAPONS, 243),)
CARD = WeaponCard(293, 518, "MAP", 4200, 54)
LOCKED = full_map((unit((1, 1), enemy_selected=True), unit((2, 0), True)), panel(5))
UNLOCKED = full_map((unit((1, 1)), unit((2, 0), True)), None)
PLACES = {
    (x, y): CellPlace(
        (462 + 125 * x, 362 + 125 * y),
        (
            (400 + 125 * x, 300 + 125 * y),
            (525 + 125 * x, 300 + 125 * y),
            (525 + 125 * x, 425 + 125 * y),
            (400 + 125 * x, 425 + 125 * y),
        ),
    )
    for x, y in LOCKED.cells
}


NAME_CROP = TextCrop(np.zeros((47, 785, 3), np.uint8))
GRADES = {terrain: 3 for terrain in Terrain}


def summary_page(slot: bool | None = False) -> UnitDetailReading:
    return UnitDetailReading(
        None,
        MechCondition(None, 20000, 271, 5, 40000),
        PilotCondition(None, 80, 0, 12, DetailPilotState.NORMAL, 0, 30000, 0, 0, 0),
        None,
        None,
        mech_property_slot=slot,
        terrain_adaptability=TerrainAdaptability(GRADES, Terrain.SPACE),
        faction_label=FactionLabel.ENEMY,
        unit_names=UnitNames(NAME_CROP, NAME_CROP),
    )


def tab_page(kind: ParameterKind) -> UnitDetailReading:
    """A tab where the HP has a bonus and shows it as 'kind'; the other numbers have none."""
    total = Parameter(100, ParameterKind.TOTAL)
    hp = Parameter(775 if kind is ParameterKind.BONUS else 21000, kind)
    return UnitDetailReading(
        91016,
        None,
        None,
        MechParameters(10, hp, total, total, total, total, total),
        PilotParameters(9, total, total, total, total, total, total),
    )


def listed(reading: UnitDetailReading, weapons: tuple[WeaponCard, ...] = ()) -> UnitDetailReading:
    """The reading with a list frame at the top of the list."""
    slices = slice_by_headers(
        tuple((header.section, header.top) for header in WEAPONS_HEADER),
        weapons,
        lambda card: card.top,
    )
    return replace(reading, weapon_skill_list=WeaponSkillList(slices, LIST_VIEW))


def weapon_info(card: WeaponCard) -> UnitDetailReading:
    crop = TextCrop(np.zeros((30, 300, 3), np.uint8))
    info = WeaponInfo(
        level=5,
        ex=False,
        categories=frozenset({WeaponCategory.RANGED}),
        range=card.range,
        power=card.power,
        en=card.en,
        hit=100,
        critical=0,
        ammo=1,
        damage_types=frozenset({DamageType.BEAM}),
        target="敵方",
        grid=None,
        name=crop,
        effect=crop,
        core=None,
        limit=crop,
    )
    return UnitDetailReading(None, None, None, None, None, weapon_info=info)


def pressed() -> MapSyncPlanner:
    plan = planner()
    action = plan.decide(given(on(OVERVIEW, 1.0), history((1.0, LOCKED))))
    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__enemy_panel_tap"
    return plan


def test_on_a_finished_map_the_planner_presses_the_panel_of_the_locked_enemy():
    action = planner().decide(given(on(OVERVIEW, 1.0), history((1.0, LOCKED))))

    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__enemy_panel_tap"
    assert {outcome.then.screen for outcome in action.operation.outcomes} >= {SUMMARY, TAB}


def test_on_a_finished_map_the_planner_locks_a_unit_without_its_detail():
    plan = planner()

    action = plan.decide(given(on(OVERVIEW, 2.0), history((1.0, LOCKED), (2.0, UNLOCKED))))

    assert action == TapEnemy((1, 1))


def test_the_planner_presses_the_locked_unit_before_it_locks_another():
    first = full_map(
        (unit((0, 0), enemy_selected=True), unit((1, 1)), unit((2, 0), True)), panel(4)
    )
    # The unit without a lock comes first in the reading.
    second = full_map(
        (unit((0, 0)), unit((1, 1), enemy_selected=True), unit((2, 0), True)), panel(5)
    )

    action = planner().decide(given(on(OVERVIEW, 2.0), history((1.0, first), (2.0, second))))

    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__enemy_panel_tap"


def test_a_locked_npc_ally_gets_the_press_of_the_right_panel():
    npc = replace(full_map((unit((1, 1), selected=True), unit((2, 0), True)), None), panel=panel(6))

    action = planner().decide(given(on(OVERVIEW, 1.0), history((1.0, npc))))

    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__ally_panel_tap"


def test_while_the_press_has_not_opened_a_page_the_planner_waits():
    plan = pressed()

    action = plan.decide(given(on(OVERVIEW, 2.0), history((1.0, LOCKED), (2.0, LOCKED))))

    assert action == Wait()


def test_a_press_that_opens_no_page_by_its_deadline_is_pressed_again():
    plan = pressed()

    action = plan.decide(given(on(OVERVIEW, 20.0), history((1.0, LOCKED), (20.0, LOCKED))))

    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__enemy_panel_tap"


def test_after_the_summary_page_the_planner_opens_a_tab():
    plan = pressed()

    action = plan.decide(
        given(on(SUMMARY, 2.0), history((1.0, LOCKED), details=((2.0, summary_page()),)))
    )

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_summary__detail"


def test_after_a_previous_visit_to_another_tab_the_search_still_opens_and_switches_pages():
    plan = planner()
    prior_tab = Sensed(still(0.5), UiScreen.UNIT_DETAIL_ACTION)
    first = given(on(OVERVIEW, 1.0), (prior_tab, *history((1.0, LOCKED))))

    opened = plan.decide(first)

    assert isinstance(opened, UiAction)
    assert opened.operation.name == "player_phase_overview__enemy_panel_tap"
    switched = plan.decide(
        given(
            on(SUMMARY, 2.0),
            (prior_tab, *history((1.0, LOCKED), details=((2.0, summary_page()),))),
        )
    )
    assert isinstance(switched, UiAction)
    assert switched.operation.name == "unit_detail_summary__detail"


def test_after_a_previous_visit_to_combination_tab_the_search_uses_recalled_tab():
    plan = planner()
    prior_tab = Sensed(still(0.5), STATE_PAGE)
    first = given(on(OVERVIEW, 1.0), (prior_tab, *history((1.0, LOCKED))))

    opened = plan.decide(first)

    assert isinstance(opened, UiAction)
    assert opened.operation.name == "player_phase_overview__enemy_panel_tap"
    switched = plan.decide(
        given(
            on(SUMMARY, 2.0),
            (prior_tab, *history((1.0, LOCKED), details=((2.0, summary_page()),))),
        )
    )
    assert isinstance(switched, UiAction)
    assert switched.operation.name == "unit_detail_summary__detail"
    assert [outcome.then.screen for outcome in switched.operation.outcomes] == [STATE_PAGE]


def test_the_planner_waits_on_the_last_tab_for_the_bonus_of_a_raised_total():
    plan = pressed()
    details: tuple[tuple[float, UnitDetailReading], ...] = (
        (2.0, summary_page()),
        (3.0, listed(tab_page(ParameterKind.RAISED_TOTAL))),
        (4.0, listed(tab_page(ParameterKind.RAISED_TOTAL))),
    )
    plan.decide(given(on(SUMMARY, 2.0), history((1.0, LOCKED), details=details[:1])))
    plan.decide(given(on(TAB, 3.0), history((1.0, LOCKED), details=details[:2])))
    # With other tabs still unread, the planner reads them instead of idling on the first tab.
    next_tab = plan.decide(given(on(TAB, 4.0), history((1.0, LOCKED), details=details)))
    assert isinstance(next_tab, UiAction)
    assert next_tab.operation.name == "unit_detail_action__tab_ability_op"

    details += ((5.0, ABILITIES), (6.0, ABILITIES), (7.0, COMBINATION), (8.0, COMBINATION))
    plan.decide(given(on(ABILITY_PAGE, 5.0), history((1.0, LOCKED), details=details[:4])))
    plan.decide(given(on(ABILITY_PAGE, 6.0), history((1.0, LOCKED), details=details[:5])))
    plan.decide(given(on(STATE_PAGE, 7.0), history((1.0, LOCKED), details=details[:6])))

    action = plan.decide(given(on(STATE_PAGE, 8.0), history((1.0, LOCKED), details=details)))

    assert action == Wait()


def test_after_the_tab_wait_the_planner_goes_on_without_the_bonus():
    plan = pressed()
    details: tuple[tuple[float, UnitDetailReading], ...] = (
        (2.0, summary_page()),
        (3.0, listed(tab_page(ParameterKind.RAISED_TOTAL))),
        (4.0, listed(tab_page(ParameterKind.RAISED_TOTAL))),
        (5.0, ABILITIES),
        (6.0, ABILITIES),
        (7.0, COMBINATION),
        (14.0, COMBINATION),
    )
    plan.decide(given(on(SUMMARY, 2.0), history((1.0, LOCKED), details=details[:1])))
    plan.decide(given(on(TAB, 3.0), history((1.0, LOCKED), details=details[:2])))
    plan.decide(given(on(TAB, 4.0), history((1.0, LOCKED), details=details[:3])))
    plan.decide(given(on(ABILITY_PAGE, 5.0), history((1.0, LOCKED), details=details[:4])))
    plan.decide(given(on(ABILITY_PAGE, 6.0), history((1.0, LOCKED), details=details[:5])))
    plan.decide(given(on(STATE_PAGE, 7.0), history((1.0, LOCKED), details=details[:6])))

    action = plan.decide(given(on(STATE_PAGE, 14.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_state__close"


def test_on_the_tab_the_planner_taps_a_whole_weapon_card_in_its_middle():
    plan = pressed()
    details = ((2.0, listed(tab_page(ParameterKind.TOTAL), (CARD,))),)

    action = plan.decide(given(on(TAB, 2.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_action__weapon_card"
    assert action.point == (UnitSurvey.CARD_TAP_X, (CARD.top + CARD.bottom) // 2)


def test_on_the_weapon_info_the_planner_reads_it_and_goes_back_to_the_tab():
    plan = pressed()
    details = ((2.0, listed(tab_page(ParameterKind.TOTAL), (CARD,))),)
    plan.decide(given(on(TAB, 2.0), history((1.0, LOCKED), details=details)))
    details += ((3.0, weapon_info(CARD)),)

    action = plan.decide(given(on(WEAPON_INFO_PAGE, 3.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "weapon_info_in_unit_detail__close"


def test_with_every_weapon_card_read_the_planner_scrolls_the_list():
    plan = pressed()
    details = ((2.0, listed(tab_page(ParameterKind.TOTAL), (CARD,))),)
    plan.decide(given(on(TAB, 2.0), history((1.0, LOCKED), details=details)))
    details += ((3.0, weapon_info(CARD)),)
    plan.decide(given(on(WEAPON_INFO_PAGE, 3.0), history((1.0, LOCKED), details=details)))
    details += ((4.0, listed(tab_page(ParameterKind.TOTAL), (CARD,))),)

    action = plan.decide(given(on(TAB, 4.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_action__scroll"


ABILITY_PAGE = UiScreen.UNIT_DETAIL_ABILITY
PROPERTY_PAGE = UiScreen.MECH_PROPERTY_LIST_IN_UNIT_DETAIL
ABILITIES = UnitDetailReading(
    None,
    None,
    None,
    None,
    None,
    ability_list=AbilityList((SectionSlice(AbilitySection.MECH_ABILITIES, 10, ()),), (), LIST_VIEW),
)


STATE_PAGE = UiScreen.UNIT_DETAIL_STATE
COMBINATION_CROP = TextCrop(np.zeros((30, 300, 3), np.uint8))
COMBINATION = UnitDetailReading(
    None,
    None,
    None,
    None,
    None,
    combination_info=CombinationInfo(
        slices=slice_by_headers(
            (
                (CombinationSection.MODIFIER_EFFECTS, 230),
                (CombinationSection.MECH_TAGS, 300),
                (CombinationSection.PILOT_TAGS, 400),
                (CombinationSection.MECH_SERIES, 500),
                (CombinationSection.PILOT_SERIES, 700),
            ),
            (
                CombinationTag(340, 0, COMBINATION_CROP, False),
                CombinationTag(440, 0, COMBINATION_CROP, True),
                CombinationSeries(540, 0, COMBINATION_CROP),
                CombinationSeries(740, 0, COMBINATION_CROP),
            ),
            lambda item: item.top,
        ),
        modifier_effects=ModifierEffects(ModifierEffectState.NONE, np.zeros((4, 4, 3), np.uint8)),
        view=LIST_VIEW,
    ),
)


def property_page(cut: bool) -> UnitDetailReading:
    crop = TextCrop(np.zeros((30, 300, 3), np.uint8))
    row = MechPropertyRow(160, 383, np.zeros((4, 4)), crop, crop)
    return UnitDetailReading(
        None, None, None, None, None, mech_property_list=MechPropertyList((row,), cut)
    )


def weapons_done(plan: MapSyncPlanner) -> tuple[tuple[float, UnitDetailReading], ...]:
    """Read the summary, then the tab and its list to the end, and return the readings."""
    details: tuple[tuple[float, UnitDetailReading], ...] = ((2.0, summary_page()),)
    plan.decide(given(on(SUMMARY, 2.0), history((1.0, LOCKED), details=details)))
    details += ((3.0, listed(tab_page(ParameterKind.RAISED_TOTAL))),)
    scroll = plan.decide(given(on(TAB, 3.0), history((1.0, LOCKED), details=details)))
    assert isinstance(scroll, UiAction) and scroll.operation.name == "unit_detail_action__scroll"
    details += ((4.0, listed(tab_page(ParameterKind.BONUS))),)
    return details


def abilities_done(plan: MapSyncPlanner) -> tuple[tuple[float, UnitDetailReading], ...]:
    """Read every page of the detail up to the end of the ability list."""
    details = weapons_done(plan)
    plan.decide(given(on(TAB, 4.0), history((1.0, LOCKED), details=details)))
    details += ((5.0, ABILITIES),)
    scroll = plan.decide(given(on(ABILITY_PAGE, 5.0), history((1.0, LOCKED), details=details)))
    assert isinstance(scroll, UiAction) and scroll.operation.name == "unit_detail_ability__scroll"
    assert not scroll.reverse
    details += ((6.0, ABILITIES),)
    return details


def finished_visit(plan: MapSyncPlanner) -> tuple[tuple[float, UnitDetailReading], ...]:
    """Read every page of the detail up to the end of the '組合資訊' tab."""
    details = abilities_done(plan)
    plan.decide(given(on(ABILITY_PAGE, 6.0), history((1.0, LOCKED), details=details)))
    details += ((7.0, COMBINATION),)
    scroll = plan.decide(given(on(STATE_PAGE, 7.0), history((1.0, LOCKED), details=details)))
    assert isinstance(scroll, UiAction) and scroll.operation.name == "unit_detail_state__scroll"
    assert not scroll.reverse
    details += ((8.0, COMBINATION),)
    return details


def test_a_summary_with_a_mech_property_slot_opens_the_mech_property_list():
    plan = pressed()
    details = ((2.0, summary_page(slot=True)),)

    action = plan.decide(given(on(SUMMARY, 2.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_summary__mech_property"


def test_on_the_mech_property_list_the_planner_reads_it_and_closes_it():
    plan = pressed()
    details = ((2.0, summary_page(slot=True)),)
    plan.decide(given(on(SUMMARY, 2.0), history((1.0, LOCKED), details=details)))
    details += ((3.0, property_page(cut=False)),)

    action = plan.decide(given(on(PROPERTY_PAGE, 3.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "mech_property_list_in_unit_detail__close"
    details += ((4.0, summary_page(slot=True)),)
    after = plan.decide(given(on(SUMMARY, 4.0), history((1.0, LOCKED), details=details)))
    assert isinstance(after, UiAction)
    assert after.operation.name == "unit_detail_summary__detail"


def test_a_summary_without_a_mech_property_slot_goes_on_without_the_tap():
    plan = pressed()
    details = ((2.0, summary_page(slot=False)),)

    action = plan.decide(given(on(SUMMARY, 2.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_summary__detail"


def test_after_the_weapon_list_the_planner_opens_the_ability_tab():
    plan = pressed()
    details = weapons_done(plan)

    action = plan.decide(given(on(TAB, 4.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert {outcome.then.screen for outcome in action.operation.outcomes} == {ABILITY_PAGE}


def test_a_weapon_list_without_its_top_scrolls_up():
    plan = pressed()
    middle = WeaponSkillList((), LIST_VIEW)
    details = ((2.0, replace(tab_page(ParameterKind.TOTAL), weapon_skill_list=middle)),)

    action = plan.decide(given(on(TAB, 2.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_action__scroll"
    assert action.reverse


def test_an_ability_list_without_its_top_scrolls_up():
    plan = pressed()
    details = weapons_done(plan)
    plan.decide(given(on(TAB, 4.0), history((1.0, LOCKED), details=details)))
    assert ABILITIES.ability_list is not None
    middle = replace(ABILITIES.ability_list, slices=())
    details += ((5.0, replace(ABILITIES, ability_list=middle)),)

    action = plan.decide(given(on(ABILITY_PAGE, 5.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_ability__scroll"
    assert action.reverse


def test_after_the_ability_list_the_planner_opens_the_combination_tab():
    plan = pressed()
    details = abilities_done(plan)

    action = plan.decide(given(on(ABILITY_PAGE, 6.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert {outcome.then.screen for outcome in action.operation.outcomes} == {STATE_PAGE}


def test_a_combination_tab_without_its_top_scrolls_up():
    plan = pressed()
    details = abilities_done(plan)
    plan.decide(given(on(ABILITY_PAGE, 6.0), history((1.0, LOCKED), details=details)))
    assert COMBINATION.combination_info is not None
    middle = replace(COMBINATION.combination_info, slices=())
    details += ((7.0, replace(COMBINATION, combination_info=middle)),)

    action = plan.decide(given(on(STATE_PAGE, 7.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_state__scroll"
    assert action.reverse


def test_with_each_page_and_tab_read_the_planner_closes_the_detail():
    plan = pressed()
    details = finished_visit(plan)

    action = plan.decide(given(on(STATE_PAGE, 8.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_state__close"


def test_back_on_the_overview_the_readings_go_to_the_unit_and_the_survey_finishes():
    plan = pressed()
    details = finished_visit(plan)
    plan.decide(given(on(STATE_PAGE, 8.0), history((1.0, LOCKED), details=details)))
    back = given(on(OVERVIEW, 9.0), history((1.0, LOCKED), (9.0, LOCKED), details=details))

    tap = plan.decide(back)

    assert tap == TapAlly((2, 0))
    assert plan.details == {(1, 1): tuple(reading for _, reading in details)}
    assert not plan.finished()
    page = replace(summary_page(), faction_label=FactionLabel.PLAYER)
    senses = back.history
    steps: list[MapSyncAction] = []
    pages = (
        (SUMMARY, page),
        (TAB, listed(tab_page(ParameterKind.RAISED_TOTAL))),
        (TAB, listed(tab_page(ParameterKind.BONUS))),
        (ABILITY_PAGE, ABILITIES),
        (ABILITY_PAGE, ABILITIES),
        (STATE_PAGE, COMBINATION),
        (STATE_PAGE, COMBINATION),
    )
    in_menu = replace(LOCKED, panel=panel(9))
    for at, (screen, detail) in enumerate(((MENU, None), *pages, (MENU, None)), 10):
        menu_map = in_menu if screen is MENU else None
        senses = (*senses, Sensed(still(float(at)), screen, map=menu_map, detail=detail))
        steps.append(plan.decide(replace(on(screen, float(at)), history=senses)))
    # Back on the overview, each tap on an empty cell shows the terrain box of the cell.
    shown = replace(LOCKED, places=PLACES)
    action: MapSyncAction = Wait()
    taps = 0
    for at in range(19, 48):
        senses = (*senses, Sensed(still(float(at)), OVERVIEW, map=shown))
        action = plan.decide(replace(on(OVERVIEW, float(at)), history=senses))
        if not isinstance(action, TapEmpty):
            break
        taps += 1
        mark = TapMarkReading(action.cell, (Terrain.SPACE,))
        shown = replace(LOCKED, places=PLACES, tap_mark=mark)
    empty = {cell for cell, seen in LOCKED.cells.items() if seen is CellReading.EMPTY}

    assert taps == len(empty)
    assert plan.terrain_boxes == {cell: frozenset({Terrain.SPACE}) for cell in empty}
    names = [step.operation.name for step in steps if isinstance(step, UiAction)]
    assert len(names) == len(steps)
    assert names[0] == "select_action_in_battle__ally_panel_tap"
    assert names[-2:] == ["unit_detail_state__close", "select_action_in_battle__back"]
    assert isinstance(action, SurveyDone)
    assert action.judgment is plan.judgment
    assert plan.unit_terrain == {(1, 1): Terrain.SPACE, (2, 0): Terrain.SPACE}
    assert plan.details[(2, 0)] == tuple(detail for _, detail in pages)
    assert plan.panels == {(2, 0): in_menu.panel}
    for lists in (plan.lists, plan.abilities, plan.combinations, plan.mech_properties):
        assert lists[(2, 0)] is not None
    surveyed = plan.lists[(1, 1)]
    assert surveyed is not None and surveyed.weapons == ()
    assert plan.abilities[(1, 1)] is not None
    combination = plan.combinations[(1, 1)]
    assert combination is not None
    assert [tag.applied_bonus for tag in combination.mech_tags] == [False]
    assert [tag.applied_bonus for tag in combination.pilot_tags] == [True]
    assert plan.mech_properties == {(1, 1): (), (2, 0): ()}
    assert plan.finished()


def test_a_controlled_unit_whose_menu_does_not_open_is_tapped_again():
    plan = planner()
    alone = full_map((unit((2, 0), True),), None)
    first = plan.decide(given(on(OVERVIEW, 1.0), history((1.0, alone))))
    waiting = plan.decide(given(on(OVERVIEW, 3.0), history((1.0, alone), (3.0, alone))))
    retry = plan.decide(given(on(OVERVIEW, 7.0), history((1.0, alone), (3.0, alone), (7.0, alone))))

    assert first == TapAlly((2, 0))
    assert waiting == Wait()
    assert retry == TapAlly((2, 0))
    assert not plan.finished()


def test_a_controlled_unit_nearest_the_centre_is_visited_before_an_unlocked_enemy():
    # On a 4x3 map the centre is (1, 1), so the controlled unit there is closer than (3, 2).
    ally_near = full_map((unit((3, 2)), unit((1, 1), True)), None)
    locked_before = full_map((unit((3, 2), enemy_selected=True), unit((1, 1), True)), panel(5))

    action = planner().decide(
        given(on(OVERVIEW, 2.0), history((1.0, locked_before), (2.0, ally_near)))
    )

    assert action == TapAlly((1, 1))


def test_in_the_menu_the_planner_presses_twice_then_returns_to_overview_and_retries():
    plan = planner()
    alone = full_map((unit((2, 0), True),), None)
    in_menu = replace(alone, panel=panel(9))
    senses = (Sensed(still(1.0), OVERVIEW, map=alone),)
    assert plan.decide(replace(on(OVERVIEW, 1.0), history=senses)) == TapAlly((2, 0))

    steps: list[str] = []
    for at in (2.0, 30.0, 60.0):
        senses = (*senses, Sensed(still(at), MENU, map=in_menu))
        action = plan.decide(replace(on(MENU, at), history=senses))
        assert isinstance(action, UiAction)
        steps.append(action.operation.name)

    assert steps == [
        "select_action_in_battle__ally_panel_tap",
        "select_action_in_battle__ally_panel_tap",
        "select_action_in_battle__back",
    ]
    senses = (*senses, Sensed(still(90.0), OVERVIEW, map=alone))
    assert plan.decide(replace(on(OVERVIEW, 90.0), history=senses)) == TapAlly((2, 0))


def test_the_terrain_boxes_of_the_survey_move_to_the_map_cells():
    plan = planner()
    whole = full_map((unit((2, 0), True),), None)
    marked = replace(whole, tap_mark=TapMarkReading((1, 1), (Terrain.GROUND,)))

    plan.decide(given(on(OVERVIEW, 1.0), history((1.0, marked))))

    assert plan.terrain_boxes == {(1, 1): frozenset({Terrain.GROUND})}


def test_a_cell_with_two_different_boxes_is_left_to_the_terrain_step():
    plan = planner()
    whole = full_map((unit((2, 0), True),), None)
    first = replace(whole, tap_mark=TapMarkReading((1, 1), (Terrain.GROUND,)))
    second = replace(whole, tap_mark=TapMarkReading((1, 1), (Terrain.SPACE,)))

    plan.decide(given(on(OVERVIEW, 2.0), history((1.0, first), (2.0, second))))

    assert plan.terrain_boxes == {}


class Survey:
    """Give the planner one sense at a time."""

    def __init__(self) -> None:
        self.plan = planner()
        self.at = 0
        self.senses: tuple[Sensed, ...] = ()

    def see(
        self,
        screen: UiScreen,
        detail: UnitDetailReading | None = None,
        item: MapReading | None = None,
        wait: int = 1,
    ) -> MapSyncAction:
        self.at += wait
        shown = LOCKED if screen is OVERVIEW and item is None else item
        sensed = Sensed(still(float(self.at)), screen, map=shown, detail=detail)
        self.senses = (*self.senses, sensed)
        return self.plan.decide(replace(on(screen, float(self.at)), history=self.senses))

    def visit(self, *pages: tuple[UiScreen, UnitDetailReading]) -> list[str]:
        """See the pages of one visit of the enemy, and return the operations after each."""
        names: list[str] = []
        for screen, detail in pages:
            action = self.see(screen, detail)
            assert isinstance(action, UiAction), action
            names.append(action.operation.name)
        return names


# A frame that does not register with the frame before leaves the ability list unread.
OTHER_VIEW = np.random.default_rng(99).integers(0, 255, (688, 300), dtype=np.uint8)
assert ABILITIES.ability_list is not None
BROKEN_ABILITIES = replace(ABILITIES, ability_list=replace(ABILITIES.ability_list, view=OTHER_VIEW))
FIRST_PAGES = (
    (SUMMARY, summary_page()),
    (TAB, listed(tab_page(ParameterKind.RAISED_TOTAL))),
    (TAB, listed(tab_page(ParameterKind.BONUS))),
)
COMBINATION_PAGES = ((STATE_PAGE, COMBINATION), (STATE_PAGE, COMBINATION))
PRESS = "player_phase_overview__enemy_panel_tap"


def pressed_again(action: MapSyncAction) -> bool:
    return isinstance(action, UiAction) and action.operation.name == PRESS


def test_a_visit_with_a_gap_is_repeated_only_on_the_unread_tab() -> None:
    run = Survey()
    assert pressed_again(run.see(OVERVIEW))
    run.visit(
        *FIRST_PAGES,
        (ABILITY_PAGE, ABILITIES),
        (ABILITY_PAGE, BROKEN_ABILITIES),
        *COMBINATION_PAGES,
    )

    assert pressed_again(run.see(OVERVIEW))
    assert run.plan.abilities[(1, 1)] is None
    kept = (run.plan.lists[(1, 1)], run.plan.combinations[(1, 1)])
    names = run.visit(
        (SUMMARY, summary_page()), (ABILITY_PAGE, ABILITIES), (ABILITY_PAGE, ABILITIES)
    )

    assert names == [
        "unit_detail_summary__detail",
        "unit_detail_ability__scroll",
        "unit_detail_ability__close",
    ]
    assert run.see(OVERVIEW) == TapAlly((2, 0))
    assert run.plan.abilities[(1, 1)] is not None
    assert (run.plan.lists[(1, 1)], run.plan.combinations[(1, 1)]) == kept
    assert run.plan.gaps[(1, 1)] == ()


def test_a_gap_stays_after_two_more_visits() -> None:
    run = Survey()
    broken = ((ABILITY_PAGE, ABILITIES), (ABILITY_PAGE, BROKEN_ABILITIES))
    assert pressed_again(run.see(OVERVIEW))
    run.visit(*FIRST_PAGES, *broken, *COMBINATION_PAGES)
    for _ in range(MapSyncPlanner.MAX_REVISITS):
        assert pressed_again(run.see(OVERVIEW))
        run.visit((SUMMARY, summary_page()), *broken)

    assert run.see(OVERVIEW) == TapAlly((2, 0))
    (gap,) = run.plan.gaps[(1, 1)]
    assert (gap.part, gap.reason) == (
        Part.ABILITIES,
        "a frame does not register with the frame before",
    )


def test_a_press_that_misses_on_a_revisit_counts_as_a_revisit() -> None:
    run = Survey()
    broken = ((ABILITY_PAGE, ABILITIES), (ABILITY_PAGE, BROKEN_ABILITIES))
    assert pressed_again(run.see(OVERVIEW))
    run.visit(*FIRST_PAGES, *broken, *COMBINATION_PAGES)
    presses = 0
    action = run.see(OVERVIEW)
    while pressed_again(action) and presses < 10:
        presses += 1
        # No page shows by the deadline of the press.
        action = run.see(OVERVIEW, wait=30)

    assert presses == MapSyncPlanner.MAX_REVISITS
    assert action == TapAlly((2, 0))
    assert run.plan.lists[(1, 1)] is not None


def test_present_modifier_effects_do_not_repeat_the_visit() -> None:
    run = Survey()
    assert COMBINATION.combination_info is not None
    effects = ModifierEffects(ModifierEffectState.PRESENT, COMBINATION_CROP.image)
    present = replace(
        COMBINATION,
        combination_info=replace(COMBINATION.combination_info, modifier_effects=effects),
    )
    assert pressed_again(run.see(OVERVIEW))
    run.visit(
        *FIRST_PAGES,
        (ABILITY_PAGE, ABILITIES),
        (ABILITY_PAGE, ABILITIES),
        (STATE_PAGE, present),
        (STATE_PAGE, present),
    )

    assert run.see(OVERVIEW) == TapAlly((2, 0))
    (gap,) = run.plan.gaps[(1, 1)]
    assert gap.field == "combination.modifier_effects"
