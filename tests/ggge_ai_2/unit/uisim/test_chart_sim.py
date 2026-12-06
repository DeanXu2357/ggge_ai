from __future__ import annotations

from pathlib import Path

import pytest

from ggge_ai_2.uisim.chart import (
    AutoButton,
    Chart,
    Gesture,
    ScreenChart,
    Transition,
    UnitListButton,
)
from ggge_ai_2.uisim.chart_sim import LONG_PRESS_SECONDS, SWIPE_SECONDS, WAIT_SECONDS, ChartUiSim
from ggge_ai_2.uisim.contract import (
    DangerBand,
    Operation,
    Outcome,
    RatioRect,
    ScreenHistory,
    UiAutoMode,
    UiGesture,
    UiOperation,
    UiScreen,
    UiState,
    UiSwipe,
    UiTap,
    UiUnitList,
)
from ggge_ai_2.uisim.stages import load_chart

REAL_STAGES = Path(__file__).resolve().parents[4] / "assets" / "ui_stages" / "stages.json"
SIM = ChartUiSim(load_chart(REAL_STAGES))

ACTION = UiScreen.SELECT_ACTION_IN_BATTLE
WEAPON = UiScreen.SELECT_WEAPON_IN_BATTLE
MENU = UiScreen.BATTLE_MAIN_SETTING
OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW
ALLY = UiScreen.ROSTER_LIST_ALLY
STATE_ROSTER = UiScreen.UNIT_DETAIL_STATE_ROSTER
ROSTER_PAGES = [
    STATE_ROSTER,
    UiScreen.UNIT_DETAIL_ACTION_ROSTER,
    UiScreen.UNIT_DETAIL_ABILITY_ROSTER,
    UiScreen.UNIT_DETAIL_SUMMARY_ROSTER,
]


def _operation(state: UiState, name: str, history: ScreenHistory = ()) -> Operation:
    return next(operation for operation in SIM.successors(state, history) if operation.name == name)


def _names(state: UiState) -> list[str]:
    return [operation.name for operation in SIM.successors(state, ())]


def _screens(screen: UiScreen, name: str, history: ScreenHistory = ()) -> list[UiScreen]:
    return [outcome.then.screen for outcome in _operation(UiState(screen), name, history).outcomes]


def test_start_battle_outcomes_hop_through_the_clear_view() -> None:
    operation = _operation(UiState(UiScreen.BATTLE_PREP_ATTACK), "battle_prep_attack__start_battle")

    assert [outcome.name for outcome in operation.outcomes] == [
        "challenge_battle_check",
        "non_player_phase_battle_view",
        "player_phase_overview",
        "select_action_in_battle",
        "battle_score_result",
    ]


def test_battle_menu_close_returns_only_to_the_screen_that_opened_the_menu() -> None:
    assert _operation(UiState(MENU), "battle_main_setting__close", (OVERVIEW, WEAPON)).outcomes == (
        Outcome("select_weapon_in_battle", UiState(WEAPON)),
    )


@pytest.mark.parametrize("opener", [ACTION, OVERVIEW])
def test_unit_detail_close_returns_only_to_the_screen_that_opened_the_page(
    opener: UiScreen,
) -> None:
    page = UiScreen.UNIT_DETAIL_SUMMARY

    assert _screens(page, "unit_detail_summary__close", (opener,)) == [opener]


def test_detail_opens_the_tab_seen_last_and_its_close_returns_to_the_opener() -> None:
    state, summary = UiScreen.UNIT_DETAIL_STATE, UiScreen.UNIT_DETAIL_SUMMARY

    assert _screens(summary, "unit_detail_summary__detail", (ACTION, state)) == [state]
    assert _screens(state, "unit_detail_state__close", (ACTION, state, summary)) == [ACTION]


def test_detail_without_a_tab_in_the_history_gives_every_tab() -> None:
    assert _screens(UiScreen.UNIT_DETAIL_SUMMARY, "unit_detail_summary__detail", (ACTION,)) == [
        UiScreen.UNIT_DETAIL_STATE,
        UiScreen.UNIT_DETAIL_ACTION,
        UiScreen.UNIT_DETAIL_ABILITY,
    ]


