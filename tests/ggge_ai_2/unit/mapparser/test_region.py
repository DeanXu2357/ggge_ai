from __future__ import annotations

from ggge_ai_2.mapparser.border import Border
from ggge_ai_2.mapparser.contract import Rect
from ggge_ai_2.mapparser.lattice import Lattice
from ggge_ai_2.mapparser.region import read_region
from tests.ggge_ai_2.unit.mapparser.test_camera import HEIGHT, WIDTH, lattice_with_middle

OPEN = Border(None, None, None, None)
# The left column and the top row of the screen.
LEFT_AND_TOP: tuple[Rect, ...] = ((0, 0, 200, HEIGHT), (0, 0, WIDTH, 200))


def first_whole_square(lattice: Lattice) -> tuple[int, int]:
    def whole(column: int, row: int) -> bool:
        corners = [lattice.project(column + x, row + y) for x in (0, 1) for y in (0, 1)]
        return all(0 <= x <= WIDTH and 0 <= y <= HEIGHT for x, y in corners)

    squares = [(x, y) for x in range(-5, 30) for y in range(-5, 20) if whole(x, y)]
    return min(x for x, _ in squares), min(y for _, y in squares)


def test_the_view_cell_0_0_is_the_top_left_square_of_the_screen() -> None:
    lattice = lattice_with_middle(8.95, 4.03)

    assert read_region(lattice, (), OPEN).origin == first_whole_square(lattice)


def test_the_hud_does_not_change_the_numbers_of_the_cells() -> None:
    lattice = lattice_with_middle(8.95, 4.03)

    free = read_region(lattice, (), OPEN)
    covered = read_region(lattice, LEFT_AND_TOP, OPEN)

    assert covered.lattice_cells < free.lattice_cells
    assert covered.origin == free.origin


def test_a_border_in_the_view_does_not_change_the_numbers_of_the_cells() -> None:
    lattice = lattice_with_middle(8.95, 4.03)

    free = read_region(lattice, (), OPEN)
    bounded = read_region(lattice, (), Border(5, None, 3, None))

    assert bounded.lattice_cells < free.lattice_cells
    assert bounded.origin == free.origin
