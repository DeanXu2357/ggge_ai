from __future__ import annotations

import pytest

from ggge_ai_2.mapparser.border import Border
from ggge_ai_2.mapparser.camera import read_camera
from ggge_ai_2.mapparser.lattice import Lattice

WIDTH, HEIGHT, HORIZON = 2340, 1080, -2000.0
OPEN = Border(None, None, None, None)


def lattice_with_middle(column: float, row: float) -> Lattice:
    """A lattice with cells of about 128 by 125 pixels whose lattice point (column, row) is at the
    middle of the screen."""
    depth = HEIGHT / 2 - HORIZON
    column_step, row_step = 128 / depth, -125 / depth**2
    return Lattice(
        WIDTH,
        HEIGHT,
        HORIZON,
        WIDTH / 2,
        1 / depth - row * row_step,
        row_step,
        -column * column_step,
        column_step,
    )


def squares_in_frame(lattice: Lattice) -> set[tuple[int, int]]:
    def whole(column: int, row: int) -> bool:
        corners = [lattice.project(column + x, row + y) for x in (0, 1) for y in (0, 1)]
        return all(0 <= x <= WIDTH and 0 <= y <= HEIGHT for x, y in corners)

    return {(x, y) for x in range(-5, 30) for y in range(-5, 20) if whole(x, y)}


def test_the_centre_is_the_middle_of_the_screen_in_screen_cells() -> None:
    camera = read_camera(lattice_with_middle(8.95, 4.03), (-2, -1))

    assert camera.centre == pytest.approx((10.95, 5.03))


def test_the_columns_and_the_rows_reach_the_edges_of_the_screen() -> None:
    lattice = lattice_with_middle(8.95, 4.03)

    camera = read_camera(lattice, (0, 0))

    top, bottom = lattice.row_coordinate(0), lattice.row_coordinate(HEIGHT)
    assert camera.rows == pytest.approx(bottom - top)
    for row, columns in ((top, camera.top_columns), (bottom, camera.bottom_columns)):
        left, _ = lattice.project(8.95 - columns / 2, row)
        right, _ = lattice.project(8.95 + columns / 2, row)
        assert (left, right) == pytest.approx((0, WIDTH), abs=0.01)
