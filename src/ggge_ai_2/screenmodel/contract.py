from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

# A rectangle is (left, top, right, bottom) in frame pixels. Right and bottom are excluded.
Rect = tuple[int, int, int, int]


class ModelScreen(StrEnum):
    PLAYER_PHASE_OVERVIEW = "player_phase_overview"
    SELECT_ACTION_IN_BATTLE = "select_action_in_battle"
    SELECT_WEAPON_IN_BATTLE = "select_weapon_in_battle"
    SELECT_WEAPON_IN_BATTLE_RESPONSE = "select_weapon_in_battle_response"
    SELECT_WEAPON_IN_ATTACK_PREPARE = "select_weapon_in_attack_prepare"
    BATTLE_PREP_ATTACK = "battle_prep_attack"
    BATTLE_PREP_RESPONSE_ATTACK = "battle_prep_response_attack"
    BATTLE_INFO_PREVIEW = "battle_info_preview"
    UNIT_DETAIL_SUMMARY = "unit_detail_summary"
    UNIT_DETAIL_STATE = "unit_detail_state"
    UNIT_DETAIL_ACTION = "unit_detail_action"
    UNIT_DETAIL_ABILITY = "unit_detail_ability"
    UNIT_DETAIL_STATE_ROSTER = "unit_detail_state_roster"
    WEAPON_INFO_IN_UNIT_DETAIL = "weapon_info_in_unit_detail"
    MECH_PROPERTY_LIST_IN_UNIT_DETAIL = "mech_property_list_in_unit_detail"
    BATTLE_MAIN_SETTING = "battle_main_setting"
    GAME_TITLE = "game_title"
    RETRY_BATTLE_CHECK = "retry_battle_check"
    GIVE_UP_BATTLE_CHECK = "give_up_battle_check"
    UNIT_VACANCY_CHECK = "unit_vacancy_check"
    TERRAIN_ADAPTABILITY_CHECK = "terrain_adaptability_check"
    ERROR_300_NOTIFY = "error_300_notify"
    DOWNLOAD_CHECK = "download_check"
    AD_WINDOW = "ad_window"
    DOWNLOAD_PROGRESS = "download_progress"
    RESUME_BATTLE_CHECK = "resume_battle_check"
    HALL_PAGE = "hall_page"
    STAGE_CHOSEN = "stage_chosen"
    SERIES_LIST = "series_list"
    SERIES_STAGE_INFO = "series_stage_info"
    STORY_STAGE_LIST = "story_stage_list"
    SORTIE_PREP = "sortie_prep"


class ModelElement(StrEnum):
    TURN_BOX = "turn_box"
    TOP_LEFT_TITLE = "top_left_title"
    TITLE_BAND = "title_band"
    ROUND_BUTTON = "round_button"
    FAST_FORWARD = "fast_forward"
    TAP_TO_NEXT = "tap_to_next"
    AUTO_KEY = "auto_key"
    UNIT_LIST_BUTTON = "unit_list_button"
    OVERLAY_FRAME = "overlay_frame"
    UNIT_DETAIL_DETAIL_BUTTON = "unit_detail_detail_button"
    UNIT_DETAIL_CLOSE_BUTTON = "unit_detail_close_button"
    UNIT_DETAIL_TITLE = "unit_detail_title"
    UNIT_DETAIL_MECH_PANEL = "unit_detail_mech_panel"
    UNIT_DETAIL_PILOT_PANEL = "unit_detail_pilot_panel"
    UNIT_DETAIL_BOX_WEAPONS = "unit_detail_box_weapons"
    UNIT_DETAIL_BOX_ABILITIES = "unit_detail_box_abilities"
    UNIT_DETAIL_BOX_PARTS = "unit_detail_box_parts"
    UNIT_DETAIL_BOX_PILOT_SKILLS = "unit_detail_box_pilot_skills"
    UNIT_DETAIL_BOX_PILOT_ABILITIES = "unit_detail_box_pilot_abilities"
    UNIT_DETAIL_MECH_CARD = "unit_detail_mech_card"
    UNIT_DETAIL_PILOT_CARD = "unit_detail_pilot_card"
    UNIT_DETAIL_TABS = "unit_detail_tabs"
    UNIT_DETAIL_BOTTOM = "unit_detail_bottom"
    UNIT_DETAIL_WEAPON_CARD = "unit_detail_weapon_card"
    UNIT_DETAIL_SKILL_CARD = "unit_detail_skill_card"
    UNIT_DETAIL_ABILITY_CARD = "unit_detail_ability_card"
    UNIT_DETAIL_ACTION_HEADER = "unit_detail_action_header"
    UNIT_DETAIL_ABILITY_HEADER = "unit_detail_ability_header"
    MENU_KEY = "menu_key"
    END_TURN_BUTTON = "end_turn_button"
    CHANGE_DEPLOY_BUTTON = "change_deploy_button"
    PROMPT = "prompt"
    UNIT_CARD = "unit_card"
    BACK_BUTTON = "back_button"
    STANDBY_BUTTON = "standby_button"
    SKILL_BUTTON = "skill_button"
    SWITCH_TARGET_BUTTON = "switch_target_button"
    SWITCH_UNIT_ARROWS = "switch_unit_arrows"
    CHOICE_BUTTON = "choice_button"
    PILOT_ROW = "pilot_row"
    LEFT_UNIT_PANEL = "left_unit_panel"
    RIGHT_UNIT_PANEL = "right_unit_panel"
    DESCRIPTION_PANEL = "description_panel"
    WEAPON_INFO_TITLE = "weapon_info_title"
    WEAPON_INFO_LEGEND = "weapon_info_legend"
    MECH_PROPERTY_LIST_CORNER = "mech_property_list_corner"
    MECH_PROPERTY_LIST_TITLE = "mech_property_list_title"
    NOTICE_FRAME = "notice_frame"
    NOTICE_TITLE = "notice_title"
    NOTICE_LEFT_BUTTON = "notice_left_button"
    NOTICE_RIGHT_BUTTON = "notice_right_button"
    NOTICE_CENTER_BUTTON = "notice_center_button"
    NOTICE_ERROR_CODE = "notice_error_code"
    NOTICE_MESSAGE = "notice_message"
    AD_FRAME = "ad_frame"
    AD_BUTTON = "ad_button"
    BATTLE_MENU_TITLE = "battle_menu_title"
    BATTLE_MENU_GIVE_UP_BUTTON = "battle_menu_give_up_button"
    BATTLE_MENU_RETRY_BUTTON = "battle_menu_retry_button"
    GAME_TITLE_MENU_BUTTON = "game_title_menu_button"
    GAME_TITLE_DATA_SYNC_BUTTON = "game_title_data_sync_button"
    DOWNLOAD_LABEL = "download_label"
    DOWNLOAD_NOTE = "download_note"
    PAGE_TITLE = "page_title"
    PAGE_BUTTON = "page_button"
    PAGE_BUTTON_LOCK = "page_button_lock"
    SERIES_CHALLENGE_BUTTON = "series_challenge_button"
    SERIES_HISTORY_STAGE_BUTTON = "series_history_stage_button"
    SERIES_ROADMAP_BUTTON = "series_roadmap_button"
    HALL_SORTIE_BUTTON = "hall_sortie_button"
    NAV_BAR = "nav_bar"
    NAV_BUTTON = "nav_button"
    HALL_SIDE_BAR = "hall_side_bar"
    HALL_SIDE_BUTTON = "hall_side_button"
    SERIES_STRIP = "series_strip"
    SERIES_CARD = "series_card"
    ENTRANCE_CARD = "entrance_card"
    ENTRANCE_LOCK = "entrance_lock"
    STAGE_STRIP = "stage_strip"
    STAGE_NODE = "stage_node"
    SELECTED_STAGE = "selected_stage"
    STAGE_STATE = "stage_state"
    STAGE_STARS = "stage_stars"
    STAGE_INFO_PANEL = "stage_info_panel"
    STAGE_SKIP_BUTTON = "stage_skip_button"
    SQUAD_BUTTON = "squad_button"
    UNIT_BLOCK = "unit_block"
    UNIT_BLOCK_STATE = "unit_block_state"
    PILOT_BLOCK = "pilot_block"
    SUPPORT_PICTURE = "support_picture"
    SUPPORT_INFO = "support_info"
    FORMATION_BUTTON = "formation_button"
    FORMATION_BUTTON_LOCK = "formation_button_lock"
    SORTIE_BUTTON = "sortie_button"
    SORTIE_COST = "sortie_cost"


