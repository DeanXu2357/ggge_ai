from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol, Self

import numpy as np

from ggge_ai_2.cells import ScreenCell
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisim.contract import (
    Outcome,
    ScreenHistory,
    UiAutoMode,
    UiScreen,
    UiState,
    UiUnitList,
)

ScreenPoint = tuple[int, int]


class Phase(StrEnum):
    PLAYER = "player"
    NON_PLAYER = "non_player"


class CellReading(StrEnum):
    OCCUPIED = "occupied"
    EMPTY = "empty"
    UNREADABLE = "unreadable"


class Edge(StrEnum):
    TOP = "top"
    BOTTOM = "bottom"
    LEFT = "left"
    RIGHT = "right"


class Marker(StrEnum):
    MOVE_RANGE = "move_range"
    THREAT = "threat"
    WEAPON_RANGE = "weapon_range"
    ENEMY_MOVE_RANGE = "enemy_move_range"


@dataclass(frozen=True)
class UnitReading:
    pos: ScreenCell
    size: tuple[int, int]
    controllable: bool | None
    selected: bool
    enemy_selected: bool
    cropped: bool = False


class PanelIcon(StrEnum):
    RED = "red"
    BLUE = "blue"
    YELLOW = "yellow"
    GRAY = "gray"


class PilotState(StrEnum):
    NORMAL = "一般"
    STRONG = "強勢"
    SUPER_STRONG = "超強勢"
    SUPER_STRIKE = "超一擊"


# Two crops of one name differ in some pixels, so compare two templates by their similarity.
# Equality is identity.
@dataclass(frozen=True, eq=False)
class NameTemplate:
    mask: np.ndarray


@dataclass(frozen=True)
class MechPanel:
    icon: PanelIcon | None
    name: NameTemplate | None
    hp: int | None
    en: int | None
    hp_change: int | None
    en_change: int | None
    overlay: str | None


@dataclass(frozen=True)
class PilotPanel:
    icon: PanelIcon | None
    name: NameTemplate | None
    mp: int | None
    mp_max: int | None
    state: PilotState | None
    damage: int | None
    chance_step: int | None


@dataclass(frozen=True)
class UnitPanel:
    mech: MechPanel
    pilot: PilotPanel


class Terrain(StrEnum):
    ATMOSPHERIC = "atmospheric"
    GROUND = "ground"
    SPACE = "space"
    SURFACE = "surface"
    UNDERWATER = "underwater"


@dataclass(frozen=True)
class TapMarkReading:
    cell: ScreenCell
    terrain: tuple[Terrain, ...] | None


@dataclass(frozen=True)
class CellPlace:
    center: ScreenPoint
    corners: tuple[ScreenPoint, ScreenPoint, ScreenPoint, ScreenPoint]


# What the camera shows in one frame. Each point is in screen cells: the cell (x, y) is from x to
# x + 1 and from y to y + 1.
@dataclass(frozen=True)
class CameraView:
    # The middle of the screen.
    centre: tuple[float, float]
    # The columns between the side edges of the screen, at its top edge and at its bottom edge, and
    # the rows between those two edges. The camera tilts down, so the bottom has fewer columns.
    top_columns: float
    bottom_columns: float
    rows: float


@dataclass(frozen=True)
class MapReading:
    cells: Mapping[ScreenCell, CellReading]
    borders: frozenset[Edge]
    units: tuple[UnitReading, ...]
    markers: Mapping[ScreenCell, frozenset[Marker]]
    places: Mapping[ScreenCell, CellPlace]
    panel: UnitPanel | None
    enemy_panel: UnitPanel | None
    camera: CameraView
    tap_mark: TapMarkReading | None = None
    # The squares under the HUD or the text line of this frame, also beyond a border of the map.
    # What they hold is not known. 'max_covered_cells' also has the squares that the enemy panel, a
    # longer text or the buttons can cover at the same camera place. This frame can show those
    # squares.
    covered_cells: frozenset[ScreenCell] = frozenset()
    max_covered_cells: frozenset[ScreenCell] = frozenset()


