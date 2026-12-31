from __future__ import annotations

import pytest

from ggge_ai_2.belief.contract import CameraView
from ggge_ai_2.cells import ScreenCell, WorldCell
from ggge_ai_2.planner.world_camera import WorldCamera

# The screen shows 2.5 cells to each side of its middle and 1.5 cells above and below it.
CAMERA = WorldCamera(WorldCell((5, 3)), CameraView((3.0, 2.0), (2.5, 1.5)))


def test_a_screen_cell_and_its_world_cell_convert_both_ways() -> None:
    assert CAMERA.to_world(ScreenCell((2, 1))) == (7, 4)
    assert CAMERA.to_screen(WorldCell((7, 4))) == (2, 1)


def test_the_centre_is_the_middle_of_the_screen_in_the_world() -> None:
    assert CAMERA.centre == (8.0, 5.0)


def test_a_camera_move_takes_the_same_screen_cell_to_another_world_cell() -> None:
    moved = CAMERA.after((2, -1))

    assert moved.to_world(ScreenCell((2, 1))) == (9, 3)
    assert moved.centre == (10.0, 4.0)


# The screen ends at the world columns 5.5 and 10.5 and at the world rows 3.5 and 6.5.
@pytest.mark.parametrize(
    ("cell", "shown"),
    [((6, 4), True), ((9, 5), True), ((5, 4), False), ((10, 4), False), ((6, 3), False)],
)
def test_the_range_holds_each_whole_cell_between_the_screen_edges(
    cell: WorldCell, shown: bool
) -> None:
    assert CAMERA.in_range(cell) is shown