def test_close_without_the_opening_screen_in_the_history_gives_every_target() -> None:
    assert _screens(UiScreen.BATTLE_PREP_DETAIL, "battle_prep_detail__cancel") == [
        UiScreen.BATTLE_PREP_ATTACK,
        UiScreen.BATTLE_PREP_RESPONSE_ATTACK,
    ]


def test_roster_card_without_a_roster_page_in_the_history_gives_every_roster_page() -> None:
    assert _screens(ALLY, "roster_list_ally__mech_card", (ACTION, MENU)) == ROSTER_PAGES


def test_roster_card_opens_the_roster_page_seen_last() -> None:
    history = (ACTION, MENU, ALLY, UiScreen.UNIT_DETAIL_ABILITY_ROSTER)

    assert _screens(ALLY, "roster_list_ally__mech_card", history) == [
        UiScreen.UNIT_DETAIL_ABILITY_ROSTER
    ]


def test_ally_tab_switches_to_the_enemy_roster() -> None:
    assert _screens(ALLY, "roster_list_ally__tab_enemy") == [UiScreen.ROSTER_LIST_ENEMY]


def test_transitions_without_a_rect_give_no_operation() -> None:
    assert "select_action_in_battle__ally_unit_icon" not in _names(UiState(ACTION))
    assert SIM.successors(UiState(UiScreen.ROSTER_LIST_ENEMY), (ACTION, MENU)) == ()


def test_closes_through_the_roster_return_to_the_screen_that_opened_the_menu() -> None:
    to_roster = (ACTION, MENU, ALLY)

    assert _screens(STATE_ROSTER, "unit_detail_state_roster__close", to_roster) == [ALLY]
    assert _screens(ALLY, "roster_list_ally__close", (*to_roster, STATE_ROSTER)) == [MENU]
    assert _screens(MENU, "battle_main_setting__close", (*to_roster, STATE_ROSTER, ALLY)) == [
        ACTION
    ]


def test_auto_is_carried_only_into_screens_with_an_auto_button() -> None:
    state = UiState(ACTION, auto=UiAutoMode.SEMI)
    weapon = _operation(state, "select_action_in_battle__select_weapon")
    menu = _operation(state, "select_action_in_battle__battle_menu")

    assert [outcome.then for outcome in weapon.outcomes] == [UiState(WEAPON, UiAutoMode.SEMI)]
    assert [outcome.then for outcome in menu.outcomes] == [UiState(MENU)]


@pytest.mark.parametrize(
    ("mode", "then", "label"),
    [
        (UiAutoMode.FULL, UiAutoMode.SEMI, "auto_semi"),
        (UiAutoMode.SEMI, UiAutoMode.MANUAL, "auto_manual"),
        (UiAutoMode.MANUAL, UiAutoMode.FULL, "auto_full"),
    ],
)
def test_auto_toggle_moves_to_the_next_mode_in_the_cycle(
    mode: UiAutoMode, then: UiAutoMode, label: str
) -> None:
    state = UiState(UiScreen.PLAYER_PHASE_OVERVIEW, auto=mode)

    operation = _operation(state, "player_phase_overview__auto")

    assert operation.gesture == UiTap(((0.743 + 0.812) / 2, (0.016 + 0.079) / 2))
    assert operation.outcomes == (
        Outcome(label, UiState(UiScreen.PLAYER_PHASE_OVERVIEW, auto=then)),
    )


def test_auto_toggle_needs_a_known_auto_mode() -> None:
    assert "player_phase_overview__auto" not in _names(UiState(UiScreen.PLAYER_PHASE_OVERVIEW))


def test_wait_lists_the_game_moves_then_the_stay() -> None:
    state = UiState(UiScreen.NON_PLAYER_PHASE_BATTLE_VIEW)

    (operation,) = SIM.successors(state, ())

    assert operation.name == "non_player_phase_battle_view__wait"
    assert operation.gesture is None
    assert operation.deadline == WAIT_SECONDS
    assert [outcome.name for outcome in operation.outcomes] == [
        "battle_prep_response_attack",
        "exp_reward_result",
        "player_phase_overview",
        "battle_score_result",
        "non_player_phase_battle_view",
    ]