class ParameterKind(StrEnum):
    # No mark: the number has no bonus.
    TOTAL = "total"
    # The ▲ mark: the total with the bonus.
    RAISED_TOTAL = "raised_total"
    # The + mark: the bonus only.
    BONUS = "bonus"


@dataclass(frozen=True)
class Parameter:
    value: int
    kind: ParameterKind


@dataclass(frozen=True)
class MechCondition:
    level: int | None
    hp: int | None
    en: int | None
    movement: int | None
    power: int | None


@dataclass(frozen=True)
class PilotCondition:
    level: int | None
    sp: int | None
    mp: int | None
    mp_max: int | None
    state: PilotState | None
    damage: int | None
    power: int | None
    support_attack: int | None
    support_defense: int | None
    chance_step: int | None


@dataclass(frozen=True)
class MechParameters:
    level: int | None
    hp: Parameter | None
    en: Parameter | None
    movement: Parameter | None
    attack: Parameter | None
    defense: Parameter | None
    mobility: Parameter | None


@dataclass(frozen=True)
class PilotParameters:
    level: int | None
    ranged: Parameter | None
    melee: Parameter | None
    awaken: Parameter | None
    defense: Parameter | None
    reaction: Parameter | None
    sp: Parameter | None


class ListSection(StrEnum):
    WEAPONS = "weapons"
    MECH_SKILLS = "mech_skills"
    PILOT_SKILLS = "pilot_skills"


# The side where the list edge cuts an item.
class Cut(StrEnum):
    TOP = "top"
    BOTTOM = "bottom"


@dataclass(frozen=True)
class ListHeader:
    # None when the frame cuts the header and shows neither its icon nor its word.
    section: ListSection | None
    # The frame row of the top of the header, or the first row that shows when the top edge
    # of the list cuts the header.
    top: int
    cut: Cut | None = None


# A crop of the frame with text for the LLM. Equality is identity.
@dataclass(frozen=True, eq=False)
class TextCrop:
    image: np.ndarray
    # True when the crop shows only '無'.
    none: bool = False


@dataclass(frozen=True)
class WeaponCard:
    # The frame rows of the card.
    top: int
    bottom: int
    range: str | None
    power: int | None
    en: int | None
    # A cut card carries no values. 'top' or 'bottom' is then the first or the last row that
    # the frame shows.
    cut: Cut | None = None


@dataclass(frozen=True)
class SkillCard:
    top: int
    bottom: int
    level: int | None
    sp: int | None
    name: TextCrop
    description: TextCrop
    cut: Cut | None = None
    # True when the level of the pilot is under the level of the skill.
    locked: bool | None = None


# The '無' that a section shows when it has no card.
@dataclass(frozen=True)
class EmptyMark:
    top: int
    bottom: int


@dataclass(frozen=True)
class SectionSlice[Section: StrEnum, Item]:
    """One section slice visible in a single scroll frame.

    'section' and 'header_top' are None for items sitting above the first visible header.
    """

    section: Section | None
    header_top: int | None
    items: tuple[Item, ...]


def slice_by_headers[Section: StrEnum, Item](
    headers: Sequence[tuple[Section, int]],
    items: Sequence[Item],
    top_of: Callable[[Item], int],
) -> tuple[SectionSlice[Section, Item], ...]:
    """Partition 'items' into ordered section slices bounded by 'headers'."""
    ordered = sorted(headers, key=lambda header: header[1])
    slices: list[SectionSlice[Section, Item]] = []
    if ordered:
        leading = tuple(item for item in items if top_of(item) < ordered[0][1])
        if leading:
            slices.append(SectionSlice(None, None, leading))
        for index, (section, top) in enumerate(ordered):
            next_top = ordered[index + 1][1] if index + 1 < len(ordered) else None
            own = tuple(
                item
                for item in items
                if top <= top_of(item) and (next_top is None or top_of(item) < next_top)
            )
            slices.append(SectionSlice(section, top, own))
    elif items:
        slices.append(SectionSlice(None, None, tuple(items)))
    return tuple(slices)


