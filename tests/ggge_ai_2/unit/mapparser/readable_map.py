"""The ruled map labels as the parser reads them.

The labels count the cells that the frame shows whole and that the HUD of the frame does not
cover. The parser also leaves out the cells under the text line over the map (#178). A unit
with a cell there is cut.
"""

from __future__ import annotations

from dataclasses import replace

from ggge_ai_2.mapparser.contract import ViewCell
from tests.ggge_ai_2.dataset import Case, MapLabel

Unit = tuple[ViewCell, tuple[int, int]]


def _rows(rows: dict[int, range | tuple[int, ...]]) -> frozenset[ViewCell]:
    return frozenset((column, row) for row, columns in rows.items() for column in columns)


# The ruled cells whose inset box meets the text line, for example '敵軍全滅'.
TEXT_LINE_CELLS: dict[str, frozenset[ViewCell]] = {
    "map20261026-28": _rows({0: (0, 1)}),
    "map20261026-51": _rows({0: (11, 12), 1: (11, 12)}),
    "map20261112-1": _rows({0: (8, 9)}),
    "map20261112-2": _rows({0: (8, 9)}),
    "map20261112-3": _rows({0: (8,)}),
    "map20261112-4": _rows({0: (8, 9)}),
    "rec20261014-639": _rows({0: (8, 9)}),
    "rec20261014-672": _rows({0: (5,)}),
}


def _footprint(unit: Unit) -> frozenset[ViewCell]:
    (column, row), (width, height) = unit
    return frozenset((column + dx, row + dy) for dx in range(width) for dy in range(height))


def readable(case: Case) -> MapLabel:
    label = case.map
    assert label is not None
    area = TEXT_LINE_CELLS.get(case.id, frozenset())
    cells = label.cells - area
    cut = frozenset(unit for unit in label.units if _footprint(unit) & area)
    moved = {pos for pos, _ in cut}
    return replace(
        label,
        cells=cells,
        units=label.units - cut,
        cropped=None
        if label.cropped is None
        else frozenset(unit for unit in label.cropped | cut if _footprint(unit) & cells),
        controllable=label.controllable - moved,
        occupied=label.occupied - area,
        selected=None if label.selected in moved else label.selected,
        enemy_selected=None if label.enemy_selected in moved else label.enemy_selected,
        markers={marker: marked - area for marker, marked in label.markers.items()},
    )
