from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

import numpy as np

from ggge_ai_2.stream.contract import Frame

# A rectangle is (left, top, right, bottom) in frame pixels. Right and bottom are excluded.
Rect = tuple[int, int, int, int]
ScreenPoint = tuple[int, int]
# A cell is (column, row) of a map cell that the frame shows whole, that no occluded
# rectangle covers and that is outside the area of the enemy panel, also in a frame without
# the panel. (0, 0) is the top-left corner of the box around these cells.
ViewCell = tuple[int, int]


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
    # The anchor is the cell of the footprint with the least column and the least row,
    # as 'pos' in the battle engine. A unit cut by the frame edge can have its anchor
    # outside the frame.
    pos: ViewCell
    size: tuple[int, int]
    # None when the scope does not ask for the chevrons, or the frame does not show the
    # place of the chevron above the unit.
    controllable: bool | None
    selected: bool
    enemy_selected: bool
    # True when a cell of the footprint is not a readable cell: an occluded rectangle, the area
    # of the enemy panel or the frame edge cuts the unit. Its readable cells are occupied, but
    # the unit is not whole in the readable cells.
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


# The white mask of a name, cut to the box around its white pixels. Two crops of one name
# differ in some pixels, so compare two templates by their similarity. Equality is identity.
@dataclass(frozen=True, eq=False)
class NameTemplate:
    mask: np.ndarray


@dataclass(frozen=True)
class MechPanel:
    icon: PanelIcon | None
    # The name as the panel shows it, cut with '…' when it is long.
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


# The mark that a tap on an empty cell leaves: a fill on the cell and a terrain box above it.
@dataclass(frozen=True)
class TapMarkReading:
    cell: ViewCell
    # The icons of the terrain box from left to right. None when the HUD or the frame edge
    # cuts the box.
    terrain: tuple[Terrain, ...] | None


@dataclass(frozen=True)
class CellPlace:
    center: ScreenPoint
    # Top left, top right, bottom right, bottom left. The camera tilts down, so a cell is a
    # trapezoid on the screen.
    corners: tuple[ScreenPoint, ScreenPoint, ScreenPoint, ScreenPoint]


# What the camera shows in one frame, in cells. The distances are to the edges of the screen, not
# to the borders of the map.
@dataclass(frozen=True)
class CameraView:
    # The middle of the screen in view cells. The cell (x, y) is from x to x + 1 and from y to
    # y + 1.
    centre: tuple[float, float]
    # The longest distance from the centre to a screen edge, on x and on y. The camera tilts
    # down, so the frame shows fewer cells than this at its bottom.
    extent: tuple[float, float]


@dataclass(frozen=True)
class MapReading:
    cells: Mapping[ViewCell, CellReading]
    borders: frozenset[Edge]
    units: tuple[UnitReading, ...]
    markers: Mapping[ViewCell, frozenset[Marker]]
    # The place on the screen of each readable cell in this frame.
    places: Mapping[ViewCell, CellPlace]
    # The panel of the selected unit at the top right.
    panel: UnitPanel | None
    # The panel of the selected enemy at the top left.
    enemy_panel: UnitPanel | None
    camera: CameraView
    # None also when the marked cell is not a readable cell.
    tap_mark: TapMarkReading | None = None
    # The squares of the grid that the frame shows whole, also beyond a border of the map.
    # 'covered_cells' are under the HUD or the text line of this frame. What they hold is not
    # known. 'max_covered_cells' also has the squares that the enemy panel, a longer text or
    # the buttons can cover at the same camera place. This frame can show those squares. A
    # number is negative when the square is left of or above all readable cells.
    covered_cells: frozenset[ViewCell] = frozenset()
    max_covered_cells: frozenset[ViewCell] = frozenset()


@dataclass(frozen=True)
class MapScope:
    occluded: tuple[Rect, ...]
    chevrons: bool


class MapParser(Protocol):
    def parse(self, frame: Frame, scope: MapScope) -> MapReading | None:
        """Return None when the frame has no readable grid."""
        ...