class ModelPhase(StrEnum):
    PLAYER = "player"
    NON_PLAYER = "non_player"


class ModelAutoMode(StrEnum):
    FULL = "full"
    SEMI = "semi"
    MANUAL = "manual"


class ModelUnitList(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class ModelReadingBlock(StrEnum):
    TOTAL_POWER = "total_power"
    MECH_CONDITION = "mech_condition"
    PILOT_CONDITION = "pilot_condition"
    MECH_PARAMETERS = "mech_parameters"
    PILOT_PARAMETERS = "pilot_parameters"
    WEAPON_SKILL_LIST = "weapon_skill_list"
    WEAPON_INFO = "weapon_info"
    ABILITY_LIST = "ability_list"
    MECH_PROPERTY_LIST = "mech_property_list"
    MECH_PROPERTY_SLOT = "mech_property_slot"
    TERRAIN_ADAPTABILITY = "terrain_adaptability"
    FACTION_LABEL = "faction_label"
    COMBINATION_INFO = "combination_info"
    UNIT_NAMES = "unit_names"


@dataclass(frozen=True)
class SeenElement:
    element: ModelElement
    # None when the element has only a shape and no content to read.
    content: str | None
    box: Rect


@dataclass(frozen=True)
class MapRequest:
    chevrons: bool


@dataclass(frozen=True)
class ScrollSection:
    """One section of a scrollable list: its header name and the kind of item under it."""

    name: str
    item: str


@dataclass(frozen=True)
class ScrollStructure:
    """The ordered sections of a scrollable list on one screen."""

    sections: tuple[ScrollSection, ...]
    # Sections whose header must appear on a complete survey of the list.
    required: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScreenJudgment:
    screen: ModelScreen | None
    matched: frozenset[ModelScreen]
    phase: ModelPhase | None
    turn: int | None
    auto: ModelAutoMode | None
    unit_list: ModelUnitList | None
    occlusion: tuple[Rect, ...]
    map: MapRequest | None
    reading_blocks: frozenset[ModelReadingBlock]
    scroll: ScrollStructure | None = None
    # The frame is between two screens: see 'ScreenDefinition.allows'.
    transition: bool = False
    # True when the judged screen reads AUTO and no AUTO mode was read.
    auto_unread: bool = False


class ScreenModel(Protocol):
    def judge(self, elements: Sequence[SeenElement]) -> ScreenJudgment:
        """Return the screen only when exactly one screen matches the elements.

        'matched' lists every screen that matches, also when the screen is None. A popup
        that has no model then reads as no screen, and the agent cannot act on a wrong
        screen.
        """
        ...
