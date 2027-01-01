from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

RatioPoint = tuple[float, float]


@dataclass(frozen=True)
class RatioRect:
    left: float
    top: float
    right: float
    bottom: float


@dataclass(frozen=True)
class DangerBand:
    regions: tuple[RatioRect, ...] = ()


class UiScreen(StrEnum):
    STAGE_CHOSEN = "stage_chosen"
    SERIES_LIST = "series_list"
    SERIES_STAGE_INFO = "series_stage_info"
    STORY_STAGE_LIST = "story_stage_list"
    HEADQUARTER = "headquarter"
    ETERNAL_STAGE_LIST = "eternal_stage_list"
    EVENT_STAGE_LIST = "event_stage_list"
    SKIP_STAGE_OVERLAY = "skip_stage_overlay"
    SKIP_RESULT_LIST = "skip_result_list"
    SORTIE_PREP = "sortie_prep"
    OPTIONAL_PART_LIST = "optional_part_list"
    ROSTER_ALL_EDIT = "roster_all_edit"
    TRAINING_STAGE_LIST = "training_stage_list"
    BATCH_SKIP_OVERLAY = "batch_skip_overlay"
    AP_RECOVERY_OVERLAY = "ap_recovery_overlay"
    AP_RECOVERY_ITEM_CHECK = "ap_recovery_item_check"
    STAGE_ALLOW_LIST = "stage_allow_list"
    DROP_REWARD_RESULT = "drop_reward_result"
    REWARD_DETAIL = "reward_detail"
    DAMAGE_REPORT = "damage_report"
    EVENT_LOGIN_PAGE = "event_login_page"
    PLAYER_PHASE_OVERVIEW = "player_phase_overview"
    SELECT_ACTION_IN_BATTLE = "select_action_in_battle"
    SELECT_SKILL_IN_BATTLE = "select_skill_in_battle"
    SELECT_WEAPON_IN_BATTLE = "select_weapon_in_battle"
    BATTLE_PREP_ATTACK = "battle_prep_attack"
    NON_PLAYER_PHASE_BATTLE_VIEW = "non_player_phase_battle_view"
    BATTLE_PREP_RESPONSE_ATTACK = "battle_prep_response_attack"
    SELECT_WEAPON_IN_BATTLE_RESPONSE = "select_weapon_in_battle_response"
    SELECT_WEAPON_IN_ATTACK_PREPARE = "select_weapon_in_attack_prepare"
    SELECT_SKILL_IN_ATTACK_PREPARE = "select_skill_in_attack_prepare"
    BATTLE_MAIN_SETTING = "battle_main_setting"
    BATTLE_SETTINGS_IN_BATTLE = "battle_settings_in_battle"
    BATTLE_PREP_DETAIL = "battle_prep_detail"
    BATTLE_INFO_PREVIEW = "battle_info_preview"
    CHALLENGE_BATTLE_CHECK = "challenge_battle_check"
    EXP_REWARD_RESULT = "exp_reward_result"
    BATTLE_SCORE_RESULT = "battle_score_result"
    WIN_CONDITION_OVERLAY = "win_condition_overlay"
    ROSTER_LIST_ALLY = "roster_list_ally"
    ROSTER_LIST_ENEMY = "roster_list_enemy"
    UNIT_DETAIL_STATE = "unit_detail_state"
    UNIT_DETAIL_ACTION = "unit_detail_action"
    UNIT_DETAIL_ABILITY = "unit_detail_ability"
    UNIT_DETAIL_SUMMARY = "unit_detail_summary"
    UNIT_DETAIL_STATE_ROSTER = "unit_detail_state_roster"
    UNIT_DETAIL_ACTION_ROSTER = "unit_detail_action_roster"
    UNIT_DETAIL_ABILITY_ROSTER = "unit_detail_ability_roster"
    UNIT_DETAIL_SUMMARY_ROSTER = "unit_detail_summary_roster"
    MECH_NORMAL_INFO = "mech_normal_info"
    PILOT_NORMAL_INFO = "pilot_normal_info"
    WEAPON_INFO = "weapon_info"
    WEAPON_INFO_IN_UNIT_DETAIL = "weapon_info_in_unit_detail"
    MECH_PROPERTY_LIST_IN_UNIT_DETAIL = "mech_property_list_in_unit_detail"
    GAME_TITLE = "game_title"
    HALL_PAGE = "hall_page"
    DAY_CHANGE_NOTIFY = "day_change_notify"
    LOGIN_PAGE = "login_page"
    GAME_NEWS_ALL = "game_news_all"
    RETRY_BATTLE_CHECK = "retry_battle_check"
    GIVE_UP_BATTLE_CHECK = "give_up_battle_check"
    UNIT_VACANCY_CHECK = "unit_vacancy_check"
    TERRAIN_ADAPTABILITY_CHECK = "terrain_adaptability_check"
    ERROR_300_NOTIFY = "error_300_notify"
    DOWNLOAD_CHECK = "download_check"
    AD_WINDOW = "ad_window"
    DOWNLOAD_PROGRESS = "download_progress"
    RESUME_BATTLE_CHECK = "resume_battle_check"


