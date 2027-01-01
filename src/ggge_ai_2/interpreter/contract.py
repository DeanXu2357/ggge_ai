from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

import numpy as np

from ggge_ai_2.cells import ScreenCell
from ggge_ai_2.stream.contract import Frame

ScreenPoint = tuple[int, int]


class Screen(StrEnum):
    STAGE_CHOSEN = "stage_chosen"
    SERIES_LIST = "series_list"
    SERIES_STAGE_INFO = "series_stage_info"
    STORY_STAGE_LIST = "story_stage_list"
    SORTIE_PREP = "sortie_prep"
    BATTLE_INFO_PREVIEW = "battle_info_preview"
    PLAYER_PHASE_OVERVIEW = "player_phase_overview"
    SELECT_ACTION_IN_BATTLE = "select_action_in_battle"
    SELECT_WEAPON_IN_BATTLE = "select_weapon_in_battle"
    SELECT_WEAPON_IN_BATTLE_RESPONSE = "select_weapon_in_battle_response"
    SELECT_WEAPON_IN_ATTACK_PREPARE = "select_weapon_in_attack_prepare"
    BATTLE_PREP_ATTACK = "battle_prep_attack"
    BATTLE_PREP_RESPONSE_ATTACK = "battle_prep_response_attack"
    NON_PLAYER_PHASE_BATTLE_VIEW = "non_player_phase_battle_view"
    BATTLE_MAIN_SETTING = "battle_main_setting"
    CHALLENGE_BATTLE_CHECK = "challenge_battle_check"
    BATTLE_SCORE_RESULT = "battle_score_result"
    EXP_REWARD_RESULT = "exp_reward_result"
    DROP_REWARD_RESULT = "drop_reward_result"
    POWER_SAVE_LOCK = "power_save_lock"
    POWER_SAVE_DIM = "power_save_dim"
    LOADING = "loading"
    SIMPLIFY_WEAPON_ANIME = "simplify_weapon_anime"
    EX_WEAPON_ANIME = "ex_weapon_anime"
    BATTLE_CLEAR_VIEW = "battle_clear_view"
    MAP_PASSING = "map_passing"
    UNIT_DETAIL_SUMMARY = "unit_detail_summary"
    UNIT_DETAIL_STATE = "unit_detail_state"
    UNIT_DETAIL_ACTION = "unit_detail_action"
    UNIT_DETAIL_ABILITY = "unit_detail_ability"
    UNIT_DETAIL_STATE_ROSTER = "unit_detail_state_roster"
    WEAPON_INFO_IN_UNIT_DETAIL = "weapon_info_in_unit_detail"
    MECH_PROPERTY_LIST_IN_UNIT_DETAIL = "mech_property_list_in_unit_detail"
    GAME_TITLE = "game_title"
    HALL_PAGE = "hall_page"
    DAY_CHANGE_NOTIFY = "day_change_notify"
    LOGIN_PAGE = "login_page"
    EVENT_LOGIN_PAGE = "event_login_page"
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


class Phase(StrEnum):
    PLAYER = "player"
    NON_PLAYER = "non_player"


class AutoMode(StrEnum):
    FULL = "full"
    SEMI = "semi"
    MANUAL = "manual"


