from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, fields, is_dataclass, replace

from ggge_ai_2.mapgeom import contract as geo
from ggge_ai_2.mapgeom.stitch import same_name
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
    StageAbility,
    StageSkill,
    StageTextItem,
    StageUnit,
    StageWeapon,
    TerrainAdaptability,
    TerrainSource,
    UnitBrief,
    UnitDetail,
    UnitRole,
)
from ggge_ai_2.belief import contract as read


# The weapon list, the mech skills and the pilot skills of one unit.
UnitLists = tuple[tuple[StageWeapon, ...], tuple[StageSkill, ...], tuple[StageSkill, ...]]
# The lists are not compared: no stored stage data holds them yet, and each survey writes the
# crops to its own run directory.
UNCOMPARED = frozenset(
    {
        "weapons",
        "mech_skills",
        "pilot_skills",
        "mech_abilities",
        "pilot_abilities",
        "optional_parts",
        "mech_properties",
        "combination",
        "names",
    }
)


# A list is None when the survey did not read its page.
@dataclass(frozen=True)
class UnitAbilities:
    mech_abilities: tuple[StageAbility, ...] | None
    pilot_abilities: tuple[StageAbility, ...] | None
    optional_parts: tuple[StageTextItem, ...] | None
    mech_properties: tuple[StageTextItem, ...] | None


def stage_data(
    judgment: geo.MapJudgment,
    details: Mapping[geo.MapCell, Sequence[read.UnitDetailReading]],
    stage: str,
    app_version: str,
    code_version: str,
    lists: Mapping[geo.MapCell, UnitLists | None] | None = None,
    abilities: Mapping[geo.MapCell, UnitAbilities] | None = None,
    terrain: Mapping[geo.MapCell, CellTerrain] | None = None,
) -> StageData:
    """'details' holds the readings of the unit detail pages of each unit, by the anchor cell
    of the unit, in time order. 'lists' holds the '武裝、技能' lists by the same cell, and
    'abilities' the '能力' lists and the mech properties. 'terrain' holds only the cells that
    the survey read."""
    columns, rows = judgment.columns.size(), judgment.rows.size()
    assert columns is not None and rows is not None, "a finished survey closes both axes"
    unit_cells: defaultdict[geo.UnitId, list[geo.MapCell]] = defaultdict(list)
    for cell, unit_id in judgment.unit_cells.items():
        unit_cells[unit_id].append(cell)
    units: list[StageUnit] = []
    for unit_id, unit in judgment.units.items():
        assert unit.controllable is not None, "a finished survey knows the control of each unit"
        if unit.controllable:
            continue
        xs = [x for x, _ in unit_cells[unit_id]]
        ys = [y for _, y in unit_cells[unit_id]]
        anchor = (min(xs), min(ys))
        # mapgeom takes a faction only from the left panel, and the left panel shows an
        # enemy. So a unit that the player does not control and that no left panel showed
        # is an NPC ally.
        faction = Faction.ENEMY if unit.faction is geo.Faction.ENEMY else Faction.ALLY
        units.append(
            StageUnit(
                anchor,
                (max(xs) - min(xs) + 1, max(ys) - min(ys) + 1),
                faction,
                False,
                _brief(unit.brief),
                _with_abilities(
                    _with_lists(unit_detail(details.get(anchor, ())), (lists or {}).get(anchor)),
                    (abilities or {}).get(anchor),
                ),
            )
        )
    return StageData(
        stage=stage,
        app_version=app_version,
        code_version=code_version,
        columns=columns,
        rows=rows,
        terrain=dict(terrain or {}),
        deploy_cells=(),
        units=tuple(sorted(units, key=lambda unit: _reading_order(unit.pos))),
        victory=(),
        events=(),
    )


def _with_lists(detail: UnitDetail, lists: UnitLists | None) -> UnitDetail:
    if lists is None:
        return detail
    weapons, mech_skills, pilot_skills = lists
    return replace(detail, weapons=weapons, mech_skills=mech_skills, pilot_skills=pilot_skills)


def _with_abilities(detail: UnitDetail, abilities: UnitAbilities | None) -> UnitDetail:
    if abilities is None:
        return detail
    return replace(
        detail,
        mech_abilities=abilities.mech_abilities,
        pilot_abilities=abilities.pilot_abilities,
        optional_parts=abilities.optional_parts,
        mech_properties=abilities.mech_properties,
    )


def differences(stored: StageData, surveyed: StageData) -> tuple[str, ...]:
    """Return one line for each fact of the stored data that the survey does not repeat.

    The code version is not compared: it records the code, not the stage.
    """
    found = [
        f"{name}: {getattr(stored, name)} -> {getattr(surveyed, name)}"
        for name in ("columns", "rows", "deploy_cells")
        if getattr(stored, name) != getattr(surveyed, name)
    ]
    found.extend(_terrain_differences(stored.terrain, surveyed.terrain))
    old_units = {unit.pos: unit for unit in stored.units}
    new_units = {unit.pos: unit for unit in surveyed.units}
    for pos in sorted(old_units.keys() | new_units.keys(), key=_reading_order):
        old, new = old_units.get(pos), new_units.get(pos)
        if new is None:
            found.append(f"unit {pos}: missing")
        elif old is None:
            found.append(f"unit {pos}: new")
        else:
            found.extend(f"unit {pos}: {line}" for line in _unit_differences(old, new))
    return tuple(found)


def _terrain_differences(
    stored: Mapping[StageCell, CellTerrain], surveyed: Mapping[StageCell, CellTerrain]
) -> Iterator[str]:
    """Compare only the cells where both sides hold the whole terrain box. A 'unit' terrain
    can miss a terrain of its cell."""
    for cell in sorted(stored.keys() & surveyed.keys(), key=_reading_order):
        old, new = stored[cell], surveyed[cell]
        if old.source is not TerrainSource.BOX or new.source is not TerrainSource.BOX:
            continue
        if old.terrains != new.terrains:
            before, after = sorted(old.terrains), sorted(new.terrains)
            yield f"terrain {cell}: {'+'.join(before)} -> {'+'.join(after)}"


def _unit_differences(old: StageUnit, new: StageUnit) -> list[str]:
    found = [
        f"{name} {getattr(old, name)} -> {getattr(new, name)}"
        for name in ("size", "faction", "controllable")
        if getattr(old, name) != getattr(new, name)
    ]
    for item in fields(UnitBrief):
        before, after = getattr(old.brief, item.name), getattr(new.brief, item.name)
        if isinstance(before, NameMask) and isinstance(after, NameMask):
            if not same_name(geo.NameMask(before.mask), geo.NameMask(after.mask)):
                found.append(f"{item.name} differs")
        elif before != after:
            found.append(f"{item.name} {before} -> {after}")
    old_detail = {name: value for name, value in _items(old.detail) if name not in UNCOMPARED}
    new_detail = {name: value for name, value in _items(new.detail) if name not in UNCOMPARED}
    found.extend(
        f"{name} {before} -> {new_detail[name]}"
        for name, before in old_detail.items()
        if before != new_detail[name]
    )
    return found


def _items(value: object, name: str = "") -> Iterator[tuple[str, object]]:
    if is_dataclass(value) and not isinstance(value, type):
        for item in fields(value):
            inner = getattr(value, item.name)
            yield from _items(inner, f"{name}.{item.name}" if name else item.name)
    else:
        yield name, value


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