@pytest.mark.parametrize(
    ("gesture", "expected"),
    [
        (Gesture.TAP, UiTap((0.5, 0.5))),
        (Gesture.LONG_PRESS, UiSwipe((0.5, 0.5), (0.5, 0.5), LONG_PRESS_SECONDS)),
        (Gesture.SWIPE_X, UiSwipe((0.8, 0.5), (0.2, 0.5), SWIPE_SECONDS)),
        (Gesture.SWIPE_Y, UiSwipe((0.5, 0.8), (0.5, 0.2), SWIPE_SECONDS)),
    ],
)
def test_gesture_acts_inside_the_rect(gesture: Gesture, expected: UiGesture) -> None:
    rect = RatioRect(0.0, 0.0, 1.0, 1.0)
    transition = Transition("scroll", rect, (UiScreen.SERIES_LIST,), 5.0, gesture)
    sim = ChartUiSim(Chart({UiScreen.SERIES_LIST: ScreenChart((transition,))}, ()))

    (operation,) = sim.successors(UiState(UiScreen.SERIES_LIST), ())

    assert operation.gesture == expected


def test_danger_band_holds_the_forbidden_diamond_row() -> None:
    band = SIM.danger_band(UiState(UiScreen.AP_RECOVERY_OVERLAY))

    assert band == DangerBand((RatioRect(0.309, 0.529, 0.703, 0.802),))
    assert "ap_recovery_overlay__diamond" not in _names(UiState(UiScreen.AP_RECOVERY_OVERLAY))


def test_danger_band_is_empty_without_forbidden_buttons() -> None:
    assert SIM.danger_band(UiState(MENU)) == DangerBand()


RECT = RatioRect(0.25, 0.25, 0.75, 0.75)
LOW_RECT = RatioRect(0.25, 0.75, 0.75, 0.95)


def _overview_sim() -> ChartUiSim:
    transitions = (
        Transition("enemy", RECT, (OVERVIEW,), 5.0),
        Transition("card", RECT, (ACTION,), 5.0),
    )
    auto = AutoButton("player_phase_overview__auto", RECT, 5.0)
    unit_list = UnitListButton("player_phase_overview__unit_list", RECT, LOW_RECT, 5.0)
    return ChartUiSim(Chart({OVERVIEW: ScreenChart(transitions, auto, unit_list)}, ()))


def _overview_operation(state: UiState, name: str) -> Operation:
    return next(op for op in _overview_sim().successors(state, ()) if op.name == name)


@pytest.mark.parametrize(
    ("state", "then", "point"),
    [
        (UiUnitList.OPEN, UiUnitList.CLOSED, (0.5, 0.5)),
        (UiUnitList.CLOSED, UiUnitList.OPEN, (0.5, 0.85)),
    ],
)
def test_unit_list_toggle_taps_the_button_where_the_state_puts_it(
    state: UiUnitList, then: UiUnitList, point: tuple[float, float]
) -> None:
    before = UiState(OVERVIEW, unit_list=state)

    operation = _overview_operation(before, "player_phase_overview__unit_list")

    assert isinstance(operation.gesture, UiTap)
    assert operation.gesture.point == pytest.approx(point)
    assert operation.outcomes == (
        Outcome(f"unit_list_{then.value}", UiState(OVERVIEW, unit_list=then)),
    )


def test_unit_list_toggle_needs_a_known_unit_list_state() -> None:
    names = [op.name for op in _overview_sim().successors(UiState(OVERVIEW), ())]

    assert "player_phase_overview__unit_list" not in names


def test_auto_toggle_keeps_the_unit_list() -> None:
    state = UiState(OVERVIEW, auto=UiAutoMode.MANUAL, unit_list=UiUnitList.CLOSED)

    operation = _overview_operation(state, "player_phase_overview__auto")

    assert operation.outcomes[0].then == UiState(
        OVERVIEW, auto=UiAutoMode.FULL, unit_list=UiUnitList.CLOSED
    )


def test_unit_list_stays_on_the_same_screen_and_is_unknown_on_another() -> None:
    state = UiState(OVERVIEW, unit_list=UiUnitList.CLOSED)

    same = _overview_operation(state, "enemy").outcomes[0].then
    other = _overview_operation(state, "card").outcomes[0].then

    assert same.unit_list is UiUnitList.CLOSED
    assert other.unit_list is None


def test_real_unit_list_toggle_on_the_overview() -> None:
    state = UiState(OVERVIEW, unit_list=UiUnitList.CLOSED)

    operation = _operation(state, "player_phase_overview__unit_list")

    assert isinstance(operation.gesture, UiTap)
    assert operation.gesture.point == pytest.approx((0.847, 0.926))
    assert [outcome.then for outcome in operation.outcomes] == [
        UiState(OVERVIEW, unit_list=UiUnitList.OPEN)
    ]


