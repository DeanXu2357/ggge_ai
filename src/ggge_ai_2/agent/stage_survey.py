from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field, fields, replace

from ggge_ai_2.mapgeom import contract as geo
from ggge_ai_2.planner.map_view import ROLES
from ggge_ai_2.stagedata.contract import (
    CellTerrain,
    Faction,
    MechCondition,
    MechParameters,
    NameMask,
    Parameter,
    PilotCondition,
    PilotParameters,
    PilotState,
    StageCell,
    StageData,
    SortieUnit,
    StageAbility,
    StageCombination,
    StageNames,
    StageSkill,
    StageTextItem,
    StageUnit,
    StageWeapon,
    TerrainAdaptability,
    UnitBrief,
    UnitDetail,
    UnitRole,
)
from ggge_ai_2.belief import contract as read


# The weapon list, the mech skills and the pilot skills of one unit.
UnitLists = tuple[tuple[StageWeapon, ...], tuple[StageSkill, ...], tuple[StageSkill, ...]]


# A list is None when the survey did not read its page.
@dataclass(frozen=True)
class UnitAbilities:
    mech_abilities: tuple[StageAbility, ...] | None
    pilot_abilities: tuple[StageAbility, ...] | None
    optional_parts: tuple[StageTextItem, ...] | None
    mech_properties: tuple[StageTextItem, ...] | None


# What the survey read of the units, by the anchor cell of each unit.
@dataclass(frozen=True)
class UnitData:
    # The readings of the unit detail pages, in time order.
    details: Mapping[geo.MapCell, Sequence[read.UnitDetailReading]] = field(
        default_factory=lambda: dict[geo.MapCell, Sequence[read.UnitDetailReading]]()
    )
    lists: Mapping[geo.MapCell, UnitLists | None] = field(
        default_factory=lambda: dict[geo.MapCell, UnitLists | None]()
    )
    abilities: Mapping[geo.MapCell, UnitAbilities] = field(
        default_factory=lambda: dict[geo.MapCell, UnitAbilities]()
    )
    combinations: Mapping[geo.MapCell, StageCombination | None] = field(
        default_factory=lambda: dict[geo.MapCell, StageCombination | None]()
    )
    names: Mapping[geo.MapCell, StageNames | None] = field(
        default_factory=lambda: dict[geo.MapCell, StageNames | None]()
    )

    def detail(self, anchor: geo.MapCell) -> UnitDetail:
        detail = replace(
            unit_detail(self.details.get(anchor, ())),
            combination=self.combinations.get(anchor),
            names=self.names.get(anchor),
        )
        lists, abilities = self.lists.get(anchor), self.abilities.get(anchor)
        if lists is not None:
            weapons, mech_skills, pilot_skills = lists
            detail = replace(
                detail, weapons=weapons, mech_skills=mech_skills, pilot_skills=pilot_skills
            )
        if abilities is not None:
            detail = replace(
                detail,
                mech_abilities=abilities.mech_abilities,
                pilot_abilities=abilities.pilot_abilities,
                optional_parts=abilities.optional_parts,
                mech_properties=abilities.mech_properties,
            )
        return detail


def stage_data(
    judgment: geo.MapJudgment,
    stage: str,
    app_version: str,
    code_version: str,
    data: UnitData,
    terrain: Mapping[geo.MapCell, CellTerrain] | None = None,
) -> StageData:
    """'terrain' holds only the cells that the survey read."""
    columns, rows = judgment.columns.size(), judgment.rows.size()
    assert columns is not None and rows is not None, "a finished survey closes both axes"
    units: list[StageUnit] = []
    for unit, anchor, size in _placed(judgment):
        if unit.controllable:
            continue
        # mapgeom takes a faction only from the left panel, and the left panel shows an
        # enemy. So a unit that the player does not control and that no left panel showed
        # is an NPC ally.
        faction = Faction.ENEMY if unit.faction is geo.Faction.ENEMY else Faction.ALLY
        detail = data.detail(anchor)
        units.append(StageUnit(anchor, size, faction, False, _brief(unit.brief), detail))
    return StageData(
        stage=stage,
        app_version=app_version,
        code_version=code_version,
        columns=columns,
        rows=rows,
        terrain=dict(terrain or {}),
        deploy_cells=(),
        units=tuple(units),
        victory=(),
        events=(),
    )


def sortie_units(
    judgment: geo.MapJudgment, data: UnitData, panels: Mapping[geo.MapCell, read.UnitPanel | None]
) -> tuple[SortieUnit, ...]:
    """Return each unit that the player controls. 'panels' holds the panel of each unit in its
    command menu."""
    return tuple(
        _sortie_unit(anchor, size, data, panels.get(anchor))
        for unit, anchor, size in _placed(judgment)
        if unit.controllable
    )


