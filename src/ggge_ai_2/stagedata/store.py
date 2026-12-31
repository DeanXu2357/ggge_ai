"""Read and write the stage data in the game data store (docs/how-to/game-data-db.md)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from dataclasses import fields
from types import TracebackType
from typing import Any, cast

import cv2
import numpy as np
import psycopg
from psycopg import sql
from psycopg.rows import TupleRow
from psycopg.types.json import Jsonb

from ggge_ai_2.cells import WorldCell
from ggge_ai_2.gamedata.store import database_url
from ggge_ai_2.stagedata.contract import (
    CellTerrain,
    ChipKind,
    DamageType,
    Faction,
    GridMark,
    MechCondition,
    MechParameters,
    ModifierEffectState,
    NameMask,
    Parameter,
    PilotCondition,
    PilotParameters,
    PilotState,
    RangeGrid,
    StageAbility,
    StageAbilityEntry,
    StageChip,
    StageCombination,
    StageData,
    StageModifierEffects,
    StageNames,
    StageSeries,
    StageSkill,
    StageTag,
    StageTextItem,
    StageUnit,
    StageWeapon,
    Terrain,
    TerrainAdaptability,
    TerrainSource,
    UnitBrief,
    UnitDetail,
    UnitRole,
    WeaponCategory,
)

UNIT_COLUMNS = (
    "sort",
    "anchor_column",
    "anchor_row",
    "width",
    "height",
    "faction",
    "controllable",
    "mech_role",
    "mech_name_mask",
    "hp",
    "en",
    "pilot_role",
    "pilot_name_mask",
    "mp",
    "mp_max",
    "pilot_state",
)
MECH_PARAMETERS = tuple(item.name for item in fields(MechParameters) if item.name != "level")
PILOT_PARAMETERS = tuple(item.name for item in fields(PilotParameters) if item.name != "level")
DETAIL_COLUMNS = (
    "total_power",
    *(f"mech_condition_{item.name}" for item in fields(MechCondition)),
    # Includes pilot_condition_state and pilot_condition_damage for now to leave the PostgreSQL
    # schema untouched; summary parsing writes None until a follow-up migration drops them.
    *(f"pilot_condition_{item.name}" for item in fields(PilotCondition)),
    "mech_parameters_level",
    *(f"mech_parameters_{name}_{part}" for name in MECH_PARAMETERS for part in ("total", "bonus")),
    "pilot_parameters_level",
    *(
        f"pilot_parameters_{name}_{part}"
        for name in PILOT_PARAMETERS
        for part in ("total", "bonus")
    ),
)
ADAPTABILITY_COLUMNS = tuple(
    f"terrain_adaptability_{item.name}" for item in fields(TerrainAdaptability)
)
LIST_COLUMNS = (
    "weapons",
    "mech_skills",
    "pilot_skills",
    "mech_abilities",
    "pilot_abilities",
    "optional_parts",
    "mech_properties",
)
# One JSON object for each unit.
OBJECT_COLUMNS = ("combination", "names")
KEY = "stage_id = %s AND stage_app_version = %s AND stage_run_id = %s"


class PostgresStageStore:
    def __init__(self, conninfo: str | None = None) -> None:
        self._connection = psycopg.connect(conninfo or database_url(), autocommit=True)

    def close(self) -> None:
        self._connection.close()

    def __enter__(self) -> PostgresStageStore:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def load(self, stage: str, app_version: str, run_id: str | None = None) -> StageData | None:
        with self._connection.cursor() as cursor:
            head = cursor.execute(
                "SELECT run_id, surveyed_at, code_version, column_count, row_count FROM stage"
                " WHERE id = %s AND app_version = %s AND (%s::text IS NULL OR run_id = %s)"
                " ORDER BY surveyed_at DESC NULLS LAST, run_id DESC LIMIT 1",
                (stage, app_version, run_id, run_id),
            ).fetchone()
            if head is None:
                return None
            found_run, surveyed_at, code_version, columns, rows = head
            key = (stage, app_version, found_run)
            terrain: defaultdict[WorldCell, set[Terrain]] = defaultdict(set)
            sources: dict[WorldCell, TerrainSource] = {}
            for column, row, name, source in cursor.execute(
                f"SELECT cell_column, cell_row, terrain, source FROM stage_terrain WHERE {KEY}",
                key,
            ):
                cell = WorldCell((column, row))
                terrain[cell].add(Terrain(name))
                sources[cell] = TerrainSource(source)
            deploy_cells = tuple(
                WorldCell((column, row))
                for column, row in cursor.execute(
                    f"SELECT cell_column, cell_row FROM stage_deploy_cell WHERE {KEY}"
                    " ORDER BY slot",
                    key,
                )
            )
            units = tuple(
                _unit(row)
                for row in cursor.execute(
                    sql.SQL("SELECT {} FROM stage_unit WHERE " + KEY + " ORDER BY sort").format(
                        _names(
                            UNIT_COLUMNS
                            + DETAIL_COLUMNS
                            + ADAPTABILITY_COLUMNS
                            + LIST_COLUMNS
                            + OBJECT_COLUMNS
                        )
                    ),
                    key,
                )
            )
        return StageData(
            stage=stage,
            app_version=app_version,
            code_version=code_version,
            columns=columns,
            rows=rows,
            terrain={
                cell: CellTerrain(frozenset(names), sources[cell])
                for cell, names in terrain.items()
            },
            deploy_cells=deploy_cells,
            units=units,
            victory=(),
            events=(),
            run_id=found_run,
            surveyed_at=surveyed_at,
        )

    def save(self, data: StageData) -> None:
        if data.surveyed_at is None:
            raise ValueError("stage data needs 'surveyed_at' to be newer than the legacy data")
        key = (data.stage, data.app_version, data.run_id)
        with self._connection.transaction(), self._connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO stage (id, app_version, run_id, surveyed_at, code_version,"
                " column_count, row_count) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (*key, data.surveyed_at, data.code_version, data.columns, data.rows),
            )
            cursor.executemany(
                "INSERT INTO stage_terrain"
                " (stage_id, stage_app_version, stage_run_id, cell_column, cell_row, terrain,"
                " source) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                [
                    (*key, column, row, terrain.value, cell.source.value)
                    for (column, row), cell in data.terrain.items()
                    for terrain in cell.terrains
                ],
            )
            cursor.executemany(
                "INSERT INTO stage_deploy_cell"
                " (stage_id, stage_app_version, stage_run_id, slot, cell_column, cell_row)"
                " VALUES (%s, %s, %s, %s, %s, %s)",
                [(*key, slot, column, row) for slot, (column, row) in enumerate(data.deploy_cells)],
            )
            columns = (
                "stage_id",
                "stage_app_version",
                "stage_run_id",
                *UNIT_COLUMNS,
                *DETAIL_COLUMNS,
                *ADAPTABILITY_COLUMNS,
                *LIST_COLUMNS,
                *OBJECT_COLUMNS,
            )
            cursor.executemany(
                sql.SQL("INSERT INTO stage_unit ({}) VALUES ({})").format(
                    _names(columns), sql.SQL(", ").join(sql.Placeholder() * len(columns))
                ),
                [
                    (
                        *key,
                        *_unit_row(sort, unit),
                        *_detail_row(unit.detail),
                        *_adaptability_row(unit.detail.terrain_adaptability),
                        *_list_row(unit.detail),
                        *_object_row(unit.detail),
                    )
                    for sort, unit in enumerate(data.units)
                ],
            )


def _unit_row(sort: int, unit: StageUnit) -> tuple[object, ...]:
    brief = unit.brief
    return (
        sort,
        *unit.pos,
        *unit.size,
        unit.faction.value,
        unit.controllable,
        brief.mech_role.value,
        _png(brief.mech_name),
        brief.hp,
        brief.en,
        brief.pilot_role.value,
        _png(brief.pilot_name),
        brief.mp,
        brief.mp_max,
        brief.state.value,
    )


def _names(columns: tuple[str, ...]) -> sql.Composed:
    return sql.SQL(", ").join(sql.Identifier(column) for column in columns)


def _detail_row(detail: UnitDetail) -> tuple[object, ...]:
    mech, pilot = detail.mech_condition, detail.pilot_condition
    return (
        detail.total_power,
        *(getattr(mech, item.name) for item in fields(mech)),
        *(
            None if value is None else value.value if isinstance(value, PilotState) else value
            for value in (getattr(pilot, item.name) for item in fields(pilot))
        ),
        detail.mech_parameters.level,
        *_parameter_values(detail.mech_parameters, MECH_PARAMETERS),
        detail.pilot_parameters.level,
        *_parameter_values(detail.pilot_parameters, PILOT_PARAMETERS),
    )


def _adaptability_row(adaptability: TerrainAdaptability) -> tuple[int | None, ...]:
    return tuple(getattr(adaptability, item.name) for item in fields(adaptability))


def _parameter_values(
    block: MechParameters | PilotParameters, names: tuple[str, ...]
) -> Iterator[int | None]:
    for name in names:
        parameter: Parameter = getattr(block, name)
        yield parameter.total
        yield parameter.bonus


def _list_row(detail: UnitDetail) -> tuple[Jsonb | None, ...]:
    writers: dict[str, Callable[[Any], dict[str, object]]] = {
        "weapons": _weapon_json,
        "mech_skills": _skill_json,
        "pilot_skills": _skill_json,
        "mech_abilities": _ability_json,
        "pilot_abilities": _ability_json,
        "optional_parts": _text_item_json,
        "mech_properties": _text_item_json,
    }
    items: dict[str, tuple[object, ...] | None] = {
        column: getattr(detail, column) for column in LIST_COLUMNS
    }
    return tuple(
        None if value is None else Jsonb([writers[column](item) for item in value])
        for column, value in items.items()
    )


def _object_row(detail: UnitDetail) -> tuple[Jsonb | None, ...]:
    combination, names = detail.combination, detail.names
    return (
        None if combination is None else Jsonb(_combination_json(combination)),
        None
        if names is None
        else Jsonb(
            {
                "mech": _text_json(names.mech),
                "pilot": _text_json(names.pilot),
                "crops": dict(names.crops),
            }
        ),
    )


def _combination_json(combination: StageCombination) -> dict[str, object]:
    effects = combination.modifier_effects
    return {
        "modifier_effects": {"state": effects.state.value, "crops": dict(effects.crops)},
        "mech_tags": [_tag_json(tag) for tag in combination.mech_tags],
        "pilot_tags": [_tag_json(tag) for tag in combination.pilot_tags],
        "mech_series": [_series_json(item) for item in combination.mech_series],
        "pilot_series": [_series_json(item) for item in combination.pilot_series],
    }


def _tag_json(tag: StageTag) -> dict[str, object]:
    return {
        "text": _text_json(tag.text),
        "applied_bonus": tag.applied_bonus,
        "crops": dict(tag.crops),
    }


def _series_json(item: StageSeries) -> dict[str, object]:
    return {
        "logo": _text_json(item.logo),
        "chinese": item.chinese,
        "crops": dict(item.crops),
    }


def _text_json(text: tuple[str, ...] | None) -> list[str] | None:
    return None if text is None else list(text)


def _values(items: frozenset[WeaponCategory] | frozenset[DamageType] | None) -> list[str] | None:
    return None if items is None else sorted(item.value for item in items)


def _weapon_json(weapon: StageWeapon) -> dict[str, object]:
    grid = weapon.grid
    return {
        "name": _text_json(weapon.name),
        "level": weapon.level,
        "ex": weapon.ex,
        "categories": _values(weapon.categories),
        "range": weapon.range,
        "power": weapon.power,
        "en": weapon.en,
        "hit": weapon.hit,
        "critical": weapon.critical,
        "ammo": weapon.ammo,
        "damage_types": _values(weapon.damage_types),
        "target": weapon.target,
        "grid": None
        if grid is None
        else {
            "size": grid.size,
            "cells": [
                [column, row, sorted(mark.value for mark in marks)]
                for (column, row), marks in sorted(grid.cells.items())
            ],
            "origin": None if grid.origin is None else list(grid.origin),
        },
        "effect": _text_json(weapon.effect),
        "core": _text_json(weapon.core),
        "limit": _text_json(weapon.limit),
        "crops": dict(weapon.crops),
    }


def _skill_json(skill: StageSkill) -> dict[str, object]:
    return {
        "name": _text_json(skill.name),
        "level": skill.level,
        "sp": skill.sp,
        "description": _text_json(skill.description),
        "crops": dict(skill.crops),
        "locked": skill.locked,
    }


def _ability_json(ability: StageAbility) -> dict[str, object]:
    return {
        "name": _text_json(ability.name),
        "level": ability.level,
        "group": ability.group,
        "entries": [
            {
                "chips": [
                    {
                        "kind": None if chip.kind is None else chip.kind.value,
                        "label": chip.label,
                        "text": chip.text,
                    }
                    for chip in entry.chips
                ],
                "lines": _text_json(entry.lines),
            }
            for entry in ability.entries
        ],
        "crops": dict(ability.crops),
    }


def _text_item_json(item: StageTextItem) -> dict[str, object]:
    return {
        "name": _text_json(item.name),
        "description": _text_json(item.description),
        "crops": dict(item.crops),
    }


def _text(value: object) -> tuple[str, ...] | None:
    return None if value is None else tuple(str(line) for line in cast(list[object], value))


def _weapon(item: dict[str, Any]) -> StageWeapon:
    grid = item["grid"]
    return StageWeapon(
        name=_text(item["name"]),
        level=item["level"],
        ex=item["ex"],
        categories=None
        if item["categories"] is None
        else frozenset(WeaponCategory(value) for value in item["categories"]),
        range=item["range"],
        power=item["power"],
        en=item["en"],
        hit=item["hit"],
        critical=item["critical"],
        ammo=item["ammo"],
        damage_types=None
        if item["damage_types"] is None
        else frozenset(DamageType(value) for value in item["damage_types"]),
        target=item["target"],
        grid=None
        if grid is None
        else RangeGrid(
            grid["size"],
            {
                (column, row): frozenset(GridMark(mark) for mark in marks)
                for column, row, marks in grid["cells"]
            },
            None if grid["origin"] is None else (grid["origin"][0], grid["origin"][1]),
        ),
        effect=_text(item["effect"]),
        core=_text(item["core"]),
        limit=_text(item["limit"]),
        crops=dict(item["crops"]),
    )


def _skill(item: dict[str, Any]) -> StageSkill:
    return StageSkill(
        name=_text(item["name"]),
        level=item["level"],
        sp=item["sp"],
        description=_text(item["description"]),
        crops=dict(item["crops"]),
        locked=item.get("locked"),
    )


def _chips(entry: dict[str, Any]) -> tuple[StageChip, ...]:
    if "chips" in entry:
        return tuple(_chip(item) for item in entry["chips"])
    # Stage data from before a panel could hold two chips.
    return () if entry["chip"] is None else (_chip(entry["chip"]),)


def _chip(item: dict[str, Any]) -> StageChip:
    kind = item["kind"]
    return StageChip(None if kind is None else ChipKind(kind), item["label"], item["text"])


def _ability(item: dict[str, Any]) -> StageAbility:
    return StageAbility(
        name=_text(item["name"]),
        level=item["level"],
        group=item["group"],
        entries=tuple(
            StageAbilityEntry(_chips(entry), _text(entry["lines"])) for entry in item["entries"]
        ),
        crops=dict(item["crops"]),
    )


def _text_item(item: dict[str, Any]) -> StageTextItem:
    return StageTextItem(
        name=_text(item["name"]),
        description=_text(item["description"]),
        crops=dict(item["crops"]),
    )


def _combination(item: dict[str, Any] | None) -> StageCombination | None:
    if item is None:
        return None

    def tags(name: str) -> tuple[StageTag, ...]:
        return tuple(
            StageTag(_text(tag["text"]), tag["applied_bonus"], dict(tag["crops"]))
            for tag in item[name]
        )

    def series(name: str) -> tuple[StageSeries, ...]:
        return tuple(
            StageSeries(_text(one["logo"]), one["chinese"], dict(one["crops"]))
            for one in item[name]
        )

    effects = item["modifier_effects"]
    return StageCombination(
        modifier_effects=StageModifierEffects(
            ModifierEffectState(effects["state"]), dict(effects["crops"])
        ),
        mech_tags=tags("mech_tags"),
        pilot_tags=tags("pilot_tags"),
        mech_series=series("mech_series"),
        pilot_series=series("pilot_series"),
    )


def _stage_names(item: dict[str, Any] | None) -> StageNames | None:
    if item is None:
        return None
    return StageNames(_text(item["mech"]), _text(item["pilot"]), dict(item["crops"]))


def _lists(values: Sequence[object]) -> dict[str, Any]:
    readers: dict[str, Callable[[dict[str, Any]], object]] = {
        "weapons": _weapon,
        "mech_skills": _skill,
        "pilot_skills": _skill,
        "mech_abilities": _ability,
        "pilot_abilities": _ability,
        "optional_parts": _text_item,
        "mech_properties": _text_item,
    }
    lists: dict[str, Any] = {}
    for column, value in zip(LIST_COLUMNS, values, strict=True):
        items = cast(list[dict[str, Any]] | None, value)
        lists[column] = None if items is None else tuple(readers[column](item) for item in items)
    return lists


def _detail(values: Sequence[object]) -> UnitDetail:
    numbers = DETAIL_COLUMNS + ADAPTABILITY_COLUMNS
    named = dict(zip(numbers, values[: len(numbers)], strict=True))

    def number(column: str) -> int | None:
        return cast(int | None, named[column])

    def parameters(block: str, names: tuple[str, ...]) -> dict[str, Parameter]:
        return {
            name: Parameter(number(f"{block}_{name}_total"), number(f"{block}_{name}_bonus"))
            for name in names
        }

    lists = values[len(numbers) : -len(OBJECT_COLUMNS)]
    combination, names = cast(list[dict[str, Any] | None], values[-len(OBJECT_COLUMNS) :])
    state = named["pilot_condition_state"]
    return UnitDetail(
        total_power=number("total_power"),
        mech_condition=MechCondition(
            **{item.name: number(f"mech_condition_{item.name}") for item in fields(MechCondition)}
        ),
        pilot_condition=PilotCondition(
            **{
                item.name: number(f"pilot_condition_{item.name}")
                for item in fields(PilotCondition)
                if item.name != "state"
            },
            state=None if state is None else PilotState(str(state)),
        ),
        mech_parameters=MechParameters(
            number("mech_parameters_level"), **parameters("mech_parameters", MECH_PARAMETERS)
        ),
        pilot_parameters=PilotParameters(
            number("pilot_parameters_level"), **parameters("pilot_parameters", PILOT_PARAMETERS)
        ),
        terrain_adaptability=TerrainAdaptability(
            **{
                item.name: number(f"terrain_adaptability_{item.name}")
                for item in fields(TerrainAdaptability)
            }
        ),
        combination=_combination(combination),
        names=_stage_names(names),
        **_lists(lists),
    )


def _unit(row: TupleRow) -> StageUnit:
    (
        _,
        column,
        anchor_row,
        width,
        height,
        faction,
        controllable,
        mech_role,
        mech_name,
        hp,
        en,
        pilot_role,
        pilot_name,
        mp,
        mp_max,
        state,
    ) = row[: len(UNIT_COLUMNS)]
    brief = UnitBrief(
        mech_role=UnitRole(mech_role),
        mech_name=_mask(mech_name),
        hp=hp,
        en=en,
        pilot_role=UnitRole(pilot_role),
        pilot_name=_mask(pilot_name),
        mp=mp,
        mp_max=mp_max,
        state=PilotState(state),
    )
    return StageUnit(
        WorldCell((column, anchor_row)),
        (width, height),
        Faction(faction),
        controllable,
        brief,
        _detail(row[len(UNIT_COLUMNS) :]),
    )


def _png(name: NameMask) -> bytes:
    encoded, buffer = cv2.imencode(".png", name.mask)
    assert encoded, "PNG encodes every 8-bit gray mask"
    return buffer.tobytes()


def _mask(data: bytes) -> NameMask:
    mask = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    assert mask is not None, "the store holds only the PNG that '_png' writes"
    return NameMask(mask)
