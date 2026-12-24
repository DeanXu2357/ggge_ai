"""The room of the camera, counted from the screen places of the cells in a map reading."""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

from ggge_ai_2.belief.contract import CellPlace, Edge, MapReading, ViewCell

# The camera stops when a border of the map reaches the middle line of the screen, at each zoom
# and on each side (data/experiments/border-stop-20261223: within 0.05 cells). A border this
# close to a whole cell from the middle line gives the camera that whole cell.
STOP_SLACK = 0.1


@dataclass(frozen=True)
class ScreenCameraRoom:
    screen: tuple[int, int]

    def __call__(self, latest: MapReading, /) -> dict[Edge, int]:
        """Return the whole cells that the camera can still move toward each border that
        'latest' shows."""
        if not latest.borders or not latest.places:
            return {}
        column, row = _view_point(latest.places, (self.screen[0] / 2, self.screen[1] / 2))
        columns = [cell[0] for cell in latest.places]
        rows = [cell[1] for cell in latest.places]
        # A border bounds the cells of the reading. The line of a right or bottom border is one
        # cell after its last cell.
        # Warning: the HUD can hide all the cells next to a border. Then the room is one cell
        # too small.
        distances = {
            Edge.LEFT: column - min(columns),
            Edge.RIGHT: max(columns) + 1 - column,
            Edge.TOP: row - min(rows),
            Edge.BOTTOM: max(rows) + 1 - row,
        }
        return {edge: max(0, math.floor(distances[edge] + STOP_SLACK)) for edge in latest.borders}


def _view_point(
    places: Mapping[ViewCell, CellPlace], point: tuple[float, float]
) -> tuple[float, float]:
    """Return the view coordinates of a screen point, from the cell place nearest to it."""
    x, y = point
    cell, place = min(places.items(), key=lambda item: math.dist(item[1].center, point))
    top_left, top_right, bottom_right, bottom_left = place.corners
    top = (top_left[1] + top_right[1]) / 2
    bottom = (bottom_left[1] + bottom_right[1]) / 2
    down = (y - top) / (bottom - top)
    left = top_left[0] + (bottom_left[0] - top_left[0]) * down
    right = top_right[0] + (bottom_right[0] - top_right[0]) * down
    return cell[0] + (x - left) / (right - left), cell[1] + down
