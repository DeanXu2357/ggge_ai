from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

import numpy as np

from ggge_ai_2.stream.contract import Frame


class ReadingBlock(StrEnum):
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


class PilotState(StrEnum):
    NORMAL = "一般"
    STRONG = "強勢"
    SUPER_STRONG = "超強勢"
    SUPER_STRIKE = "超一擊"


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
    # One icon is one count. A page without the support row has 0 for both.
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


class Terrain(StrEnum):
    ATMOSPHERIC = "atmospheric"
    GROUND = "ground"
    SPACE = "space"
    SURFACE = "surface"
    UNDERWATER = "underwater"


@dataclass(frozen=True)
class TerrainAdaptability:
    # ○ is 3, △ is 2 and － is 1. None is a symbol that matched no template.
    grades: Mapping[Terrain, int | None]
    # The terrain inside the blue frame, where the unit is now.
    current: Terrain | None


# The colored label under '移動力' on the summary page.
class FactionLabel(StrEnum):
    PLAYER = "我軍"
    ENEMY = "敵軍"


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


# A crop of the frame that holds text for the LLM to read. Equality is identity.
@dataclass(frozen=True, eq=False)
class TextImage:
    image: np.ndarray
    # True when the crop shows only '無'. The LLM read text into a crop with one character
    # (2026-11-26 benchmark), so OpenCV gives this case.
    none: bool = False


@dataclass(frozen=True)
class WeaponCard:
    # The frame rows of the card, the shadow under it excluded.
    top: int
    bottom: int
    # 'MAP', or the least and the greatest range as '1-2'.
    range: str | None
    power: int | None
    en: int | None
    # A cut card carries no values: the parser does not read cut cards yet. 'top' or
    # 'bottom' is then the first or the last row that the frame shows.
    cut: Cut | None = None


@dataclass(frozen=True)
class SkillCard:
    top: int
    bottom: int
    # None when the card shows no level or no SP cost, as on a mech skill.
    level: int | None
    sp: int | None
    # The title without the level.
    name: TextImage
    description: TextImage
    cut: Cut | None = None
    # A dark icon with a padlock: the level of the pilot is under the level of the skill.
    # None when no icon is found.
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


@dataclass(frozen=True)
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
    # The fills of a cell: the blue RANGE and the light cyan 效果範圍.
    RANGE = "range"
    EFFECT = "effect"
    # The icons of a cell: the 使用地點 (a chevron on a map weapon, a down triangle on the
    # others) and the 選擇地點 (an X in a diamond).
    USE = "use"
    SELECT = "select"
    # The path of a weapon that moves the unit after it is used: a light chevron on the
    # 效果範圍 fill. The legend does not show this mark.
    MOVE = "move"


# A cell of the range grid is (column, row); (0, 0) is the top-left cell.
GridCell = tuple[int, int]


@dataclass(frozen=True)
class RangeGrid:
    # The grid has this many columns and rows.
    size: int
    # Only the cells that hold a mark.
    cells: Mapping[GridCell, frozenset[GridMark]]
    # The cell of the 使用地點 that the page selects: the one with a fill, or the only one.
    # None when the grid gives no single cell.
    origin: GridCell | None


@dataclass(frozen=True)
class WeaponInfoReading:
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
    # The text of the 目標 row as its template names it. None on a page without the row.
    target: str | None
    grid: RangeGrid | None
    name: TextImage
    effect: TextImage
    # None when the page shows no such section.
    core: TextImage | None
    limit: TextImage | None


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
    image: TextImage


@dataclass(frozen=True)
class AbilityTitle:
    # The top of the card and the last row of the rule under the name line.
    top: int
    bottom: int
    level: int | None
    # True for a group sub-heading such as 'EX角色能力': no icon tile stands next to it.
    group: bool
    # The name line without the level.
    name: TextImage


@dataclass(frozen=True)
class AbilityPanel:
    top: int
    bottom: int
    # From left to right. A text can name a tag and a series.
    chips: tuple[AbilityChip, ...]
    lines: TextImage


@dataclass(frozen=True)
class AbilityIcon:
    # An icon tile, or the pilot portrait of a group.
    top: int
    bottom: int
    image: np.ndarray


@dataclass(frozen=True)
class AbilityList:
    # Only the elements that the frame shows whole, grouped by visible header. A group card
    # is taller than the list area, so the frame gives elements, and the planner assembles them.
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
class MechPropertyRow:
    top: int
    bottom: int
    icon: np.ndarray
    name: TextImage
    description: TextImage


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
    # The top row of the blue bar.
    top: int


@dataclass(frozen=True)
class CombinationTag:
    top: int
    # 0 to 2, from left to right.
    column: int
    text: TextImage
    # The green background with the up arrow. None when the tag shows only one of the two,
    # or a background of another color.
    applied_bonus: bool | None


@dataclass(frozen=True)
class CombinationSeries:
    top: int
    # 0 is the left column.
    column: int
    # The page shows a series only as its logo.
    logo: TextImage


class ModifierEffectState(StrEnum):
    # The section shows '無'.
    NONE = "none"
    PRESENT = "present"


@dataclass(frozen=True)
class ModifierEffects:
    state: ModifierEffectState
    # The whole section below its header.
    image: np.ndarray


@dataclass(frozen=True)
class CombinationInfo:
    # Only the elements that the frame shows whole, grouped by visible header.
    slices: tuple[SectionSlice[CombinationSection, CombinationTag | CombinationSeries], ...]
    # None when the frame does not show the whole section, or when the section shows neither
    # '無' nor an icon.
    modifier_effects: ModifierEffects | None
    # The list area in gray. Two views give the scroll between their frames.
    view: np.ndarray
    # True when a completely visible section shows neither items nor '無', or both.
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
    # The full names on the summary page. The panels of the map cut a long name.
    mech: TextImage
    pilot: TextImage


@dataclass(frozen=True)
class UnitDetailReading:
    total_power: int | None
    mech_condition: MechCondition | None
    pilot_condition: PilotCondition | None
    mech_parameters: MechParameters | None
    pilot_parameters: PilotParameters | None
    # Each field, as 'block.field', whose box holds ink that gives no value: a glyph matches
    # no template, or the glyphs do not form a number. These fields are None.
    unmatched: tuple[str, ...] = ()
    weapon_skill_list: WeaponSkillList | None = None
    weapon_info: WeaponInfoReading | None = None
    ability_list: AbilityList | None = None
    mech_property_list: MechPropertyList | None = None
    # True when the '裝置' slot of the summary shows an icon.
    mech_property_slot: bool | None = None
    terrain_adaptability: TerrainAdaptability | None = None
    # None also when the label is neither '我軍' nor '敵軍'.
    faction_label: FactionLabel | None = None
    combination_info: CombinationInfo | None = None
    unit_names: UnitNames | None = None


class BlocksNotShown(Exception):
    """The frame does not show these blocks at the places that the parser reads."""

    def __init__(self, blocks: frozenset[ReadingBlock]) -> None:
        super().__init__(", ".join(sorted(blocks)))
        self.blocks = blocks


class UnitDetailParser(Protocol):
    def parse(self, frame: Frame, blocks: frozenset[ReadingBlock]) -> UnitDetailReading:
        """Read the given blocks of a unit detail page. A block that is not given is None.

        Raise 'BlocksNotShown' when the frame does not show a given block. A field is None
        when the frame does not show it, or when it is in 'unmatched'. Do not guess a number:
        the planner writes it into the stage data.
        """
        ...
