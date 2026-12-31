from __future__ import annotations

import pytest

from ggge_ai_2.mapparser.camera import read_camera
from ggge_ai_2.mapparser.lattice import Lattice

WIDTH, HEIGHT, HORIZON = 2340, 1080, -2000.0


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


@pytest.mark.parametrize("origin", [(0, 0), (7, 2), (-3, -1)])
def test_the_centre_is_the_middle_of_the_screen_in_view_cells(origin: tuple[int, int]) -> None:
    camera = read_camera(lattice_with_middle(8.95, 4.03), origin)

    assert camera.centre == pytest.approx((8.95 - origin[0], 4.03 - origin[1]))


def test_the_extent_is_the_longest_distance_from_the_centre_to_the_screen_edges() -> None:
    lattice = lattice_with_middle(8.95, 4.03)

    extent = read_camera(lattice, (0, 0)).extent

    # The camera tilts down. So the top edge of the screen is the farthest and shows the most
    # columns.
    right_of_top, top = lattice.project(8.95 + extent[0], 4.03 - extent[1])
    assert (right_of_top, top) == pytest.approx((WIDTH, 0), abs=0.01)
    assert lattice.project(8.95, 4.03 + extent[1])[1] > HEIGHT


def test_the_extent_does_not_change_when_the_camera_moves() -> None:
    first = read_camera(lattice_with_middle(8.95, 4.03), (0, 0))
    second = read_camera(lattice_with_middle(2.4, 0.1), (0, 0))

    assert first.extent == pytest.approx(second.extent)