class UnitList(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class SeenCell(StrEnum):
    OCCUPIED = "occupied"
    EMPTY = "empty"
    UNREADABLE = "unreadable"


class SeenEdge(StrEnum):
    TOP = "top"
    BOTTOM = "bottom"
    LEFT = "left"
    RIGHT = "right"


class SeenMarker(StrEnum):
    MOVE_RANGE = "move_range"
    THREAT = "threat"
    WEAPON_RANGE = "weapon_range"
    ENEMY_MOVE_RANGE = "enemy_move_range"


@dataclass(frozen=True)
class SeenUnit:
    # The anchor is the cell of the footprint with the least column and the least row,
    # as 'pos' in the battle engine. A unit cut by the frame edge can have its anchor
    # outside the frame.
    pos: ScreenCell
    size: tuple[int, int]
    # None when the screen does not draw the chevrons, or the frame does not show the place
    # of the chevron above the unit.
    controllable: bool | None
    selected: bool
    enemy_selected: bool
    # True when a cell of the footprint is not a readable cell: an element or the frame edge
    # cuts the unit.
    cropped: bool


class SeenPanelIcon(StrEnum):
    RED = "red"
    BLUE = "blue"
    YELLOW = "yellow"
    GRAY = "gray"


class SeenPilotState(StrEnum):
    NORMAL = "一般"
    STRONG = "強勢"
    SUPER_STRONG = "超強勢"
    SUPER_STRIKE = "超一擊"


# The white mask of a name, cut to the box around its white pixels. Two crops of one name
# differ in some pixels, so compare two names by their similarity. Equality is identity.
@dataclass(frozen=True, eq=False)
class SeenName:
    mask: np.ndarray


@dataclass(frozen=True)
class SeenMechPanel:
    icon: SeenPanelIcon | None
    # The name as the panel shows it, cut with '…' when it is long.
    name: SeenName | None
    hp: int | None
    en: int | None
    hp_change: int | None
    en_change: int | None
    overlay: str | None


@dataclass(frozen=True)
class SeenPilotPanel:
    icon: SeenPanelIcon | None
    name: SeenName | None
    mp: int | None
    mp_max: int | None
    state: SeenPilotState | None
    damage: int | None
    chance_step: int | None


@dataclass(frozen=True)
class SeenUnitPanel:
    mech: SeenMechPanel
    pilot: SeenPilotPanel


class SeenTerrain(StrEnum):
    ATMOSPHERIC = "atmospheric"
    GROUND = "ground"
    SPACE = "space"
    SURFACE = "surface"
    UNDERWATER = "underwater"


# The mark that a tap on an empty cell leaves: a fill on the cell and a terrain box above it.
@dataclass(frozen=True)
class SeenTapMark:
    cell: ScreenCell
    # The icons of the terrain box from left to right. None when the box is outside the frame.
    terrain: tuple[SeenTerrain, ...] | None


@dataclass(frozen=True)
class SeenCellPlace:
    center: ScreenPoint
    # Top left, top right, bottom right, bottom left. The camera tilts down, so a cell is a
    # trapezoid on the screen.
    corners: tuple[ScreenPoint, ScreenPoint, ScreenPoint, ScreenPoint]


# What the camera shows in one frame. Each point is in screen cells: the cell (x, y) is from x to
# x + 1 and from y to y + 1.
@dataclass(frozen=True)
class SeenCameraView:
    # The middle of the screen.
    centre: tuple[float, float]
    # The columns between the side edges of the screen, at its top edge and at its bottom edge, and
    # the rows between those two edges. The camera tilts down, so the bottom has fewer columns.
    top_columns: float
    bottom_columns: float
    rows: float


@dataclass(frozen=True)
class SeenMap:
    cells: Mapping[ScreenCell, SeenCell]
    borders: frozenset[SeenEdge]
    units: tuple[SeenUnit, ...]
    markers: Mapping[ScreenCell, frozenset[SeenMarker]]
    # The place on the screen of each readable cell in this frame.
    places: Mapping[ScreenCell, SeenCellPlace]
    # The panel of the selected unit at the top right.
    panel: SeenUnitPanel | None
    # The panel of the selected enemy at the top left.
    enemy_panel: SeenUnitPanel | None
    camera: SeenCameraView
    tap_mark: SeenTapMark | None
    # The squares under the HUD or the text line of this frame, also beyond a border of the map.
    # What they hold is not known. 'max_covered_cells' also has the squares that the enemy panel, a
    # longer text or the buttons can cover at the same camera place. This frame can show those
    # squares.
    covered_cells: frozenset[ScreenCell] = frozenset()
    max_covered_cells: frozenset[ScreenCell] = frozenset()


class SeenParameterKind(StrEnum):
    # No mark: the number has no bonus.
    TOTAL = "total"
    # The ▲ mark: the total with the bonus.
    RAISED_TOTAL = "raised_total"
    # The + mark: the bonus only.
    BONUS = "bonus"


# The tabs of the unit detail show a number with a bonus in turn as the total and as the
# bonus. 'kind' tells which one the frame shows.
@dataclass(frozen=True)
class SeenParameter:
    value: int
    kind: SeenParameterKind


@dataclass(frozen=True)
class SeenMechCondition:
    level: int | None
    hp: int | None
    en: int | None
    movement: int | None
    power: int | None


@dataclass(frozen=True)
class SeenPilotCondition:
    level: int | None
    sp: int | None
    mp: int | None
    mp_max: int | None
    state: SeenPilotState | None
    damage: int | None
    power: int | None
    support_attack: int | None
    support_defense: int | None
    chance_step: int | None


@dataclass(frozen=True)
class SeenMechParameters:
    level: int | None
    hp: SeenParameter | None
    en: SeenParameter | None
    movement: SeenParameter | None
    attack: SeenParameter | None
    defense: SeenParameter | None
    mobility: SeenParameter | None


@dataclass(frozen=True)
class SeenPilotParameters:
    level: int | None
    ranged: SeenParameter | None
    melee: SeenParameter | None
    awaken: SeenParameter | None
    defense: SeenParameter | None
    reaction: SeenParameter | None
    sp: SeenParameter | None


class SeenListSection(StrEnum):
    WEAPONS = "weapons"
    MECH_SKILLS = "mech_skills"
    PILOT_SKILLS = "pilot_skills"


class SeenCut(StrEnum):
    TOP = "top"
    BOTTOM = "bottom"


@dataclass(frozen=True)
class SeenListHeader:
    # None when the frame cuts the header and shows neither its icon nor its word.
    section: SeenListSection | None
    top: int
    cut: SeenCut | None = None


# A crop of the frame with text for the LLM. Equality is identity.
@dataclass(frozen=True, eq=False)
class SeenText:
    image: np.ndarray
    # True when the crop shows only '無'.
    none: bool = False


@dataclass(frozen=True)
class SeenWeaponCard:
    top: int
    bottom: int
    range: str | None
    power: int | None
    en: int | None
    # A cut card carries no values.
    cut: SeenCut | None = None


@dataclass(frozen=True)
class SeenSkillCard:
    top: int
    bottom: int
    level: int | None
    sp: int | None
    name: SeenText
    description: SeenText
    cut: SeenCut | None = None
    locked: bool | None = None


# The '無' that a section shows when it has no card.
@dataclass(frozen=True)
class SeenEmptyMark:
    top: int
    bottom: int


# One section slice visible in a single scroll frame. 'section' and 'header_top' are None
# for items sitting above the first visible header.
@dataclass(frozen=True)
class SeenSectionSlice[Section: StrEnum, Item]:
    section: Section | None
    header_top: int | None
    items: tuple[Item, ...]


# The list of the '武裝、技能' tab as one frame shows it. Equality is identity: the view is an
# image.
@dataclass(frozen=True, eq=False)
class SeenWeaponSkillList:
    # Every item that the frame shows, from the top of the list area to its bottom.
    items: tuple[SeenListHeader | SeenWeaponCard | SeenSkillCard | SeenEmptyMark, ...]
    view: np.ndarray

    @property
    def headers(self) -> tuple[SeenListHeader, ...]:
        return tuple(item for item in self.items if isinstance(item, SeenListHeader))

    @property
    def weapons(self) -> tuple[SeenWeaponCard, ...]:
        return tuple(item for item in self.items if isinstance(item, SeenWeaponCard))

    @property
    def skills(self) -> tuple[SeenSkillCard, ...]:
        return tuple(item for item in self.items if isinstance(item, SeenSkillCard))

    @property
    def empty(self) -> tuple[SeenEmptyMark, ...]:
        return tuple(item for item in self.items if isinstance(item, SeenEmptyMark))


class SeenWeaponCategory(StrEnum):
    RANGED = "射擊"
    MELEE = "格鬥"
    AWAKEN = "覺醒"


class SeenDamageType(StrEnum):
    BEAM = "光束"
    PHYSICAL = "物理"
    SPECIAL = "特殊"


class SeenGridMark(StrEnum):
    RANGE = "range"
    EFFECT = "effect"
    USE = "use"
    SELECT = "select"
    MOVE = "move"


@dataclass(frozen=True)
class SeenRangeGrid:
    size: int
    cells: Mapping[tuple[int, int], frozenset[SeenGridMark]]
    origin: tuple[int, int] | None


@dataclass(frozen=True)
class SeenWeaponInfo:
    level: int | None
    ex: bool
    categories: frozenset[SeenWeaponCategory] | None
    range: str | None
    power: int | None
    en: int | None
    hit: int | None
    critical: int | None
    ammo: int | None
    damage_types: frozenset[SeenDamageType] | None
    target: str | None
    grid: SeenRangeGrid | None
    name: SeenText
    effect: SeenText
    core: SeenText | None
    limit: SeenText | None


class SeenAbilitySection(StrEnum):
    MECH_ABILITIES = "mech_abilities"
    PILOT_ABILITIES = "pilot_abilities"
    OPTIONAL_PARTS = "optional_parts"


@dataclass(frozen=True)
class SeenAbilityHeader:
    section: SeenAbilitySection
    top: int


class SeenChipKind(StrEnum):
    TAG = "tag"
    SERIES = "series"


@dataclass(frozen=True)
class SeenAbilityChip:
    kind: SeenChipKind | None
    image: SeenText


@dataclass(frozen=True)
class SeenAbilityTitle:
    top: int
    bottom: int
    level: int | None
    group: bool
    name: SeenText


@dataclass(frozen=True)
class SeenAbilityPanel:
    top: int
    bottom: int
    chips: tuple[SeenAbilityChip, ...]
    lines: SeenText


# Equality is identity: the icon is an image.
@dataclass(frozen=True, eq=False)
class SeenAbilityIcon:
    top: int
    bottom: int
    image: np.ndarray


# The list of the '能力、OP' tab as one frame shows it. Equality is identity: the view is an
# image.
@dataclass(frozen=True, eq=False)
class SeenAbilityList:
    slices: tuple[
        SeenSectionSlice[SeenAbilitySection, SeenAbilityTitle | SeenAbilityPanel | SeenAbilityIcon],
        ...,
    ]
    none: tuple[SeenAbilitySection, ...]
    view: np.ndarray

    @property
    def headers(self) -> tuple[SeenAbilityHeader, ...]:
        return tuple(
            SeenAbilityHeader(s.section, s.header_top)
            for s in self.slices
            if s.section is not None and s.header_top is not None
        )

    @property
    def titles(self) -> tuple[SeenAbilityTitle, ...]:
        return tuple(
            item for s in self.slices for item in s.items if isinstance(item, SeenAbilityTitle)
        )

    @property
    def panels(self) -> tuple[SeenAbilityPanel, ...]:
        return tuple(
            item for s in self.slices for item in s.items if isinstance(item, SeenAbilityPanel)
        )

    @property
    def icons(self) -> tuple[SeenAbilityIcon, ...]:
        return tuple(
            item for s in self.slices for item in s.items if isinstance(item, SeenAbilityIcon)
        )


# Equality is identity: the icon is an image.
@dataclass(frozen=True, eq=False)
class SeenMechPropertyRow:
    top: int
    bottom: int
    icon: np.ndarray
    name: SeenText
    description: SeenText


@dataclass(frozen=True)
class SeenMechPropertyList:
    rows: tuple[SeenMechPropertyRow, ...]
    cut: bool


class SeenCombinationSection(StrEnum):
    MODIFIER_EFFECTS = "modifier_effects"
    MECH_TAGS = "mech_tags"
    PILOT_TAGS = "pilot_tags"
    MECH_SERIES = "mech_series"
    PILOT_SERIES = "pilot_series"
    MECH_PROPERTIES = "mech_properties"


@dataclass(frozen=True)
class SeenCombinationHeader:
    section: SeenCombinationSection
    top: int


@dataclass(frozen=True)
class SeenCombinationTag:
    top: int
    # 0 is the left column.
    column: int
    text: SeenText
    # The green background with the up arrow. None when the mark is unread.
    applied_bonus: bool | None


@dataclass(frozen=True)
class SeenCombinationSeries:
    top: int
    column: int
    logo: SeenText


class SeenModifierEffectState(StrEnum):
    # The section shows '無'.
    NONE = "none"
    PRESENT = "present"


# Equality is identity: the section is an image.
@dataclass(frozen=True, eq=False)
class SeenModifierEffects:
    state: SeenModifierEffectState
    image: np.ndarray


@dataclass(frozen=True)
class SeenCombinationInfo:
    # Only the elements that the frame shows whole, grouped by visible header.
    slices: tuple[
        SeenSectionSlice[SeenCombinationSection, SeenCombinationTag | SeenCombinationSeries], ...
    ]
    # None when the section is unread.
    modifier_effects: SeenModifierEffects | None
    # The list area in gray. Two views give the scroll between their frames.
    view: np.ndarray
    # True when the frame reading is unreliable and should not be adopted.
    low_confidence: bool = False

    @property
    def headers(self) -> tuple[SeenCombinationHeader, ...]:
        return tuple(
            SeenCombinationHeader(s.section, s.header_top)
            for s in self.slices
            if s.section is not None and s.header_top is not None
        )

    @property
    def tags(self) -> tuple[SeenCombinationTag, ...]:
        return tuple(
            item for s in self.slices for item in s.items if isinstance(item, SeenCombinationTag)
        )

    @property
    def series(self) -> tuple[SeenCombinationSeries, ...]:
        return tuple(
            item for s in self.slices for item in s.items if isinstance(item, SeenCombinationSeries)
        )


@dataclass(frozen=True)
class SeenUnitNames:
    # The full names on the summary page.
    mech: SeenText
    pilot: SeenText


@dataclass(frozen=True)
class SeenTerrainAdaptability:
    # ○ is 3, △ is 2 and － is 1. None is a symbol that the parser did not read.
    grades: Mapping[SeenTerrain, int | None]
    # The terrain inside the blue frame, where the unit is now.
    current: SeenTerrain | None


class SeenFactionLabel(StrEnum):
    PLAYER = "我軍"
    ENEMY = "敵軍"


@dataclass(frozen=True)
class SeenUnitDetail:
    total_power: int | None = None
    mech_condition: SeenMechCondition | None = None
    pilot_condition: SeenPilotCondition | None = None
    mech_parameters: SeenMechParameters | None = None
    pilot_parameters: SeenPilotParameters | None = None
    weapon_skill_list: SeenWeaponSkillList | None = None
    weapon_info: SeenWeaponInfo | None = None
    ability_list: SeenAbilityList | None = None
    mech_property_list: SeenMechPropertyList | None = None
    mech_property_slot: bool | None = None
    terrain_adaptability: SeenTerrainAdaptability | None = None
    # None also when the label is neither '我軍' nor '敵軍'.
    faction_label: SeenFactionLabel | None = None
    combination_info: SeenCombinationInfo | None = None
    unit_names: SeenUnitNames | None = None


@dataclass(frozen=True)
class SeenOption:
    """One option in the scroll area of a list: a series or a stage."""

    # The value of a 'Series', or the text of a 'Stage'.
    name: str
    box: tuple[int, int, int, int]
    selected: bool = False
    locked: bool = False


@dataclass(frozen=True)
class SeenUiElement:
    """One UI element that a detector found on the frame."""

    element: str
    content: str | None
    box: tuple[int, int, int, int]


@dataclass(frozen=True)
class Situation:
    frame_seq: int
    screen: Screen
    auto: AutoMode | None = None
    phase: Phase | None = None
    unit_list: UnitList | None = None
    turn: int | None = None
    map: SeenMap | None = None
    unit_detail: SeenUnitDetail | None = None
    options: tuple[SeenOption, ...] = ()
    # True when the main button of the page is dim: '選擇' or '出擊準備'.
    page_button_locked: bool = False
    elements: tuple[SeenUiElement, ...] = ()


class TransitionFrame(Exception):
    """The frame shows the change from one screen to the next: the frame reads as neither."""

    def __init__(self, frame_seq: int) -> None:
        super().__init__(frame_seq)
        self.frame_seq = frame_seq


class Interpreter(Protocol):
    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        """Return None when no screen is close enough to the frame.

        Raise 'TransitionFrame' when the frame shows the change between two screens.

        The candidates are the screens that the agent expects next. The interpreter can
        still return a screen outside the candidates, and the agent records it as a model
        mismatch.

        Do not return the closest screen when it is below the threshold. A popup that
        has no model then reads as a known screen, and the planner cannot stop on it.
        """
        ...