# The list of the '武裝、技能' tab as one frame shows it. Equality is identity: the view is an
# image.
@dataclass(frozen=True, eq=False)
class WeaponSkillList:
    # Every item that the frame shows, from the top of the list area to its bottom. The
    # planner finds the section of each card from the headers.
    items: tuple[ListHeader | WeaponCard | SkillCard | EmptyMark, ...]
    # The list area in gray. Two views give the scroll between their frames.
    view: np.ndarray

    @property
    def headers(self) -> tuple[ListHeader, ...]:
        return tuple(item for item in self.items if isinstance(item, ListHeader))

    @property
    def weapons(self) -> tuple[WeaponCard, ...]:
        return tuple(item for item in self.items if isinstance(item, WeaponCard))

    @property
    def skills(self) -> tuple[SkillCard, ...]:
        return tuple(item for item in self.items if isinstance(item, SkillCard))

    @property
    def empty(self) -> tuple[EmptyMark, ...]:
        return tuple(item for item in self.items if isinstance(item, EmptyMark))


class WeaponCategory(StrEnum):
    RANGED = "射擊"
    MELEE = "格鬥"
    AWAKEN = "覺醒"


class DamageType(StrEnum):
    BEAM = "光束"
    PHYSICAL = "物理"
    SPECIAL = "特殊"


class GridMark(StrEnum):
    RANGE = "range"
    EFFECT = "effect"
    USE = "use"
    SELECT = "select"
    MOVE = "move"


@dataclass(frozen=True)
class RangeGrid:
    size: int
    # (column, row) from the top-left cell; only the cells that hold a mark.
    cells: Mapping[tuple[int, int], frozenset[GridMark]]
    origin: tuple[int, int] | None


@dataclass(frozen=True)
class WeaponInfo:
    level: int | None
    ex: bool
    categories: frozenset[WeaponCategory] | None
    range: str | None
    power: int | None
    en: int | None
    hit: int | None
    critical: int | None
    ammo: int | None
    damage_types: frozenset[DamageType] | None
    target: str | None
    grid: RangeGrid | None
    name: TextCrop
    effect: TextCrop
    core: TextCrop | None
    limit: TextCrop | None


class AbilitySection(StrEnum):
    MECH_ABILITIES = "mech_abilities"
    PILOT_ABILITIES = "pilot_abilities"
    OPTIONAL_PARTS = "optional_parts"


@dataclass(frozen=True)
class AbilityHeader:
    section: AbilitySection
    # The frame row of the top of the blue bar at the left of the header.
    top: int


class ChipKind(StrEnum):
    TAG = "tag"
    SERIES = "series"


@dataclass(frozen=True)
class AbilityChip:
    # None when no kind template matches the kind word.
    kind: ChipKind | None
    # The whole chip: the kind word and the text.
    image: TextCrop


@dataclass(frozen=True)
class AbilityTitle:
    # The top of the card and the last row of the rule under the name line.
    top: int
    bottom: int
    # None when the name line shows no 'LV', as on an optional part and a group.
    level: int | None
    # True for a group such as 'EX角色能力': the name is the sub-heading, the icon is the
    # pilot portrait, and each panel is one entry.
    group: bool
    name: TextCrop


@dataclass(frozen=True)
class AbilityPanel:
    top: int
    bottom: int
    chips: tuple[AbilityChip, ...]
    lines: TextCrop


# An icon tile, or the pilot portrait of a group. Equality is identity: the icon is an image.
@dataclass(frozen=True, eq=False)
class AbilityIcon:
    top: int
    bottom: int
    image: np.ndarray


# The list of the '能力、OP' tab as one frame shows it: only the elements that the frame shows
# whole. A group card is taller than the list area, so 'ability_cards' assembles the cards
# from the elements of several frames. Equality is identity: the view is an image.
@dataclass(frozen=True, eq=False)
class AbilityList:
    slices: tuple[SectionSlice[AbilitySection, AbilityTitle | AbilityPanel | AbilityIcon], ...]
    # The sections that show only a centered '無'.
    none: tuple[AbilitySection, ...]
    # The list area in gray. Two views give the scroll between their frames.
    view: np.ndarray

    @property
    def headers(self) -> tuple[AbilityHeader, ...]:
        return tuple(
            AbilityHeader(s.section, s.header_top)
            for s in self.slices
            if s.section is not None and s.header_top is not None
        )

    @property
    def titles(self) -> tuple[AbilityTitle, ...]:
        return tuple(
            item for s in self.slices for item in s.items if isinstance(item, AbilityTitle)
        )

    @property
    def panels(self) -> tuple[AbilityPanel, ...]:
        return tuple(
            item for s in self.slices for item in s.items if isinstance(item, AbilityPanel)
        )

    @property
    def icons(self) -> tuple[AbilityIcon, ...]:
        return tuple(item for s in self.slices for item in s.items if isinstance(item, AbilityIcon))


