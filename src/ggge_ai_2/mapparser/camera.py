from __future__ import annotations

from ggge_ai_2.mapparser.contract import CameraView
from ggge_ai_2.mapparser.lattice import Lattice, LatticeCell


def read_camera(lattice: Lattice, origin: LatticeCell) -> CameraView:
    """Return the camera of the frame. 'origin' is the lattice cell of the screen cell (0, 0)."""
    width, height = float(lattice.width), float(lattice.height)

    def columns(y: float) -> float:
        return lattice.column_coordinate(width, y) - lattice.column_coordinate(0.0, y)

    column = lattice.column_coordinate(width / 2, height / 2)
    row = lattice.row_coordinate(height / 2)
    return CameraView(
        centre=(column - origin[0], row - origin[1]),
        top_columns=columns(0.0),
        bottom_columns=columns(height),
        rows=lattice.row_coordinate(height) - lattice.row_coordinate(0.0),
    )
