from __future__ import annotations

from ggge_ai_2.mapparser.contract import CameraView
from ggge_ai_2.mapparser.lattice import Lattice
from ggge_ai_2.mapparser.region import Region


def read_camera(lattice: Lattice, region: Region) -> CameraView:
    x, y = lattice.width / 2, lattice.height / 2
    column, row = lattice.column_coordinate(x, y), lattice.row_coordinate(y)
    return CameraView(
        centre=(column - region.origin[0], row - region.origin[1]),
        extent=(region.size[0] / 2, region.size[1] / 2),
    )
