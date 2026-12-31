from __future__ import annotations

from ggge_ai_2.mapparser.contract import CameraView
from ggge_ai_2.mapparser.lattice import Lattice, LatticeCell


def read_camera(lattice: Lattice, origin: LatticeCell) -> CameraView:
    """Return the camera of the frame. 'origin' is the lattice cell of the screen cell (0, 0)."""
    width, height = float(lattice.width), float(lattice.height)
    column = lattice.column_coordinate(width / 2, height / 2)
    row = lattice.row_coordinate(height / 2)
    columns = [lattice.column_coordinate(x, y) for x in (0.0, width) for y in (0.0, height)]
    rows = [lattice.row_coordinate(y) for y in (0.0, height)]
    return CameraView(
        centre=(column - origin[0], row - origin[1]),
        extent=(
            max(abs(edge - column) for edge in columns),
            max(abs(edge - row) for edge in rows),
        ),
    )