@dataclass(frozen=True)
class AbilityEntry:
    chips: tuple[AbilityChip, ...]
    lines: TextCrop


# One mech ability, pilot ability or optional part. Equality is identity: the icon is an
# image.
@dataclass(frozen=True, eq=False)
class AbilityCard:
    # None when no header stands above the card.
    section: AbilitySection | None
    top: int
    bottom: int
    level: int | None
    group: bool
    name: TextCrop
    # None when no icon stands in the rows of the card.
    icon: np.ndarray | None
    entries: tuple[AbilityEntry, ...]


# One mech property of the '裝置一覽' window. Equality is identity: the icon is an image.
@dataclass(frozen=True, eq=False)
class MechPropertyRow:
    top: int
    bottom: int
    icon: np.ndarray
    name: TextCrop
    description: TextCrop


@dataclass(frozen=True)
class MechPropertyList:
    # Only the rows that the frame shows whole.
    rows: tuple[MechPropertyRow, ...]
    # True when the bottom of the list area cuts a row.
    cut: bool


class CombinationSection(StrEnum):
    MODIFIER_EFFECTS = "modifier_effects"
    MECH_TAGS = "mech_tags"
    PILOT_TAGS = "pilot_tags"
    MECH_SERIES = "mech_series"
    PILOT_SERIES = "pilot_series"
    MECH_PROPERTIES = "mech_properties"


@dataclass(frozen=True)
class CombinationHeader:
    section: CombinationSection
    top: int


@dataclass(frozen=True)
class CombinationTag:
    top: int
    # 0 is the left column.
    column: int
    text: TextCrop
    # The green background with the up arrow. None when the mark is unread.
    applied_bonus: bool | None


@dataclass(frozen=True)
class CombinationSeries:
    top: int
    column: int
    logo: TextCrop


class ModifierEffectState(StrEnum):
    # The section shows '無'.
    NONE = "none"
    PRESENT = "present"


# Equality is identity: the section is an image.
@dataclass(frozen=True, eq=False)
class ModifierEffects:
    state: ModifierEffectState
    image: np.ndarray


@dataclass(frozen=True)
class CombinationInfo:
    # Only the elements that the frame shows whole, grouped by visible header.
    slices: tuple[SectionSlice[CombinationSection, CombinationTag | CombinationSeries], ...]
    # None when the section is unread.
    modifier_effects: ModifierEffects | None
    # The list area in gray. Two views give the scroll between their frames.
    view: np.ndarray
    # True when the frame reading is unreliable and should not be adopted.
    low_confidence: bool = False

    @property
    def headers(self) -> tuple[CombinationHeader, ...]:
        return tuple(
            CombinationHeader(s.section, s.header_top)
            for s in self.slices
            if s.section is not None and s.header_top is not None
        )

    @property
    def tags(self) -> tuple[CombinationTag, ...]:
        return tuple(
            item for s in self.slices for item in s.items if isinstance(item, CombinationTag)
        )

    @property
    def series(self) -> tuple[CombinationSeries, ...]:
        return tuple(
            item for s in self.slices for item in s.items if isinstance(item, CombinationSeries)
        )


@dataclass(frozen=True)
class UnitNames:
    # The full names on the summary page.
    mech: TextCrop
    pilot: TextCrop


@dataclass(frozen=True)
class TerrainAdaptability:
    # ○ is 3, △ is 2 and － is 1. None is a symbol that the parser did not read.
    grades: Mapping[Terrain, int | None]
    # The terrain inside the blue frame, where the unit is now.
    current: Terrain | None


class FactionLabel(StrEnum):
    PLAYER = "我軍"
    ENEMY = "敵軍"