class UiAutoMode(StrEnum):
    FULL = "full"
    SEMI = "semi"
    MANUAL = "manual"


class UiUnitList(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class UiOperation(StrEnum):
    OVERVIEW_UNIT_LIST = "player_phase_overview__unit_list"
    OVERVIEW_ENEMY_PANEL_TAP = "player_phase_overview__enemy_panel_tap"
    OVERVIEW_ALLY_PANEL_TAP = "player_phase_overview__ally_panel_tap"
    SELECT_ACTION_ALLY_PANEL_TAP = "select_action_in_battle__ally_panel_tap"
    UNIT_DETAIL_ACTION_SCROLL = "unit_detail_action__scroll"
    UNIT_DETAIL_ACTION_WEAPON_CARD = "unit_detail_action__weapon_card"
    UNIT_DETAIL_ABILITY_SCROLL = "unit_detail_ability__scroll"
    UNIT_DETAIL_STATE_SCROLL = "unit_detail_state__scroll"
    UNIT_DETAIL_SUMMARY_MECH_PROPERTY = "unit_detail_summary__mech_property"
    SERIES_LIST_SERIES = "series_list__series"
    SERIES_LIST_SCROLL = "series_list__series_strip"
    SERIES_STAGE_INFO_BACK = "series_stage_info__back"
    SERIES_STAGE_INFO_SELECT = "series_stage_info__select"
    STORY_STAGE_LIST_BACK = "story_stage_list__back"
    STORY_STAGE_LIST_STAGE = "story_stage_list__stage_node"
    STORY_STAGE_LIST_SCROLL = "story_stage_list__stage_strip"
    STORY_STAGE_LIST_SORTIE_PREPARE = "story_stage_list__sortie_prepare"
    SORTIE_PREP_BACK = "sortie_prep__back"
    SORTIE_PREP_SORTIE = "sortie_prep__sortie"


@dataclass(frozen=True)
class UiState:
    screen: UiScreen
    auto: UiAutoMode | None = None
    unit_list: UiUnitList | None = None


# The screens seen before the current screen, oldest first. A screen that stays on view has one
# entry.
ScreenHistory = tuple[UiScreen, ...]


@dataclass(frozen=True)
class UiTap:
    point: RatioPoint
    # The area of a button whose place the screen content gives, such as one card of a
    # list. The planner picks the point inside the area. None for a fixed button.
    area: RatioRect | None = None


@dataclass(frozen=True)
class UiSwipe:
    start: RatioPoint
    end: RatioPoint
    duration: float


@dataclass(frozen=True)
class UiKey:
    code: str


UiGesture = UiTap | UiSwipe | UiKey


@dataclass(frozen=True)
class Outcome:
    name: str
    then: UiState


@dataclass(frozen=True)
class Operation:
    name: str
    precondition: UiState
    gesture: UiGesture | None
    outcomes: tuple[Outcome, ...]
    deadline: float
    cost: float


class UiSim(Protocol):
    def successors(self, state: UiState, history: ScreenHistory) -> Sequence[Operation]: ...

    def danger_band(self, state: UiState) -> DangerBand: ...
