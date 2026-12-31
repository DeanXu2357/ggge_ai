from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

import numpy as np

from ggge_ai_2.cells import WorldCell


# A stage cell is (column, row) on the whole map: (0, 0) is the top-left cell of the map.


class Terrain(StrEnum):
    SPACE = "space"
    ATMOSPHERIC = "atmospheric"
    GROUND = "ground"
    SURFACE = "surface"
    UNDERWATER = "underwater"


class TerrainSource(StrEnum):
    # The whole terrain box that a tap on the empty cell shows.
    BOX = "box"
    # Warning: experimental (user ruling, 2026-11-30). This is the one terrain that the blue
    # frame shows for the unit on the cell. The cell can have more terrains. Each cell of a
    # large unit gets the same terrain. Check both on a map with such a case.
    UNIT = "unit"


@dataclass(frozen=True)
class CellTerrain:
    terrains: frozenset[Terrain]
    source: TerrainSource


class Faction(StrEnum):
    ALLY = "ally"
    ENEMY = "enemy"


class UnitRole(StrEnum):
    ATTACK = "attack"
    ENDURANCE = "endurance"
    SUPPORT = "support"
    # Only the NPC units of the system have this role.
    NO_ROLE = "no_role"


class PilotState(StrEnum):
    NORMAL = "一般"
    STRONG = "強勢"
    SUPER_STRONG = "超強勢"
    SUPER_STRIKE = "超一擊"


# Two crops of one name differ in some pixels, so compare two masks by their
# similarity. Equality is identity.
@dataclass(frozen=True, eq=False)
class NameMask:
    mask: np.ndarray


@dataclass(frozen=True)
class UnitBrief:
    mech_role: UnitRole
    mech_name: NameMask
    hp: int
    en: int
    pilot_role: UnitRole
    pilot_name: NameMask
    mp: int
    mp_max: int
    state: PilotState


# A number of the unit detail tabs. A number with a bonus shows in turn as the total and as
# the bonus. A number without a mark has no bonus, so its bonus is 0.
@dataclass(frozen=True)
class Parameter:
    total: int | None
    bonus: int | None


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
    # Kept temporarily to avoid changing the PostgreSQL schema; summary parsing no longer reads
    # state or damage because battle modeling derives them from mp.
    state: PilotState | None
    damage: int | None
    power: int | None
    support_attack: int | None
    support_defense: int | None
    chance_step: int | None


@dataclass(frozen=True)
class MechParameters:
    level: int | None
    hp: Parameter
    en: Parameter
    movement: Parameter
    attack: Parameter
    defense: Parameter
    mobility: Parameter


@dataclass(frozen=True)
class PilotParameters:
    level: int | None
    ranged: Parameter
    melee: Parameter
    awaken: Parameter
    defense: Parameter
    reaction: Parameter
    sp: Parameter


# ○ is 3, △ is 2 and － is 1, as 'unit_terrain.grade'. None is a grade that the survey did
# not read.
@dataclass(frozen=True)
class TerrainAdaptability:
    space: int | None = None
    atmospheric: int | None = None
    ground: int | None = None
    surface: int | None = None
    underwater: int | None = None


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


# The range grid of '武裝詳情' as the page draws it. A cell is (column, row) from the top-left
# cell; the origin is the selected 使用地點, or None when the grid shows no single one.
@dataclass(frozen=True)
class RangeGrid:
    size: int
    cells: Mapping[tuple[int, int], frozenset[GridMark]]
    origin: tuple[int, int] | None


# A text that the local LLM read: its lines, or None when the LLM gave no answer. An empty
# tuple is a section that the page does not show.
Text = tuple[str, ...] | None


# One weapon of the '武裝、技能' list, in list order. RANGE, POWER and EN come from '武裝詳情'
# when the survey read it, and from the card when not. The other values come from '武裝詳情'.
@dataclass(frozen=True)
class StageWeapon:
    name: Text
    level: int | None
    ex: bool | None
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
    effect: Text
    core: Text
    limit: Text
    # The crop file of each text, relative to the run directory, by field name.
    crops: Mapping[str, str]


@dataclass(frozen=True)
class StageSkill:
    name: Text
    # None on a mech skill: its card shows no level and no SP cost.
    level: int | None
    sp: int | None
    description: Text
    crops: Mapping[str, str]
    # True for a skill that the level of the pilot does not reach. None is an unread icon, or
    # stage data from before this field.
    locked: bool | None = None


class ChipKind(StrEnum):
    TAG = "TAG"
    SERIES = "SERIES"


# The chip of an ability entry. 'kind' comes from the OpenCV template and is None when no
# template matched. 'label' and 'text' come from the LLM. 'kind' and 'label' can disagree;
# both stay as read.
@dataclass(frozen=True)
class StageChip:
    kind: ChipKind | None
    label: str | None
    text: str | None


@dataclass(frozen=True)
class StageAbilityEntry:
    # From left to right: the text can ask for a tag and a series.
    chips: tuple[StageChip, ...]
    lines: Text