def _sortie_unit(
    anchor: StageCell, size: tuple[int, int], data: UnitData, panel: read.UnitPanel | None
) -> SortieUnit:
    pages = reversed(data.details.get(anchor, ()))
    label = next((page.faction_label for page in pages if page.faction_label is not None), None)
    state = None if panel is None else panel.pilot.state
    return SortieUnit(
        pos=anchor,
        size=size,
        faction=Faction.ALLY if label is read.FactionLabel.PLAYER else None,
        label=None if label is None else label.value,
        mech_role=None if panel is None else _role(panel.mech.icon),
        pilot_role=None if panel is None else _role(panel.pilot.icon),
        state=None if state is None else PilotState(state.value),
        detail=data.detail(anchor),
    )


def _role(icon: read.PanelIcon | None) -> UnitRole | None:
    return None if icon is None else UnitRole(ROLES[icon].value)


def _placed(
    judgment: geo.MapJudgment,
) -> Iterator[tuple[geo.MapUnit, StageCell, tuple[int, int]]]:
    """Return each unit with its anchor cell and its size, in the reading order of the map."""
    cells: defaultdict[geo.UnitId, list[geo.MapCell]] = defaultdict(list)
    for cell, unit_id in judgment.unit_cells.items():
        cells[unit_id].append(cell)
    placed: list[tuple[geo.MapUnit, StageCell, tuple[int, int]]] = []
    for unit_id, unit in judgment.units.items():
        assert unit.controllable is not None, "a finished survey knows the control of each unit"
        xs, ys = zip(*cells[unit_id], strict=True)
        anchor = (min(xs), min(ys))
        placed.append((unit, anchor, (max(xs) - min(xs) + 1, max(ys) - min(ys) + 1)))
    yield from sorted(placed, key=lambda item: _reading_order(item[1]))


def unit_detail(readings: Sequence[read.UnitDetailReading]) -> UnitDetail:
    def last[T](values: Iterator[T | None]) -> T | None:
        return next((value for value in reversed(list(values)) if value is not None), None)

    mechs = [r.mech_condition for r in readings if r.mech_condition is not None]
    pilots = [r.pilot_condition for r in readings if r.pilot_condition is not None]
    mech_tabs = [r.mech_parameters for r in readings if r.mech_parameters is not None]
    pilot_tabs = [r.pilot_parameters for r in readings if r.pilot_parameters is not None]

    def parameter(blocks: Sequence[object], name: str) -> Parameter:
        seen: list[read.Parameter | None] = [getattr(block, name) for block in blocks]
        return Parameter(
            total=last(
                p.value for p in seen if p is not None and p.kind is not read.ParameterKind.BONUS
            ),
            bonus=last(
                (0 if p.kind is read.ParameterKind.TOTAL else p.value)
                for p in seen
                if p is not None and p.kind is not read.ParameterKind.RAISED_TOTAL
            ),
        )

    grades = [r.terrain_adaptability.grades for r in readings if r.terrain_adaptability is not None]
    state = last(pilot.state for pilot in pilots)
    return UnitDetail(
        terrain_adaptability=TerrainAdaptability(
            **{
                item.name: last(found.get(read.Terrain(item.name)) for found in grades)
                for item in fields(TerrainAdaptability)
            }
        ),
        total_power=last(r.total_power for r in readings),
        mech_condition=MechCondition(
            **{
                item.name: last(getattr(mech, item.name) for mech in mechs)
                for item in fields(MechCondition)
            }
        ),
        pilot_condition=PilotCondition(
            **{
                item.name: last(getattr(pilot, item.name) for pilot in pilots)
                for item in fields(PilotCondition)
                if item.name != "state"
            },
            state=None if state is None else PilotState(state.value),
        ),
        mech_parameters=MechParameters(
            last(tab.level for tab in mech_tabs),
            **{
                item.name: parameter(mech_tabs, item.name)
                for item in fields(MechParameters)
                if item.name != "level"
            },
        ),
        pilot_parameters=PilotParameters(
            last(tab.level for tab in pilot_tabs),
            **{
                item.name: parameter(pilot_tabs, item.name)
                for item in fields(PilotParameters)
                if item.name != "level"
            },
        ),
    )


def _reading_order(cell: StageCell) -> tuple[int, int]:
    return cell[1], cell[0]


def _brief(brief: geo.UnitBrief | None) -> UnitBrief:
    assert (
        brief is not None
        and brief.mech_role is not None
        and brief.mech_name is not None
        and brief.hp is not None
        and brief.en is not None
        and brief.pilot_role is not None
        and brief.pilot_name is not None
        and brief.mp is not None
        and brief.mp_max is not None
        and brief.state is not None
    ), "a finished survey has the whole brief of each unit that the player does not control"
    return UnitBrief(
        mech_role=UnitRole(brief.mech_role.value),
        mech_name=NameMask(brief.mech_name.mask),
        hp=brief.hp,
        en=brief.en,
        pilot_role=UnitRole(brief.pilot_role.value),
        pilot_name=NameMask(brief.pilot_name.mask),
        mp=brief.mp,
        mp_max=brief.mp_max,
        state=PilotState(brief.state.value),
    )
