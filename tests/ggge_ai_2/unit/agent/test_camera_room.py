from __future__ import annotations

import pytest

from ggge_ai_2.agent.camera_room import ScreenCameraRoom
from ggge_ai_2.belief.contract import CellPlace, CellReading, Edge, MapReading
from ggge_ai_2.mapparser.lattice import Lattice

SCREEN = (2340, 1080)


def lattice_with_middle(column: float, row: float) -> Lattice:
    """A lattice with cells of about 128 by 125 pixels whose lattice point (column, row) is at the
    middle of the screen."""
    width, height, horizon = SCREEN[0], SCREEN[1], -2000.0
    depth = height / 2 - horizon
    column_step, row_step = 128 / depth, -125 / depth**2
    return Lattice(
        width,
        height,
        horizon,
        width / 2,
        1 / depth - row * row_step,
        row_step,
        -column * column_step,
        column_step,
    )


LATTICE = lattice_with_middle(8.95, 4.03)


def reading(columns: range, rows: range, borders: set[Edge]) -> MapReading:
    """A reading of the lattice cells in 'columns' and 'rows', with the screen places that the
    parser gives. The first of these cells is view cell (0, 0)."""
    places: dict[tuple[int, int], CellPlace] = {}
    for column in columns:
        for row in rows:
            corners = tuple(
                LATTICE.project(column + dx, row + dy)
                for dx, dy in ((0, 0), (1, 0), (1, 1), (0, 1))
            )
            top_left, top_right, bottom_right, bottom_left = (
                (round(x), round(y)) for x, y in corners
            )
            places[(column - columns.start, row - rows.start)] = CellPlace(
                LATTICE.center((column, row)), (top_left, top_right, bottom_right, bottom_left)
            )
    cells = dict.fromkeys(places, CellReading.EMPTY)
    return MapReading(cells, frozenset(borders), (), {}, places, None, None)


@pytest.mark.parametrize(
    ("columns", "rows", "borders", "room"),
    [
        (range(0, 18), range(0, 9), set[Edge](), {}),
        # The left edge of column 7 is 1.95 cells left of the middle line.
        (range(7, 18), range(0, 9), {Edge.LEFT}, {Edge.LEFT: 2}),
        # The right edge of column 8 is 0.05 cells right of the middle line.
        (range(0, 9), range(0, 9), {Edge.RIGHT}, {Edge.RIGHT: 0}),
        # The right edge of column 7 is past the middle line, so no cell holds the middle.
        (range(0, 8), range(0, 9), {Edge.RIGHT}, {Edge.RIGHT: 0}),
        (range(0, 18), range(4, 7), {Edge.TOP, Edge.BOTTOM}, {Edge.TOP: 0, Edge.BOTTOM: 3}),
    ],
    ids=["none", "left", "right_at_middle", "right_past_middle", "top_bottom"],
)
def test_the_room_counts_the_whole_cells_from_the_middle_line_to_each_visible_border(
    columns: range, rows: range, borders: set[Edge], room: dict[Edge, int]
) -> None:
    assert ScreenCameraRoom(SCREEN)(reading(columns, rows, borders)) == room
