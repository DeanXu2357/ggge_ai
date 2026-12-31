from __future__ import annotations

import pytest

from ggge_ai_2.agent.camera_room import camera_room
from ggge_ai_2.belief.contract import CameraView, CellReading, Edge, MapReading
from ggge_ai_2.cells import ScreenCell

# The column and the row of the grid at the middle of the screen.
MIDDLE = (8.95, 4.03)


def reading(columns: range, rows: range, borders: set[Edge]) -> MapReading:
    """A reading of the grid cells in 'columns' and 'rows'. The first of these cells is screen cell
    (0, 0)."""
    cells = {
        ScreenCell((x, y)): CellReading.EMPTY for x in range(len(columns)) for y in range(len(rows))
    }
    camera = CameraView((MIDDLE[0] - columns.start, MIDDLE[1] - rows.start), 19.2, 17.3, 8.9)
    return MapReading(cells, frozenset(borders), (), {}, {}, None, None, camera)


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
    assert camera_room(reading(columns, rows, borders)) == room