@dataclass(frozen=True)
class UnitDetailReading:
    total_power: int | None
    mech_condition: MechCondition | None
    pilot_condition: PilotCondition | None
    mech_parameters: MechParameters | None
    pilot_parameters: PilotParameters | None
    weapon_skill_list: WeaponSkillList | None = None
    weapon_info: WeaponInfo | None = None
    ability_list: AbilityList | None = None
    mech_property_list: MechPropertyList | None = None
    # True when the '裝置' slot of the summary shows an icon.
    mech_property_slot: bool | None = None
    terrain_adaptability: TerrainAdaptability | None = None
    # None also when the label is neither '我軍' nor '敵軍'.
    faction_label: FactionLabel | None = None
    combination_info: CombinationInfo | None = None
    unit_names: UnitNames | None = None


class DomainState(Protocol):
    def absorb(self, intent: object, outcome: Outcome | None) -> Self: ...


class ScreenLock(StrEnum):
    ICON = "icon"
    DIM = "dim"


class Passing(StrEnum):
    WAIT = "wait"
    TAP_TO_CONTINUE = "tap_to_continue"


class UiSource(StrEnum):
    ASSUMED = "assumed"
    SEEN = "seen"
    LOST = "lost"


@dataclass(frozen=True)
class UiBasis:
    source: UiSource
    frame_seq: int | None = None


@dataclass(frozen=True)
class OptionReading:
    """One option in the scroll area of a list: a series or a stage."""

    # The value of a 'Series', or the text of a 'Stage'.
    name: str
    box: tuple[int, int, int, int]
    selected: bool = False
    locked: bool = False


@dataclass(frozen=True)
class ElementReading:
    """One UI element that the interpreter found on the frame."""

    element: str
    content: str | None
    box: tuple[int, int, int, int]


@dataclass(frozen=True)
class Sensed:
    still: StillWindow
    # None on a lock, on a passing screen, and on a frame that the interpreter does not know.
    screen: UiScreen | None = None
    screen_lock: ScreenLock | None = None
    passing: Passing | None = None
    auto: UiAutoMode | None = None
    unit_list: UiUnitList | None = None
    phase: Phase | None = None
    turn: int | None = None
    map: MapReading | None = None
    detail: UnitDetailReading | None = None
    fallback_checked: bool = False
    options: tuple[OptionReading, ...] = ()
    page_button_locked: bool = False
    elements: tuple[ElementReading, ...] = ()


@dataclass(frozen=True)
class Belief:
    ui: UiState | None
    ui_basis: UiBasis
    domain: DomainState
    screen_lock: ScreenLock | None = None
    passing: Passing | None = None
    # Every sense of the run, in time order.
    history: tuple[Sensed, ...] = ()

    @property
    def current_still(self) -> StillWindow | None:
        """The still window of the current sense, or None before the first sense."""
        return self.history[-1].still if self.history else None

    @property
    def current_elements(self) -> tuple[ElementReading, ...]:
        """The UI elements of the current sense, or empty before the first sense."""
        return self.history[-1].elements if self.history else ()

    def update(self, sensed: Sensed) -> Belief:
        ui = (
            None if sensed.screen is None else UiState(sensed.screen, sensed.auto, sensed.unit_list)
        )
        return replace(
            self,
            ui=ui,
            ui_basis=UiBasis(
                UiSource.LOST if ui is None else UiSource.SEEN, sensed.still.frame_seq
            ),
            screen_lock=sensed.screen_lock,
            passing=sensed.passing,
            history=(*self.history, sensed),
        )


def screen_changes(belief: Belief) -> tuple[Sensed, ...]:
    """Return the senses of the history that show a screen other than the screen before."""
    changes: list[Sensed] = []
    for sensed in belief.history:
        if sensed.screen is not None and (not changes or changes[-1].screen is not sensed.screen):
            changes.append(sensed)
    return tuple(changes)


def screen_history(belief: Belief) -> ScreenHistory:
    screens = tuple(sensed.screen for sensed in screen_changes(belief) if sensed.screen is not None)
    if screens and belief.ui is not None and screens[-1] is belief.ui.screen:
        return screens[:-1]
    return screens
