"""Read and write the stage data in the game data store (docs/how-to/game-data-db.md)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import fields
from types import TracebackType
from typing import cast

import cv2
import numpy as np
import psycopg
from psycopg import sql
from psycopg.rows import TupleRow

from ggge_ai_2.gamedata.store import database_url
from ggge_ai_2.stagedata.contract import (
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
    StageUnit,
    Terrain,
    UnitBrief,
    UnitDetail,
    UnitRole,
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
KEY = "stage_id = %s AND stage_app_version = %s"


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

    def load(self, stage: str, app_version: str) -> StageData | None:
        key = (stage, app_version)
        with self._connection.cursor() as cursor:
            head = cursor.execute(
                "SELECT code_version, column_count, row_count FROM stage"
                " WHERE id = %s AND app_version = %s",
                key,
            ).fetchone()
            if head is None:
                return None
            terrain: defaultdict[StageCell, set[Terrain]] = defaultdict(set)
            for column, row, name in cursor.execute(
                f"SELECT cell_column, cell_row, terrain FROM stage_terrain WHERE {KEY}", key
            ):
                terrain[(column, row)].add(Terrain(name))
            deploy_cells = tuple(
                (column, row)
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
                        _names(UNIT_COLUMNS + DETAIL_COLUMNS)
                    ),
                    key,
                )
            )
        code_version, columns, rows = head
        return StageData(
            stage=stage,
            app_version=app_version,
            code_version=code_version,
            columns=columns,
            rows=rows,
            terrain={cell: frozenset(names) for cell, names in terrain.items()},
            deploy_cells=deploy_cells,
            units=units,
            victory=(),
            events=(),
        )

    def save(self, data: StageData) -> None:
        key = (data.stage, data.app_version)
        with self._connection.transaction(), self._connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO stage (id, app_version, code_version, column_count, row_count)"
                " VALUES (%s, %s, %s, %s, %s)",
                (*key, data.code_version, data.columns, data.rows),
            )
            cursor.executemany(
                "INSERT INTO stage_terrain"
                " (stage_id, stage_app_version, cell_column, cell_row, terrain)"
                " VALUES (%s, %s, %s, %s, %s)",
                [
                    (*key, column, row, terrain.value)
                    for (column, row), terrains in data.terrain.items()
                    for terrain in terrains
                ],
            )
            cursor.executemany(
                "INSERT INTO stage_deploy_cell"
                " (stage_id, stage_app_version, slot, cell_column, cell_row)"
                " VALUES (%s, %s, %s, %s, %s)",
                [(*key, slot, column, row) for slot, (column, row) in enumerate(data.deploy_cells)],
            )
            columns = ("stage_id", "stage_app_version", *UNIT_COLUMNS, *DETAIL_COLUMNS)
            cursor.executemany(
                sql.SQL("INSERT INTO stage_unit ({}) VALUES ({})").format(
                    _names(columns), sql.SQL(", ").join(sql.Placeholder() * len(columns))
                ),
                [
                    (*key, *_unit_row(sort, unit), *_detail_row(unit.detail))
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


def _parameter_values(
    block: MechParameters | PilotParameters, names: tuple[str, ...]
) -> Iterator[int | None]:
    for name in names:
        parameter: Parameter = getattr(block, name)
        yield parameter.total
        yield parameter.bonus


def _detail(values: Sequence[object]) -> UnitDetail:
    named = dict(zip(DETAIL_COLUMNS, values, strict=True))

    def number(column: str) -> int | None:
        return cast(int | None, named[column])

    def parameters(block: str, names: tuple[str, ...]) -> dict[str, Parameter]:
        return {
            name: Parameter(number(f"{block}_{name}_total"), number(f"{block}_{name}_bonus"))
            for name in names
        }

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
        (column, anchor_row),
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
