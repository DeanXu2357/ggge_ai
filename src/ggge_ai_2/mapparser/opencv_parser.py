from __future__ import annotations

from dataclasses import dataclass, replace

import numpy as np

from ggge_ai_2.mapparser.border import Border, read_border
from ggge_ai_2.mapparser.camera import read_camera
from ggge_ai_2.mapparser.contract import (
    CellPlace,
    CellReading,
    MapReading,
    MapScope,
    Marker,
    Rect,
    UnitReading,
)
from ggge_ai_2.mapparser.lattice import Lattice, LatticeCell, read_lattice
from ggge_ai_2.mapparser.markers import enemy_move_range, read_markers
from ggge_ai_2.mapparser.region import Region, read_region
from ggge_ai_2.mapparser.tap_mark import read_tap_mark
from ggge_ai_2.mapparser.text_line import LONGEST_LINE, read_text_line
from ggge_ai_2.mapparser.topview import TopView, top_view
from ggge_ai_2.mapparser.unit_panel import ENEMY, SELECTED, enemy_panel_area, read_panel
from ggge_ai_2.mapparser.units import read_units
from ggge_ai_2.stream.contract import Frame


# The three buttons at the top right of the frame.
TOP_RIGHT_BUTTONS: Rect = (1730, 10, 2215, 92)


@dataclass(frozen=True)
class OpenCvMapParser:
    def parse(self, frame: Frame, scope: MapScope) -> MapReading | None:
        scope = with_text_line(frame.image, scope)
        read = _read(frame.image, scope)
        if read is None:
            return None
        lattice, view, border, region = read
        units, cells = read_units(frame.image, lattice, scope.occluded, view, scope.chevrons)
        markers = read_markers(frame.image, view, sorted(region.lattice_cells))
        enemy = next((unit for unit in units if unit.enemy_selected), None)
        if enemy is not None:
            # The user ruled that the move range leaves out the cells that units occupy,
            # also the cell of the selected enemy.
            occupied = {cell for cell, value in cells.items() if value is CellReading.OCCUPIED}
            for cell in enemy_move_range(view, region.lattice_cells) - occupied:
                markers[cell] = markers[cell] | {Marker.ENEMY_MOVE_RANGE}
        return MapReading(
            cells={region.to_screen(cell): cells[cell] for cell in region.lattice_cells},
            borders=border.edges(),
            units=tuple(
                UnitReading(
                    region.to_screen(unit.pos),
                    unit.size,
                    unit.controllable,
                    unit.selected,
                    unit.enemy_selected,
                    cropped=not all(region.holds(cell) for cell in _footprint(unit.pos, unit.size)),
                )
                for unit in units
            ),
            markers={region.to_screen(cell): value for cell, value in markers.items()},
            places={region.to_screen(cell): _place(lattice, cell) for cell in region.lattice_cells},
            panel=read_panel(frame.image, SELECTED),
            enemy_panel=read_panel(frame.image, ENEMY),
            camera=read_camera(lattice, region.origin),
            tap_mark=read_tap_mark(
                frame.image,
                lattice,
                region,
                view,
                frozenset(cell for cell, value in cells.items() if value is CellReading.EMPTY),
                scope.occluded,
            ),
            covered_cells=frozenset(map(region.to_screen, region.covered_cells)),
            max_covered_cells=frozenset(map(region.to_screen, region.max_covered_cells)),
        )


def with_text_line(image: np.ndarray, scope: MapScope) -> MapScope:
    """Return the scope with the text line over the map as an occluded rectangle."""
    line = read_text_line(image, scope.occluded)
    return scope if line is None else replace(scope, occluded=(*scope.occluded, line))


def _read(image: np.ndarray, scope: MapScope) -> tuple[Lattice, TopView, Border, Region] | None:
    lattice = read_lattice(image)
    if lattice is None:
        return None
    view = top_view(image, lattice, scope.occluded)
    border = read_border(view)
    height, width = image.shape[:2]
    # A tap that locks an enemy opens the enemy panel, and the panel can cover the locked
    # enemy. The ally panel at the top right is not here: a tap on an ally centers the camera
    # on the ally, far below the panel.
    may_cover = (enemy_panel_area(width, height), LONGEST_LINE, TOP_RIGHT_BUTTONS)
    return lattice, view, border, read_region(lattice, scope.occluded, border, may_cover)


def _place(lattice: Lattice, cell: LatticeCell) -> CellPlace:
    column, row = cell
    corners = [
        lattice.project(column + dx, row + dy) for dx, dy in ((0, 0), (1, 0), (1, 1), (0, 1))
    ]
    top_left, top_right, bottom_right, bottom_left = ((round(x), round(y)) for x, y in corners)
    return CellPlace(lattice.center(cell), (top_left, top_right, bottom_right, bottom_left))


def _footprint(pos: LatticeCell, size: tuple[int, int]) -> list[LatticeCell]:
    return [(pos[0] + dx, pos[1] + dy) for dx in range(size[0]) for dy in range(size[1])]
