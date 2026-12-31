from __future__ import annotations

from dataclasses import dataclass

from ggge_ai_2.cells import ScreenCell
from ggge_ai_2.mapparser.border import Border
from ggge_ai_2.mapparser.contract import Rect
from ggge_ai_2.mapparser.lattice import Lattice, LatticeCell

# The HUD rectangles are a few pixels larger than the panels. An overlap thinner than
# this share of the cell is the margin of a rectangle, not a panel over the cell.
HUD_SLACK = 0.1


@dataclass(frozen=True)
class Region:
    lattice_cells: frozenset[LatticeCell]
    # The lattice cell of the screen cell (0, 0).
    origin: LatticeCell
    # The squares of the grid that the frame shows whole, also beyond a border of the map.
    # 'covered_cells' are under the HUD of this frame. 'max_covered_cells' also has the squares
    # that the HUD covers in other frames at the same camera place.
    covered_cells: frozenset[LatticeCell]
    max_covered_cells: frozenset[LatticeCell]

    def to_screen(self, cell: LatticeCell) -> ScreenCell:
        return ScreenCell((cell[0] - self.origin[0], cell[1] - self.origin[1]))

    def to_lattice(self, cell: ScreenCell) -> LatticeCell:
        return cell[0] + self.origin[0], cell[1] + self.origin[1]

    def holds(self, lattice_cell: LatticeCell) -> bool:
        return lattice_cell in self.lattice_cells


def read_region(
    lattice: Lattice, rects: tuple[Rect, ...], border: Border, may_cover: tuple[Rect, ...] = ()
) -> Region:
    whole = frozenset(cell for cell in lattice.cells() if _in_frame(lattice, cell))
    covered = frozenset(cell for cell in whole if under_hud(lattice, cell, rects))
    most = covered | {cell for cell in whole if under_hud(lattice, cell, may_cover)}
    cells = frozenset(cell for cell in whole - covered if border.contains(cell))
    # The HUD stays still on the screen and the map does not. So only the screen sets the origin:
    # then a camera move changes the place of the origin on the map and not the numbers of the
    # HUD.
    origin = min(column for column, _ in whole), min(row for _, row in whole)
    return Region(cells, origin, covered, most)


def _corners(lattice: Lattice, cell: LatticeCell) -> list[tuple[float, float]]:
    column, row = cell
    return [lattice.project(column + dx, row + dy) for dx in (0, 1) for dy in (0, 1)]


def _in_frame(lattice: Lattice, cell: LatticeCell) -> bool:
    return all(
        0 <= x <= lattice.width and 0 <= y <= lattice.height for x, y in _corners(lattice, cell)
    )


def under_hud(lattice: Lattice, cell: LatticeCell, rects: tuple[Rect, ...]) -> bool:
    corners = _corners(lattice, cell)
    left, right = min(x for x, _ in corners), max(x for x, _ in corners)
    top, bottom = min(y for _, y in corners), max(y for _, y in corners)
    inset_x, inset_y = (right - left) * HUD_SLACK, (bottom - top) * HUD_SLACK
    left, right, top, bottom = left + inset_x, right - inset_x, top + inset_y, bottom - inset_y
    return any(
        left < rect_right and rect_left < right and top < rect_bottom and rect_top < bottom
        for rect_left, rect_top, rect_right, rect_bottom in rects
    )
