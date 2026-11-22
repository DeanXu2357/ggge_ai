from __future__ import annotations

import pytest

from ggge_ai_2.uisim.chart import Chart, Gesture, ScreenChart, Target, Transition
from ggge_ai_2.uisim.chart_data import CHART
from ggge_ai_2.uisim.chart_sim import LONG_PRESS_SECONDS, SWIPE_SECONDS, WAIT_SECONDS, ChartUiSim
from ggge_ai_2.uisim.contract import (
    DangerBand,
    Operation,
    Outcome,
    RatioRect,
    ScreenHistory,
    UiAutoMode,
    UiGesture,
    UiScreen,
    UiState,
    UiSwipe,
    UiTap,
)

SIM = ChartUiSim(CHART)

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
    transition = Transition("scroll", rect, (Target(UiScreen.SERIES_LIST),), 5.0, gesture)
    sim = ChartUiSim(Chart({UiScreen.SERIES_LIST: ScreenChart((transition,))}, ()))

    (operation,) = sim.successors(UiState(UiScreen.SERIES_LIST), ())

    assert operation.gesture == expected


def test_danger_band_holds_the_forbidden_diamond_row() -> None:
    band = SIM.danger_band(UiState(UiScreen.AP_RECOVERY_OVERLAY))

    assert band == DangerBand((RatioRect(0.309, 0.529, 0.703, 0.802),))
    assert "ap_recovery_overlay__diamond" not in _names(UiState(UiScreen.AP_RECOVERY_OVERLAY))


def test_danger_band_is_empty_without_forbidden_buttons() -> None:
    assert SIM.danger_band(UiState(MENU)) == DangerBand()
