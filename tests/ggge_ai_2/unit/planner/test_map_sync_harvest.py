"""The harvest of both map sync planners: the unit visits and the terrain taps on a finished
map. The old planner goes when the neo planner replaces it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from random import Random

import numpy as np
import pytest

from ggge_ai_2.belief.contract import (
    AbilityList,
    AbilitySection,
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
    MechParameters,
    MechPropertyList,
    MechPropertyRow,
    ModifierEffectState,
    ModifierEffects,
    Parameter,
    ParameterKind,
    PilotCondition,
    PilotParameters,
    PilotState,
    SectionSlice,
    Sensed,
    TapMarkReading,
    Terrain,
    TerrainAdaptability,
    TextCrop,
    UnitDetailReading,
    UnitNames,
    WeaponCard,
    WeaponCategory,
    WeaponInfo,
    WeaponSkillList,
    slice_by_headers,
)
from ggge_ai_2.cells import ScreenCell, WorldCell
from ggge_ai_2.mapgeom.stitch import StitchMapGeometry
from ggge_ai_2.planner.map_moves import TapAlly, TapEmpty, TapEnemy, UiAction, Wait
from ggge_ai_2.planner.map_sync import (
    MapSync,
    MapSyncAction,
    MapSyncPhase,
    MapSyncPlanner,
    SurveyDone,
)
from ggge_ai_2.planner.unit_gaps import Part
from ggge_ai_2.planner.unit_survey import UnitSurvey
from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisim.contract import UiScreen
from tests.ggge_ai_2.unit.planner.survey_scenes import (
    BATTLE_SIM,
    OVERVIEW,
    STAGE,
    full_map,
    given,
    history,
    on,
    panel,
    still,
    unit,
)

Factory = Callable[[], MapSync]


@pytest.fixture
def planner() -> Factory:
    return lambda: MapSyncPlanner(
        STAGE,
        0,
        StitchMapGeometry(),
        BATTLE_SIM,
        BfsUiSearch(BATTLE_SIM),
        Random(),
        lambda latest: {Edge.TOP: 0, Edge.LEFT: 0, Edge.RIGHT: 0},
    )


MENU = UiScreen.SELECT_ACTION_IN_BATTLE
SUMMARY = UiScreen.UNIT_DETAIL_SUMMARY
TAB = UiScreen.UNIT_DETAIL_ACTION
WEAPON_INFO_PAGE = UiScreen.WEAPON_INFO_IN_UNIT_DETAIL
LIST_VIEW = np.random.default_rng(1).integers(0, 255, (688, 300), dtype=np.uint8)
WEAPONS_HEADER = (ListHeader(ListSection.WEAPONS, 243),)
CARD = WeaponCard(293, 518, "MAP", 4200, 54)
LOCKED = full_map(
    (unit(ScreenCell((1, 1)), enemy_selected=True), unit(ScreenCell((2, 0)), True)), panel(5)
)
UNLOCKED = full_map((unit(ScreenCell((1, 1))), unit(ScreenCell((2, 0)), True)), None)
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
        PilotCondition(None, 80, 0, 12, PilotState.NORMAL, 0, 30000, 0, 0, 0),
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
    items = sorted((*WEAPONS_HEADER, *weapons), key=lambda item: item.top)
    return replace(reading, weapon_skill_list=WeaponSkillList(tuple(items), LIST_VIEW))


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


def pressed(planner: Factory) -> MapSync:
    plan = planner()
    action = plan.decide(given(on(OVERVIEW, 1.0), history((1.0, LOCKED))))
    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__enemy_panel_tap"
    return plan


def test_on_a_finished_map_the_planner_presses_the_panel_of_the_locked_enemy(planner: Factory):
    action = planner().decide(given(on(OVERVIEW, 1.0), history((1.0, LOCKED))))

    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__enemy_panel_tap"
    assert {outcome.then.screen for outcome in action.operation.outcomes} >= {SUMMARY, TAB}


def test_the_planner_tells_the_phase_of_the_map_sync(planner: Factory):
    plan = planner()
    assert plan.phase is MapSyncPhase.EXPLORE

    # The enemy has no brief yet, so the map is complete and not finished.
    plan.decide(given(on(OVERVIEW, 1.0), history((1.0, UNLOCKED))))
    assert plan.phase is MapSyncPhase.CONFIRM_UNITS
    plan.decide(given(on(OVERVIEW, 2.0), history((1.0, UNLOCKED), (2.0, LOCKED))))
    assert plan.phase is MapSyncPhase.HARVEST


def test_on_a_finished_map_the_planner_locks_a_unit_without_its_detail(planner: Factory):
    plan = planner()

    action = plan.decide(given(on(OVERVIEW, 2.0), history((1.0, LOCKED), (2.0, UNLOCKED))))

    assert action == TapEnemy(ScreenCell((1, 1)))


def test_the_planner_presses_the_locked_unit_before_it_locks_another(planner: Factory):
    first = full_map(
        (
            unit(ScreenCell((0, 0)), enemy_selected=True),
            unit(ScreenCell((1, 1))),
            unit(ScreenCell((2, 0)), True),
        ),
        panel(4),
    )
    # The unit without a lock comes first in the reading.
    second = full_map(
        (
            unit(ScreenCell((0, 0))),
            unit(ScreenCell((1, 1)), enemy_selected=True),
            unit(ScreenCell((2, 0)), True),
        ),
        panel(5),
    )

    action = planner().decide(given(on(OVERVIEW, 2.0), history((1.0, first), (2.0, second))))

    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__enemy_panel_tap"


def test_a_locked_npc_ally_gets_the_press_of_the_right_panel(planner: Factory):
    npc = replace(
        full_map((unit(ScreenCell((1, 1)), selected=True), unit(ScreenCell((2, 0)), True)), None),
        panel=panel(6),
    )

    action = planner().decide(given(on(OVERVIEW, 1.0), history((1.0, npc))))

    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__ally_panel_tap"


def test_while_the_press_has_not_opened_a_page_the_planner_waits(planner: Factory):
    plan = pressed(planner)

    action = plan.decide(given(on(OVERVIEW, 2.0), history((1.0, LOCKED), (2.0, LOCKED))))

    assert action == Wait()


def test_a_press_that_opens_no_page_by_its_deadline_is_pressed_again(planner: Factory):
    plan = pressed(planner)

    action = plan.decide(given(on(OVERVIEW, 20.0), history((1.0, LOCKED), (20.0, LOCKED))))

    assert isinstance(action, UiAction)
    assert action.operation.name == "player_phase_overview__enemy_panel_tap"


def test_after_the_summary_page_the_planner_opens_a_tab(planner: Factory):
    plan = pressed(planner)

    action = plan.decide(
        given(on(SUMMARY, 2.0), history((1.0, LOCKED), details=((2.0, summary_page()),)))
    )

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_summary__detail"


def test_after_a_previous_visit_to_another_tab_the_search_still_opens_and_switches_pages(
    planner: Factory,
):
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


def test_after_a_previous_visit_to_combination_tab_the_search_uses_recalled_tab(planner: Factory):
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


def test_the_planner_waits_on_the_last_tab_for_the_bonus_of_a_raised_total(planner: Factory):
    plan = pressed(planner)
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


def test_after_the_tab_wait_the_planner_goes_on_without_the_bonus(planner: Factory):
    plan = pressed(planner)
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


def test_on_the_tab_the_planner_taps_a_whole_weapon_card_in_its_middle(planner: Factory):
    plan = pressed(planner)
    details = ((2.0, listed(tab_page(ParameterKind.TOTAL), (CARD,))),)

    action = plan.decide(given(on(TAB, 2.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_action__weapon_card"
    assert action.point == (UnitSurvey.CARD_TAP_X, (CARD.top + CARD.bottom) // 2)


def test_on_the_weapon_info_the_planner_reads_it_and_goes_back_to_the_tab(planner: Factory):
    plan = pressed(planner)
    details = ((2.0, listed(tab_page(ParameterKind.TOTAL), (CARD,))),)
    plan.decide(given(on(TAB, 2.0), history((1.0, LOCKED), details=details)))
    details += ((3.0, weapon_info(CARD)),)

    action = plan.decide(given(on(WEAPON_INFO_PAGE, 3.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "weapon_info_in_unit_detail__close"


def test_with_every_weapon_card_read_the_planner_scrolls_the_list(planner: Factory):
    plan = pressed(planner)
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


def weapons_done(plan: MapSync) -> tuple[tuple[float, UnitDetailReading], ...]:
    """Read the summary, then the tab and its list to the end, and return the readings."""
    details: tuple[tuple[float, UnitDetailReading], ...] = ((2.0, summary_page()),)
    plan.decide(given(on(SUMMARY, 2.0), history((1.0, LOCKED), details=details)))
    details += ((3.0, listed(tab_page(ParameterKind.RAISED_TOTAL))),)
    scroll = plan.decide(given(on(TAB, 3.0), history((1.0, LOCKED), details=details)))
    assert isinstance(scroll, UiAction) and scroll.operation.name == "unit_detail_action__scroll"
    details += ((4.0, listed(tab_page(ParameterKind.BONUS))),)
    return details


def with_rows(reading: UnitDetailReading, kind: ParameterKind) -> UnitDetailReading:
    """The page with the parameter rows of the three tabs, the HP shown as 'kind'.

    The rows blink, so the visit reads each pattern on the later tabs again.
    """
    rows = tab_page(kind)
    return replace(
        reading,
        total_power=rows.total_power,
        mech_parameters=rows.mech_parameters,
        pilot_parameters=rows.pilot_parameters,
    )


ABILITIES_ROWS = with_rows(ABILITIES, ParameterKind.RAISED_TOTAL)
COMBINATION_ROWS = with_rows(COMBINATION, ParameterKind.BONUS)


def abilities_done(plan: MapSync) -> tuple[tuple[float, UnitDetailReading], ...]:
    """Read every page of the detail up to the end of the ability list."""
    details = weapons_done(plan)
    plan.decide(given(on(TAB, 4.0), history((1.0, LOCKED), details=details)))
    details += ((5.0, ABILITIES_ROWS),)
    scroll = plan.decide(given(on(ABILITY_PAGE, 5.0), history((1.0, LOCKED), details=details)))
    assert isinstance(scroll, UiAction) and scroll.operation.name == "unit_detail_ability__scroll"
    assert not scroll.reverse
    details += ((6.0, ABILITIES_ROWS),)
    return details


def finished_visit(plan: MapSync) -> tuple[tuple[float, UnitDetailReading], ...]:
    """Read every page of the detail up to the end of the '組合資訊' tab."""
    details = abilities_done(plan)
    plan.decide(given(on(ABILITY_PAGE, 6.0), history((1.0, LOCKED), details=details)))
    details += ((7.0, COMBINATION_ROWS),)
    scroll = plan.decide(given(on(STATE_PAGE, 7.0), history((1.0, LOCKED), details=details)))
    assert isinstance(scroll, UiAction) and scroll.operation.name == "unit_detail_state__scroll"
    assert not scroll.reverse
    details += ((8.0, COMBINATION_ROWS),)
    return details


def test_a_summary_with_a_mech_property_slot_opens_the_mech_property_list(planner: Factory):
    plan = pressed(planner)
    details = ((2.0, summary_page(slot=True)),)

    action = plan.decide(given(on(SUMMARY, 2.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_summary__mech_property"


def test_on_the_mech_property_list_the_planner_reads_it_and_closes_it(planner: Factory):
    plan = pressed(planner)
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


def test_a_summary_without_a_mech_property_slot_goes_on_without_the_tap(planner: Factory):
    plan = pressed(planner)
    details = ((2.0, summary_page(slot=False)),)

    action = plan.decide(given(on(SUMMARY, 2.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_summary__detail"


def test_after_the_weapon_list_the_planner_opens_the_ability_tab(planner: Factory):
    plan = pressed(planner)
    details = weapons_done(plan)

    action = plan.decide(given(on(TAB, 4.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert {outcome.then.screen for outcome in action.operation.outcomes} == {ABILITY_PAGE}


def test_a_weapon_list_without_its_top_scrolls_up(planner: Factory):
    plan = pressed(planner)
    middle = WeaponSkillList((), LIST_VIEW)
    details = ((2.0, replace(tab_page(ParameterKind.TOTAL), weapon_skill_list=middle)),)

    action = plan.decide(given(on(TAB, 2.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_action__scroll"
    assert action.reverse


def test_an_ability_list_without_its_top_scrolls_up(planner: Factory):
    plan = pressed(planner)
    details = weapons_done(plan)
    plan.decide(given(on(TAB, 4.0), history((1.0, LOCKED), details=details)))
    assert ABILITIES.ability_list is not None
    middle = replace(ABILITIES.ability_list, slices=())
    details += ((5.0, replace(ABILITIES, ability_list=middle)),)

    action = plan.decide(given(on(ABILITY_PAGE, 5.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_ability__scroll"
    assert action.reverse


def test_after_the_ability_list_the_planner_opens_the_combination_tab(planner: Factory):
    plan = pressed(planner)
    details = abilities_done(plan)

    action = plan.decide(given(on(ABILITY_PAGE, 6.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert {outcome.then.screen for outcome in action.operation.outcomes} == {STATE_PAGE}


def test_a_combination_tab_without_its_top_scrolls_up(planner: Factory):
    plan = pressed(planner)
    details = abilities_done(plan)
    plan.decide(given(on(ABILITY_PAGE, 6.0), history((1.0, LOCKED), details=details)))
    assert COMBINATION.combination_info is not None
    middle = replace(COMBINATION.combination_info, slices=())
    details += ((7.0, replace(COMBINATION, combination_info=middle)),)

    action = plan.decide(given(on(STATE_PAGE, 7.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_state__scroll"
    assert action.reverse


def test_with_each_page_and_tab_read_the_planner_closes_the_detail(planner: Factory):
    plan = pressed(planner)
    details = finished_visit(plan)

    action = plan.decide(given(on(STATE_PAGE, 8.0), history((1.0, LOCKED), details=details)))

    assert isinstance(action, UiAction)
    assert action.operation.name == "unit_detail_state__close"


def test_back_on_the_overview_the_readings_go_to_the_unit_and_the_survey_finishes(planner: Factory):
    plan = pressed(planner)
    details = finished_visit(plan)
    plan.decide(given(on(STATE_PAGE, 8.0), history((1.0, LOCKED), details=details)))
    back = given(on(OVERVIEW, 9.0), history((1.0, LOCKED), (9.0, LOCKED), details=details))

    tap = plan.decide(back)

    assert tap == TapAlly(ScreenCell((2, 0)))
    assert plan.details == {(1, 1): tuple(reading for _, reading in details)}
    assert not plan.finished()
    page = replace(summary_page(), faction_label=FactionLabel.PLAYER)
    senses = back.history
    steps: list[MapSyncAction] = []
    pages = (
        (SUMMARY, page),
        (TAB, listed(tab_page(ParameterKind.RAISED_TOTAL))),
        (TAB, listed(tab_page(ParameterKind.BONUS))),
        (ABILITY_PAGE, ABILITIES_ROWS),
        (ABILITY_PAGE, ABILITIES_ROWS),
        (STATE_PAGE, COMBINATION_ROWS),
        (STATE_PAGE, COMBINATION_ROWS),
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
    assert plan.details[WorldCell((2, 0))] == tuple(detail for _, detail in pages)
    assert plan.panels == {(2, 0): in_menu.panel}
    for lists in (plan.lists, plan.abilities, plan.combinations, plan.mech_properties):
        assert lists[WorldCell((2, 0))] is not None
    surveyed = plan.lists[WorldCell((1, 1))]
    assert surveyed is not None and surveyed.weapons == ()
    assert plan.abilities[WorldCell((1, 1))] is not None
    combination = plan.combinations[WorldCell((1, 1))]
    assert combination is not None
    assert [tag.applied_bonus for tag in combination.mech_tags] == [False]
    assert [tag.applied_bonus for tag in combination.pilot_tags] == [True]
    assert plan.mech_properties == {(1, 1): (), (2, 0): ()}
    assert plan.finished()


def test_a_controlled_unit_whose_menu_does_not_open_is_tapped_again(planner: Factory):
    plan = planner()
    alone = full_map((unit(ScreenCell((2, 0)), True),), None)
    first = plan.decide(given(on(OVERVIEW, 1.0), history((1.0, alone))))
    waiting = plan.decide(given(on(OVERVIEW, 3.0), history((1.0, alone), (3.0, alone))))
    retry = plan.decide(given(on(OVERVIEW, 7.0), history((1.0, alone), (3.0, alone), (7.0, alone))))

    assert first == TapAlly(ScreenCell((2, 0)))
    assert waiting == Wait()
    assert retry == TapAlly(ScreenCell((2, 0)))
    assert not plan.finished()


def test_in_the_menu_the_planner_presses_twice_then_returns_to_overview_and_retries(
    planner: Factory,
):
    plan = planner()
    alone = full_map((unit(ScreenCell((2, 0)), True),), None)
    in_menu = replace(alone, panel=panel(9))
    senses = (Sensed(still(1.0), OVERVIEW, map=alone),)
    assert plan.decide(replace(on(OVERVIEW, 1.0), history=senses)) == TapAlly(ScreenCell((2, 0)))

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
    assert plan.decide(replace(on(OVERVIEW, 90.0), history=senses)) == TapAlly(ScreenCell((2, 0)))


def test_the_terrain_boxes_of_the_survey_move_to_the_map_cells(planner: Factory):
    plan = planner()
    whole = full_map((unit(ScreenCell((2, 0)), True),), None)
    marked = replace(whole, tap_mark=TapMarkReading(ScreenCell((1, 1)), (Terrain.GROUND,)))

    plan.decide(given(on(OVERVIEW, 1.0), history((1.0, marked))))

    assert plan.terrain_boxes == {(1, 1): frozenset({Terrain.GROUND})}


def test_a_cell_with_two_different_boxes_is_left_to_the_terrain_step(planner: Factory):
    plan = planner()
    whole = full_map((unit(ScreenCell((2, 0)), True),), None)
    first = replace(whole, tap_mark=TapMarkReading(ScreenCell((1, 1)), (Terrain.GROUND,)))
    second = replace(whole, tap_mark=TapMarkReading(ScreenCell((1, 1)), (Terrain.SPACE,)))

    plan.decide(given(on(OVERVIEW, 2.0), history((1.0, first), (2.0, second))))

    assert plan.terrain_boxes == {}


class Survey:
    """Give the planner one sense at a time."""

    def __init__(self, planner: Factory) -> None:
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
COMBINATION_PAGES = ((STATE_PAGE, COMBINATION_ROWS), (STATE_PAGE, COMBINATION_ROWS))
PRESS = "player_phase_overview__enemy_panel_tap"


def pressed_again(action: MapSyncAction) -> bool:
    return isinstance(action, UiAction) and action.operation.name == PRESS


def test_a_visit_with_a_gap_is_repeated_only_on_the_unread_tab(planner: Factory) -> None:
    run = Survey(planner)
    assert pressed_again(run.see(OVERVIEW))
    run.visit(
        *FIRST_PAGES,
        (ABILITY_PAGE, ABILITIES_ROWS),
        (ABILITY_PAGE, BROKEN_ABILITIES),
        *COMBINATION_PAGES,
    )

    assert pressed_again(run.see(OVERVIEW))
    assert run.plan.abilities[WorldCell((1, 1))] is None
    kept = (run.plan.lists[WorldCell((1, 1))], run.plan.combinations[WorldCell((1, 1))])
    names = run.visit(
        (SUMMARY, summary_page()), (ABILITY_PAGE, ABILITIES_ROWS), (ABILITY_PAGE, ABILITIES_ROWS)
    )

    assert names == [
        "unit_detail_summary__detail",
        "unit_detail_ability__scroll",
        "unit_detail_ability__close",
    ]
    assert run.see(OVERVIEW) == TapAlly(ScreenCell((2, 0)))
    assert run.plan.abilities[WorldCell((1, 1))] is not None
    assert (run.plan.lists[WorldCell((1, 1))], run.plan.combinations[WorldCell((1, 1))]) == kept
    assert run.plan.gaps[WorldCell((1, 1))] == ()


def test_a_gap_stays_after_two_more_visits(planner: Factory) -> None:
    run = Survey(planner)
    broken = ((ABILITY_PAGE, ABILITIES_ROWS), (ABILITY_PAGE, BROKEN_ABILITIES))
    assert pressed_again(run.see(OVERVIEW))
    run.visit(*FIRST_PAGES, *broken, *COMBINATION_PAGES)
    for _ in range(MapSyncPlanner.MAX_REVISITS):
        assert pressed_again(run.see(OVERVIEW))
        run.visit((SUMMARY, summary_page()), *broken)

    assert run.see(OVERVIEW) == TapAlly(ScreenCell((2, 0)))
    (gap,) = run.plan.gaps[WorldCell((1, 1))]
    assert (gap.part, gap.reason) == (
        Part.ABILITIES,
        "a frame does not register with the frame before",
    )


def test_a_press_that_misses_on_a_revisit_counts_as_a_revisit(planner: Factory) -> None:
    run = Survey(planner)
    broken = ((ABILITY_PAGE, ABILITIES_ROWS), (ABILITY_PAGE, BROKEN_ABILITIES))
    assert pressed_again(run.see(OVERVIEW))
    run.visit(*FIRST_PAGES, *broken, *COMBINATION_PAGES)
    presses = 0
    action = run.see(OVERVIEW)
    while pressed_again(action) and presses < 10:
        presses += 1
        # No page shows by the deadline of the press.
        action = run.see(OVERVIEW, wait=30)

    assert presses == MapSyncPlanner.MAX_REVISITS
    assert action == TapAlly(ScreenCell((2, 0)))
    assert run.plan.lists[WorldCell((1, 1))] is not None


def test_present_modifier_effects_do_not_repeat_the_visit(planner: Factory) -> None:
    run = Survey(planner)
    assert COMBINATION.combination_info is not None
    effects = ModifierEffects(ModifierEffectState.PRESENT, COMBINATION_CROP.image)
    present = replace(
        COMBINATION_ROWS,
        combination_info=replace(COMBINATION.combination_info, modifier_effects=effects),
    )
    assert pressed_again(run.see(OVERVIEW))
    run.visit(
        *FIRST_PAGES,
        (ABILITY_PAGE, ABILITIES_ROWS),
        (ABILITY_PAGE, ABILITIES_ROWS),
        (STATE_PAGE, present),
        (STATE_PAGE, present),
    )

    assert run.see(OVERVIEW) == TapAlly(ScreenCell((2, 0)))
    (gap,) = run.plan.gaps[WorldCell((1, 1))]
    assert gap.field == "combination.modifier_effects"
