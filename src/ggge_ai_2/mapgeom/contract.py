from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Protocol

import numpy as np

from ggge_ai_2.cells import ScreenCell, WorldCell


class ViewPhase(StrEnum):
    PLAYER = "player"
    NON_PLAYER = "non_player"


class CellSeen(StrEnum):
    OCCUPIED = "occupied"
    EMPTY = "empty"
    UNREADABLE = "unreadable"


class Side(StrEnum):
    TOP = "top"
    BOTTOM = "bottom"
    LEFT = "left"
    RIGHT = "right"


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
    mech_role: UnitRole | None
    mech_name: NameMask | None
    hp: int | None
    en: int | None
    pilot_role: UnitRole | None
    pilot_name: NameMask | None
    mp: int | None
    mp_max: int | None
    state: PilotState | None


@dataclass(frozen=True)
class CellVotes:
    occupied: int = 0
    empty: int = 0
    locked_occupied: int = 0
    locked_empty: int = 0


@dataclass(frozen=True)
class UnitVotes:
    seen: int = 1
    refuted: int = 0
    locked: int = 0
    controllable_true: int = 0
    controllable_false: int = 0
    locked_controllable_true: int = 0
    locked_controllable_false: int = 0
    attackable_true: int = 0
    attackable_false: int = 0


@dataclass(frozen=True)
class ViewUnit:
    pos: ScreenCell
    size: tuple[int, int]
    controllable: bool | None
    # True when the left panel shows the unit, False when the right panel shows it.
    attackable: bool | None
    brief: UnitBrief | None
    votes: UnitVotes | None = None


# Within one judge() call, every input view with a mark refers to the same world cell.
# When 'empty' is True, the mark also proves that its cell is empty.
# When 'empty' is False, the mark aligns views without overriding cell occupancy.
@dataclass(frozen=True)
class ViewMark:
    cell: ScreenCell
    empty: bool = True


@dataclass(frozen=True)
class View:
    stage: str | None
    turn: int | None
    phase: ViewPhase | None
    cells: Mapping[ScreenCell, CellSeen]
    borders: frozenset[Side]
    units: tuple[ViewUnit, ...]
    mark: ViewMark | None = None
    frames: frozenset[int] = frozenset()
    cell_votes: Mapping[ScreenCell, CellVotes] | None = None


class CellContent(StrEnum):
    OCCUPIED = "occupied"
    EMPTY = "empty"


@dataclass(frozen=True)
class Axis:
    length: int
    start_closed: bool
    end_closed: bool

    def size(self) -> int | None:
        """Return the size of the whole map on this axis, or None while an end is open."""
        return self.length if self.start_closed and self.end_closed else None


# Warning: a unit id is valid only in its own judgment. Do not compare ids between
# two judgments.
UnitId = int


@dataclass(frozen=True)
class MapUnit:
    controllable: bool | None
    attackable: bool | None
    brief: UnitBrief | None


@dataclass(frozen=True)
class MapJudgment:
    stage: str | None
    turn: int | None
    phase: ViewPhase | None
    columns: Axis
    rows: Axis
    cells: Mapping[WorldCell, CellContent]
    uncertain: frozenset[WorldCell]
    unit_cells: Mapping[WorldCell, UnitId]
    units: Mapping[UnitId, MapUnit]
    frames: frozenset[int] = frozenset()
    cell_votes: Mapping[WorldCell, CellVotes] = field(default_factory=dict[WorldCell, CellVotes])
    unit_votes: Mapping[UnitId, UnitVotes] = field(default_factory=dict[UnitId, UnitVotes])

    def complete(self) -> bool:
        columns, rows = self.columns.size(), self.rows.size()
        if not columns or not rows:
            return False
        corners = {(0, 0), (columns - 1, 0), (0, rows - 1), (columns - 1, rows - 1)}
        if not corners <= self.cells.keys():
            return False
        inside = [(x, y) for x, y in self.cells if 0 <= x < columns and 0 <= y < rows]
        return len(inside) == columns * rows


@dataclass(frozen=True)
class ViewGroup:
    judgment: MapJudgment
    # The world cell of the screen cell (0, 0) of each view in this group, by input index.
    origins: Mapping[int, WorldCell]

    @property
    def frames(self) -> frozenset[int]:
        return self.judgment.frames


