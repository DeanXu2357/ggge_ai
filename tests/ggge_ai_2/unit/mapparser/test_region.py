from __future__ import annotations

from ggge_ai_2.mapparser.border import Border
from ggge_ai_2.mapparser.contract import Rect
from ggge_ai_2.mapparser.lattice import Lattice
from ggge_ai_2.mapparser.region import read_region
from tests.ggge_ai_2.unit.mapparser.test_camera import HEIGHT, OPEN, WIDTH, lattice_with_middle

# The left column and the top row of the screen.
LEFT_AND_TOP: tuple[Rect, ...] = ((0, 0, 200, HEIGHT), (0, 0, WIDTH, 200))


def squares_in_frame(lattice: Lattice) -> set[tuple[int, int]]:
    def whole(column: int, row: int) -> bool:
        corners = [lattice.project(column + x, row + y) for x in (0, 1) for y in (0, 1)]
        return all(0 <= x <= WIDTH and 0 <= y <= HEIGHT for x, y in corners)

    return {(x, y) for x in range(-5, 30) for y in range(-5, 20) if whole(x, y)}


def first_whole_square(lattice: Lattice) -> tuple[int, int]:
    squares = squares_in_frame(lattice)
    return min(x for x, _ in squares), min(y for _, y in squares)


def test_the_view_cell_0_0_is_the_top_left_square_of_the_screen() -> None:
    lattice = lattice_with_middle(8.95, 4.03)

    assert read_region(lattice, (), OPEN).origin == first_whole_square(lattice)


def test_the_size_counts_the_columns_and_the_rows_that_the_screen_shows_whole() -> None:
    lattice = lattice_with_middle(8.95, 4.03)
    left, top = first_whole_square(lattice)
    squares = squares_in_frame(lattice)

    region = read_region(lattice, LEFT_AND_TOP, Border(5, None, 3, None))

    right, bottom = max(x for x, _ in squares), max(y for _, y in squares)
    assert region.size == (right + 1 - left, bottom + 1 - top)


def test_the_hud_also_covers_the_squares_that_the_screen_edge_cuts() -> None:
    lattice = lattice_with_middle(8.95, 4.03)

    region = read_region(lattice, ((0, 0, WIDTH, HEIGHT),), OPEN)

    assert squares_in_frame(lattice) < region.covered_cells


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
