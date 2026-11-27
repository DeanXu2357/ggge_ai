from __future__ import annotations

import functools
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

import cv2
import numpy as np

from ggge_ai_2.interpreter.contract import AutoMode

LABELED = Path(__file__).resolve().parents[2] / "data" / "labeled"
CASES = LABELED / "cases.jsonl"
FRAMES = LABELED / "frames"
UNIT_DETAIL_BLOCKS = (
    "total_power",
    "mech_condition",
    "pilot_condition",
    "mech_parameters",
    "pilot_parameters",
)


@dataclass(frozen=True)
class MapLabel:
    cells: frozenset[tuple[int, int]]
    borders: frozenset[str]
    units: frozenset[tuple[tuple[int, int], tuple[int, int]]]
    # None when the user has not ruled the cut units of the frame.
    cropped: frozenset[tuple[tuple[int, int], tuple[int, int]]] | None
    controllable: frozenset[tuple[int, int]]
    occupied: frozenset[tuple[int, int]]
    selected: tuple[int, int] | None
    enemy_selected: tuple[int, int] | None
    markers: dict[str, frozenset[tuple[int, int]]]


@dataclass(frozen=True)
class TapMarkLabel:
    point: tuple[int, int]
    # None when the terrain box is outside the frame.
    terrain: tuple[str, ...] | None


@dataclass(frozen=True)
class Case:
    id: str
    source: str
    index: int
    file: str
    t: float | None
    sha256: str
    screen: str
    transition: bool
    auto: AutoMode | None
    power_save: str | None
    phase: str | None
    map: MapLabel | None
    elements: dict[str, str | None]
    unit_panel: dict[str, dict[str, object]] | None
    enemy_panel: dict[str, dict[str, object]] | None
    # None also when the user has not ruled the mark; 'tap_mark_ruled' tells the two apart.
    tap_mark: TapMarkLabel | None
    tap_mark_ruled: bool
    # The reading blocks of a unit detail page, by block name. None when the user has not
    # ruled the frame.
    unit_detail: dict[str, object] | None
    weapon_skill_list: dict[str, Any] | None
    weapon_info: dict[str, Any] | None


@functools.cache
def cases() -> tuple[Case, ...]:
    rows = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line]
    return tuple(_case(row) for row in rows)


def _case(row: dict[str, object]) -> Case:
    auto = row["auto"]
    return Case(
        id=str(row["id"]),
        source=str(row["source"]),
        index=int(str(row["index"])),
        file=str(row["file"]),
        t=None if row["t"] is None else float(str(row["t"])),
        sha256=str(row["sha256"]),
        screen=str(row["screen"]),
        transition=row["transition"] is True,
        auto=None if auto is None else AutoMode(str(auto)),
        power_save=None if row["power_save"] is None else str(row["power_save"]),
        phase=None if row["phase"] is None else str(row["phase"]),
        map=None if row["map"] is None else _map_label(cast(dict[str, Any], row["map"])),
        elements={
            str(name): None if value is None else str(value)
            for name, value in cast(dict[str, object], row["elements"]).items()
        },
        unit_panel=cast(dict[str, dict[str, object]] | None, row.get("unit_panel")),
        enemy_panel=cast(dict[str, dict[str, object]] | None, row.get("enemy_panel")),
        tap_mark=_tap_mark(cast(dict[str, Any] | None, row.get("tap_mark"))),
        tap_mark_ruled="tap_mark" in row,
        unit_detail=(
            {block: row[block] for block in UNIT_DETAIL_BLOCKS}
            if UNIT_DETAIL_BLOCKS[0] in row
            else None
        ),
        weapon_skill_list=cast(dict[str, Any] | None, row.get("weapon_skill_list")),
        weapon_info=cast(dict[str, Any] | None, row.get("weapon_info")),
    )


def _tap_mark(label: dict[str, Any] | None) -> TapMarkLabel | None:
    if label is None:
        return None
    terrain = label["terrain"]
    return TapMarkLabel(
        point=(int(label["point"][0]), int(label["point"][1])),
        terrain=None if terrain is None else tuple(str(name) for name in terrain),
    )


def _map_label(label: dict[str, Any]) -> MapLabel:
    def cells(key: str) -> frozenset[tuple[int, int]]:
        return frozenset((int(x), int(y)) for x, y in label[key])

    return MapLabel(
        cells=cells("cells"),
        borders=frozenset(str(edge) for edge in label["borders"]),
        units=frozenset(_unit(unit) for unit in label["units"]),
        cropped=None
        if "cropped" not in label
        else frozenset(_unit(unit) for unit in label["cropped"]),
        controllable=cells("controllable"),
        occupied=frozenset(
            cell
            for unit in label["units"] + label.get("cropped", [])
            for cell in _footprint(unit) + _extra(unit)
        ),
        selected=None
        if label["selected"] is None
        else (int(label["selected"][0]), int(label["selected"][1])),
        enemy_selected=None
        if label.get("enemy_selected") is None
        else (int(label["enemy_selected"][0]), int(label["enemy_selected"][1])),
        markers={
            name: frozenset((int(x), int(y)) for x, y in marked)
            for name, marked in label["markers"].items()
        },
    )


def _unit(unit: dict[str, Any]) -> tuple[tuple[int, int], tuple[int, int]]:
    return (
        (int(unit["pos"][0]), int(unit["pos"][1])),
        (int(unit["size"][0]), int(unit["size"][1])),
    )


def _footprint(unit: dict[str, Any]) -> list[tuple[int, int]]:
    (column, row), (width, height) = unit["pos"], unit["size"]
    return [(int(column) + dx, int(row) + dy) for dx in range(width) for dy in range(height)]


def _extra(unit: dict[str, Any]) -> list[tuple[int, int]]:
    return [(int(column), int(row)) for column, row in unit.get("extra", [])]


def load_image(case: Case) -> np.ndarray:
    path = FRAMES / case.file
    image = cv2.imread(str(path))
    if image is None:
        raise FileNotFoundError(path)
    return np.asarray(image)


DATA = LABELED.parent
DRAFTED_CASES = DATA / "drafted" / "cases.jsonl"


@dataclass(frozen=True)
class ReadingCase:
    """A frame with a ruling of the '武裝、技能' tab or of '武裝詳情'."""

    id: str
    path: Path
    screen: str
    weapon_skill_list: dict[str, Any] | None
    weapon_info: dict[str, Any] | None


@functools.cache
def drafted_cases() -> tuple[ReadingCase, ...]:
    """Return the cases that Claude drafted and the user did not rule yet (data/drafted/README.md)."""
    rows = [
        json.loads(line) for line in DRAFTED_CASES.read_text(encoding="utf-8").splitlines() if line
    ]
    return tuple(
        ReadingCase(
            id=str(row["id"]),
            path=DATA / str(row["frame"]),
            screen=str(row["screen"]),
            weapon_skill_list=row.get("weapon_skill_list"),
            weapon_info=row.get("weapon_info"),
        )
        for row in rows
    )


@functools.cache
def reading_cases() -> tuple[ReadingCase, ...]:
    labeled = tuple(
        ReadingCase(
            case.id, FRAMES / case.file, case.screen, case.weapon_skill_list, case.weapon_info
        )
        for case in cases()
        if case.weapon_skill_list is not None or case.weapon_info is not None
    )
    return labeled + drafted_cases()


def load_reading_image(case: ReadingCase) -> np.ndarray:
    image = cv2.imread(str(case.path))
    if image is None:
        raise FileNotFoundError(case.path)
    return np.asarray(image)
