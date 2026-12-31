"""The room of the camera, counted from the camera view and the borders of a map reading."""

from __future__ import annotations

import math

from ggge_ai_2.belief.contract import Edge, MapReading

# The camera stops when a border of the map reaches the middle line of the screen, at each zoom
# and on each side (data/experiments/border-stop-20261223: within 0.05 cells). A border this
# close to a whole cell from the middle line gives the camera that whole cell.
STOP_SLACK = 0.1


def camera_room(latest: MapReading, /) -> dict[Edge, int]:
    """Return the whole cells that the camera can still move toward each border that 'latest'
    shows."""
    if not latest.borders or not latest.cells:
        return {}
    column, row = latest.camera.centre
    columns = [cell[0] for cell in latest.cells]
    rows = [cell[1] for cell in latest.cells]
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