WEAPON_SKILL_TAB = UiScreen.UNIT_DETAIL_ACTION
WEAPON_INFO_IN_DETAIL = UiScreen.WEAPON_INFO_IN_UNIT_DETAIL


def test_weapon_skill_tab_scroll_stays_on_the_tab_with_a_slow_swipe() -> None:
    operation = _operation(UiState(WEAPON_SKILL_TAB), UiOperation.UNIT_DETAIL_ACTION_SCROLL)

    assert [outcome.then.screen for outcome in operation.outcomes] == [WEAPON_SKILL_TAB]
    assert isinstance(operation.gesture, UiSwipe)
    assert operation.gesture.duration == 2.0
    start, end = operation.gesture.start, operation.gesture.end
    assert start[0] == end[0]
    assert round((start[1] - end[1]) * 1080) == 250


def test_weapon_card_opens_the_weapon_info_and_lets_the_planner_pick_the_point() -> None:
    operation = _operation(UiState(WEAPON_SKILL_TAB), UiOperation.UNIT_DETAIL_ACTION_WEAPON_CARD)

    assert [outcome.then.screen for outcome in operation.outcomes] == [WEAPON_INFO_IN_DETAIL]
    assert isinstance(operation.gesture, UiTap)
    assert operation.gesture.area is not None


def test_weapon_info_in_unit_detail_closes_back_to_the_weapon_skill_tab() -> None:
    history = (OVERVIEW, WEAPON_SKILL_TAB)

    screens = _screens(WEAPON_INFO_IN_DETAIL, "weapon_info_in_unit_detail__close", history)

    assert screens == [WEAPON_SKILL_TAB]


def test_tap_of_a_fixed_button_has_no_area() -> None:
    operation = _operation(UiState(WEAPON_SKILL_TAB), "unit_detail_action__tab_combo")

    assert isinstance(operation.gesture, UiTap)
    assert operation.gesture.area is None


ABILITY_TAB = UiScreen.UNIT_DETAIL_ABILITY
SUMMARY = UiScreen.UNIT_DETAIL_SUMMARY
MECH_PROPERTY_LIST_IN_DETAIL = UiScreen.MECH_PROPERTY_LIST_IN_UNIT_DETAIL


def test_ability_tab_scroll_stays_on_the_tab_with_a_slow_swipe() -> None:
    operation = _operation(UiState(ABILITY_TAB), UiOperation.UNIT_DETAIL_ABILITY_SCROLL)

    assert [outcome.then.screen for outcome in operation.outcomes] == [ABILITY_TAB]
    assert isinstance(operation.gesture, UiSwipe)
    assert operation.gesture.duration == 2.0
    start, end = operation.gesture.start, operation.gesture.end
    assert start[0] == end[0]
    assert round((start[1] - end[1]) * 1080) == 250


def test_combination_tab_scroll_stays_on_the_tab_with_a_slow_swipe() -> None:
    tab = UiScreen.UNIT_DETAIL_STATE
    operation = _operation(UiState(tab), UiOperation.UNIT_DETAIL_STATE_SCROLL)

    assert [outcome.then.screen for outcome in operation.outcomes] == [tab]
    assert isinstance(operation.gesture, UiSwipe)
    assert operation.gesture.duration == 2.0
    start, end = operation.gesture.start, operation.gesture.end
    assert start[0] == end[0]
    assert round((start[1] - end[1]) * 1080) == 250


def test_mech_property_slot_opens_the_mech_property_list() -> None:
    operation = _operation(UiState(SUMMARY), UiOperation.UNIT_DETAIL_SUMMARY_MECH_PROPERTY)

    assert [outcome.then.screen for outcome in operation.outcomes] == [MECH_PROPERTY_LIST_IN_DETAIL]
    assert isinstance(operation.gesture, UiTap)


def test_mech_property_list_in_unit_detail_closes_back_to_the_summary() -> None:
    history = (OVERVIEW, SUMMARY)

    screens = _screens(
        MECH_PROPERTY_LIST_IN_DETAIL, "mech_property_list_in_unit_detail__close", history
    )

    assert screens == [SUMMARY]
