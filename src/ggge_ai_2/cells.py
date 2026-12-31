"""The two coordinate systems of the cells: the screen and the world.

The types are not interchangeable: a type checker rejects a screen cell where a world cell must be.
"""

from __future__ import annotations

from typing import NewType

# A square of the grid as (column, row) on the screen. (0, 0) is the top left square that the
# screen shows whole, also when the HUD covers it or when it is beyond a border of the map.
# Warning: a screen cell is valid only in its own frame.
ScreenCell = NewType("ScreenCell", tuple[int, int])

# A cell of the map as (column, row). (0, 0) is the top left cell of the joined map.
# Warning: the origin moves when the joined map grows up or left, so a world cell is valid only in
# its own judgment.
WorldCell = NewType("WorldCell", tuple[int, int])

# A point on the map in cells. The world cell (x, y) covers the points from (x, y) to
# (x + 1, y + 1).
WorldPoint = NewType("WorldPoint", tuple[float, float])


# 'origin' is the world cell of the screen cell (0, 0) of the same frame. Only mapgeom finds it.
def to_world(origin: WorldCell, cell: ScreenCell) -> WorldCell:
    return WorldCell((origin[0] + cell[0], origin[1] + cell[1]))


def to_screen(origin: WorldCell, cell: WorldCell) -> ScreenCell:
    return ScreenCell((cell[0] - origin[0], cell[1] - origin[1]))


def to_world_point(origin: WorldCell, point: tuple[float, float]) -> WorldPoint:
    return WorldPoint((origin[0] + point[0], origin[1] + point[1]))
