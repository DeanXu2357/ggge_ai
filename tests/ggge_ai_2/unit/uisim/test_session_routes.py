from __future__ import annotations

from pathlib import Path

import pytest

from ggge_ai_2.uisearch.bfs import BfsUiSearch
from ggge_ai_2.uisearch.contract import UiPath
from ggge_ai_2.uisim.chart_sim import ChartUiSim
from ggge_ai_2.uisim.contract import Operation, UiScreen, UiState
from ggge_ai_2.uisim.stages import load_chart

REAL_STAGES = Path(__file__).resolve().parents[4] / "assets" / "ui_stages" / "stages.json"
SEARCH = BfsUiSearch(ChartUiSim(load_chart(REAL_STAGES)))
OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW


def _names(start: UiScreen, goal: UiScreen) -> list[str]:
    path = SEARCH.shortest_moves(UiState(start), (), goal, _any)
    assert isinstance(path, UiPath)
    return [move.operation.name for move in path.moves]


def _any(operation: Operation) -> bool:
    return True


def test_the_battle_menu_leads_to_the_retry_check() -> None:
    assert _names(OVERVIEW, UiScreen.RETRY_BATTLE_CHECK) == [
        "player_phase_overview__battle_menu",
        "battle_main_setting__retry",
    ]


def test_error_300_leads_back_to_the_battle_map() -> None:
    assert _names(UiScreen.ERROR_300_NOTIFY, OVERVIEW) == [
        "error_300_notify__return_to_title",
        "game_title__start",
        "resume_battle_check__sortie_again",
        "battle_info_preview__tap_next",
    ]


def test_the_download_leads_back_to_the_battle_map() -> None:
    assert _names(UiScreen.DOWNLOAD_CHECK, OVERVIEW) == [
        "download_check__download",
        "download_progress__wait",
        "game_title__start",
        "resume_battle_check__sortie_again",
        "battle_info_preview__tap_next",
    ]


def test_the_cancel_of_the_retry_check_goes_back_to_the_battle_menu() -> None:
    assert _names(UiScreen.RETRY_BATTLE_CHECK, UiScreen.BATTLE_MAIN_SETTING) == [
        "retry_battle_check__cancel"
    ]


def test_leaving_the_interrupted_battle_goes_to_the_hall() -> None:
    assert _names(UiScreen.RESUME_BATTLE_CHECK, UiScreen.HALL_PAGE) == [
        "resume_battle_check__leave"
    ]


@pytest.mark.parametrize(
    ("start", "button"),
    [
        (UiScreen.DAY_CHANGE_NOTIFY, "day_change_notify__go_home"),
        (UiScreen.LOGIN_PAGE, "login_page__next"),
        (UiScreen.EVENT_LOGIN_PAGE, "event_login_page__next"),
        (UiScreen.GAME_NEWS_ALL, "game_news_all__close"),
    ],
)
def test_each_page_of_a_new_day_leads_to_the_hall(start: UiScreen, button: str) -> None:
    assert _names(start, UiScreen.HALL_PAGE) == [button]


def test_the_hall_leads_to_the_sortie_preparation() -> None:
    assert _names(UiScreen.HALL_PAGE, UiScreen.SORTIE_PREP) == [
        "hall_page__nav_stage",
        "stage_chosen__main_stage",
        "series_list__series",
        "series_stage_info__select",
        "story_stage_list__sortie_prepare",
    ]


def test_the_back_buttons_lead_from_the_sortie_preparation_to_the_stage_page() -> None:
    assert _names(UiScreen.SORTIE_PREP, UiScreen.STORY_STAGE_LIST) == ["sortie_prep__back"]
    assert _names(UiScreen.STORY_STAGE_LIST, UiScreen.STAGE_CHOSEN) == [
        "story_stage_list__back",
        "series_list__back",
    ]


@pytest.mark.parametrize(
    "start",
    [
        UiScreen.BATTLE_MAIN_SETTING,
        UiScreen.SELECT_ACTION_IN_BATTLE,
        UiScreen.SELECT_WEAPON_IN_BATTLE,
        UiScreen.BATTLE_PREP_ATTACK,
        UiScreen.BATTLE_INFO_PREVIEW,
        UiScreen.WIN_CONDITION_OVERLAY,
        UiScreen.ROSTER_LIST_ALLY,
    ],
)
def test_the_way_to_the_map_does_not_restart_the_battle(start: UiScreen) -> None:
    assert "retry_battle_check__retry" not in _names(start, OVERVIEW)