@dataclass(frozen=True)
class Conflict:
    group_a: int
    group_b: int
    side: Side
    # Shift that maps group_b world coordinates into group_a world coordinates.
    shift: tuple[int, int]
    views_a: frozenset[int]
    views_b: frozenset[int]
    frames_a: frozenset[int]
    frames_b: frozenset[int]
    edge_a: int | None
    edge_b: int | None
    by_mark: bool


@dataclass(frozen=True)
class GeometryResult:
    groups: tuple[ViewGroup, ...]
    conflicts: tuple[Conflict, ...]

    @property
    def has_conflict(self) -> bool:
        return bool(self.conflicts)

    @property
    def unified(self) -> bool:
        return len(self.groups) == 1 and not self.conflicts

    @property
    def complete(self) -> bool:
        return self.unified and self.groups[0].judgment.complete()


def as_view(judgment: MapJudgment, mark: ViewMark | None = None) -> View:
    """Turn a partial or complete judgment back into a View for further composition.

    Bounding-box corners are included as UNREADABLE when absent from 'judgment.cells' so
    that the extent and borders of the judgment do not shrink during composition.
    """
    seen_map = {CellContent.OCCUPIED: CellSeen.OCCUPIED, CellContent.EMPTY: CellSeen.EMPTY}
    cells: dict[ScreenCell, CellSeen] = {
        ScreenCell(cell): seen_map[content] for cell, content in judgment.cells.items()
    }
    width, height = judgment.columns.length, judgment.rows.length
    if width > 0 and height > 0:
        for corner in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1)):
            cells.setdefault(ScreenCell(corner), CellSeen.UNREADABLE)
    for cell in judgment.cell_votes:
        cells.setdefault(ScreenCell(cell), CellSeen.UNREADABLE)
    borders: set[Side] = set()
    if judgment.columns.start_closed:
        borders.add(Side.LEFT)
    if judgment.columns.end_closed:
        borders.add(Side.RIGHT)
    if judgment.rows.start_closed:
        borders.add(Side.TOP)
    if judgment.rows.end_closed:
        borders.add(Side.BOTTOM)
    footprints: dict[UnitId, list[WorldCell]] = {}
    for cell, unit_id in judgment.unit_cells.items():
        footprints.setdefault(unit_id, []).append(cell)
    units: list[ViewUnit] = []
    for unit_id in sorted(judgment.units):
        unit = judgment.units[unit_id]
        fp = footprints.get(unit_id)
        if not fp:
            continue
        x0 = min(x for x, _ in fp)
        y0 = min(y for _, y in fp)
        x1 = max(x for x, _ in fp)
        y1 = max(y for _, y in fp)
        units.append(
            ViewUnit(
                pos=ScreenCell((x0, y0)),
                size=(x1 - x0 + 1, y1 - y0 + 1),
                controllable=unit.controllable,
                attackable=unit.attackable,
                brief=unit.brief,
                votes=judgment.unit_votes.get(unit_id),
            )
        )
    votes = (
        {ScreenCell(cell): count for cell, count in judgment.cell_votes.items()}
        if judgment.cell_votes
        else None
    )
    return View(
        stage=judgment.stage,
        turn=judgment.turn,
        phase=judgment.phase,
        cells=cells,
        borders=frozenset(borders),
        units=tuple(units),
        mark=mark,
        frames=judgment.frames,
        cell_votes=votes,
    )


class MapGeometry(Protocol):
    def judge(self, views: Sequence[View]) -> GeometryResult:
        """Group the views by geometry and shared mark, and report any border conflicts.

        Within one call, every input view carrying 'mark' is treated as marking the same
        world cell. Returned groups are ordered largest first. Conflicts describe pairs
        of groups whose strong mark or shape alignment is blocked by border evidence.
        """
        ...

    def locate(
        self, judgment: MapJudgment, view: View, marked: WorldCell | None
    ) -> WorldCell | None:
        """Return the world cell of the screen cell (0, 0) of the view on a finished map.

        'marked' is the world cell of the tap mark of the view, or None when it is not known.
        Return None when the evidence does not give exactly one place. Do not guess: the
        survey stores the terrain of a cell by its place.
        """
        ...