# A mech ability or a pilot ability. A regular ability has one entry. An 'EX角色能力' group
# has 'group' set, its sub-heading as the name, no level, and one entry for each effect.
@dataclass(frozen=True)
class StageAbility:
    name: Text
    level: int | None
    group: bool
    entries: tuple[StageAbilityEntry, ...]
    # The crop file of each text and of the icon, relative to the run directory, by field name.
    crops: Mapping[str, str]


# An optional part or a mech property.
@dataclass(frozen=True)
class StageTextItem:
    name: Text
    description: Text
    crops: Mapping[str, str]


class ModifierEffectState(StrEnum):
    # The '修正效果' section shows '無'.
    NONE = "none"
    PRESENT = "present"


@dataclass(frozen=True)
class StageModifierEffects:
    state: ModifierEffectState
    # The crop of the section. No reader reads the effects yet.
    crops: Mapping[str, str]


@dataclass(frozen=True)
class StageTag:
    text: Text
    # The green background with the up arrow (docs/reference/battle-prep-ui.md). None is a
    # mark that the survey did not read.
    applied_bonus: bool | None
    crops: Mapping[str, str]


@dataclass(frozen=True)
class StageSeries:
    # The text of the logo in its own language.
    logo: Text
    # The name that the text reader made from 'logo'. It can be wrong, and the user corrects
    # it later.
    chinese: str | None
    crops: Mapping[str, str]


# The '組合資訊' tab, with each list in the order of the page.
@dataclass(frozen=True)
class StageCombination:
    modifier_effects: StageModifierEffects
    mech_tags: tuple[StageTag, ...]
    pilot_tags: tuple[StageTag, ...]
    mech_series: tuple[StageSeries, ...]
    pilot_series: tuple[StageSeries, ...]


# The full names on the summary page.
@dataclass(frozen=True)
class StageNames:
    mech: Text
    pilot: Text
    crops: Mapping[str, str]


# The conditions come from the summary page and the parameters from the tabs. A number is
# None when the survey did not read it. A list is None when the survey did not read the
# page of the list.
@dataclass(frozen=True)
class UnitDetail:
    total_power: int | None
    mech_condition: MechCondition
    pilot_condition: PilotCondition
    mech_parameters: MechParameters
    pilot_parameters: PilotParameters
    weapons: tuple[StageWeapon, ...] | None = None
    mech_skills: tuple[StageSkill, ...] | None = None
    pilot_skills: tuple[StageSkill, ...] | None = None
    mech_abilities: tuple[StageAbility, ...] | None = None
    pilot_abilities: tuple[StageAbility, ...] | None = None
    optional_parts: tuple[StageTextItem, ...] | None = None
    mech_properties: tuple[StageTextItem, ...] | None = None
    terrain_adaptability: TerrainAdaptability = TerrainAdaptability()
    # None when the survey did not read the whole tab.
    combination: StageCombination | None = None
    names: StageNames | None = None


@dataclass(frozen=True)
class StageUnit:
    pos: WorldCell
    size: tuple[int, int]
    faction: Faction
    controllable: bool
    brief: UnitBrief
    detail: UnitDetail


# One unit that the player controls. A sortie belongs to one survey run and not to the stage,
# so the stage store does not hold it.
@dataclass(frozen=True)
class SortieUnit:
    pos: WorldCell
    size: tuple[int, int]
    # ALLY when the label is '我軍'. Each other label leaves the faction open (user ruling,
    # 2026-12-01).
    faction: Faction | None
    # The faction label of the summary page, or None when it is unread.
    label: str | None
    # From the panel in the command menu. None is a value that the survey did not read.
    mech_role: UnitRole | None
    pilot_role: UnitRole | None
    state: PilotState | None
    detail: UnitDetail


@dataclass(frozen=True)
class VictoryCondition:
    pass


@dataclass(frozen=True)
class StageEvent:
    pass


# The run of the data that the store held before it kept the run.
LEGACY_RUN = "legacy"


@dataclass(frozen=True)
class StageData:
    stage: str
    # A game update can change a stage, so the data of two app versions of one stage
    # live side by side.
    app_version: str
    # The first 8 characters of the git commit of the code that surveyed the stage.
    code_version: str
    columns: int
    rows: int
    # A cell that the survey did not read is not in the mapping.
    terrain: Mapping[WorldCell, CellTerrain]
    # The stage does not fix the sortie, so the data keeps the cells where the sortie
    # units start, and 'units' holds only the units that the stage fixes. The game gives
    # the cells to the sortie slots in this order.
    deploy_cells: tuple[WorldCell, ...]
    units: tuple[StageUnit, ...]
    victory: tuple[VictoryCondition, ...]
    events: tuple[StageEvent, ...]
    # The name of the run directory of the survey. The data of two runs live side by side.
    run_id: str = LEGACY_RUN
    # None only in the data of LEGACY_RUN, which is older than the data of each other run.
    surveyed_at: datetime | None = None


class StageStore(Protocol):
    def load(self, stage: str, app_version: str, run_id: str | None = None) -> StageData | None:
        """Return the data of the run, or of the newest run when 'run_id' is None.

        Return None when the store has no such data of this app version of the stage.
        """
        ...

    def save(self, data: StageData) -> None:
        """Add the data of a run. Do not replace stored data: raise an error for a run that
        the store has, and a ValueError for data without 'surveyed_at'."""
        ...
