from __future__ import annotations

import pytest

from ggge_ai_2.mapparser.border import Border
from ggge_ai_2.mapparser.camera import read_camera
from ggge_ai_2.mapparser.lattice import Lattice
from ggge_ai_2.mapparser.region import read_region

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


def test_the_centre_is_the_middle_of_the_screen_in_screen_cells() -> None:
    lattice = lattice_with_middle(8.95, 4.03)
    region = read_region(lattice, (), OPEN)

    camera = read_camera(lattice, region)

    assert camera.centre == pytest.approx((8.95 - region.origin[0], 4.03 - region.origin[1]))


def test_the_extent_is_half_of_the_cells_that_the_screen_shows_whole() -> None:
    lattice = lattice_with_middle(8.95, 4.03)
    region = read_region(lattice, (), OPEN)

    assert read_camera(lattice, region).extent == (region.size[0] / 2, region.size[1] / 2)
