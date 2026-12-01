from dataclasses import replace

import numpy as np
import pytest

from ggge_ai_2.mapparser.border import read_border
from ggge_ai_2.mapparser.contract import ViewCell
from ggge_ai_2.mapparser.lattice import read_lattice
from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser
from ggge_ai_2.mapparser.region import read_region
from ggge_ai_2.mapparser.tap_mark import ICON_CENTER_Y, ICON_PITCH, ICON_SIZE, find_tip
from ggge_ai_2.mapparser.topview import top_view
from ggge_ai_2.stream.contract import Frame
from tests.ggge_ai_2.unit.mapparser.scope import scope_of
from tests.ggge_ai_2.dataset import Case, cases, load_image

PARSER = OpenCvMapParser()
RULED = [case for case in cases() if case.tap_mark_ruled]


def _ruled_cell(case: Case, image: np.ndarray, point: tuple[int, int]) -> ViewCell | None:
    lattice = read_lattice(image)
    assert lattice is not None
    rects = scope_of(case).occluded
    region = read_region(lattice, rects, read_border(top_view(image, lattice, rects)))
    cell = lattice.cell_at(point)
    return region.to_view(cell) if cell is not None and region.holds(cell) else None


@pytest.mark.parametrize("case", RULED, ids=[case.id for case in RULED])
def test_reads_the_tap_mark_that_the_user_ruled(case: Case) -> None:
    image = load_image(case)
    reading = PARSER.parse(Frame(image, 0.0, 0), scope_of(case))
    label = case.tap_mark
    cell = None if label is None else _ruled_cell(case, image, label.point)

    assert reading is not None
    if cell is None:
        assert reading.tap_mark is None
        return
    assert reading.tap_mark is not None and label is not None
    assert reading.tap_mark.cell == cell
    terrain = reading.tap_mark.terrain
    assert (None if terrain is None else tuple(item.value for item in terrain)) == label.terrain


SEVERAL = [
    case
    for case in RULED
    if case.tap_mark is not None
    and case.tap_mark.terrain is not None
    and len(case.tap_mark.terrain) > 1
]


@pytest.mark.parametrize("side", [-1, 1], ids=["left", "right"])
@pytest.mark.parametrize("case", SEVERAL, ids=[case.id for case in SEVERAL])
def test_a_covered_outer_icon_gives_no_terrain_instead_of_a_part(case: Case, side: int) -> None:
    image = load_image(case).copy()
    lattice = read_lattice(image)
    assert lattice is not None and case.tap_mark is not None and case.tap_mark.terrain is not None
    rects = scope_of(case).occluded
    region = read_region(lattice, rects, read_border(top_view(image, lattice, rects)))
    tip = find_tip(image, lattice, region)
    assert tip is not None
    x = int(tip[0] + side * (len(case.tap_mark.terrain) - 1) / 2 * ICON_PITCH)
    y = int(tip[1] + ICON_CENTER_Y)
    width, height = ICON_SIZE
    image[max(0, y - height // 2) : y + height // 2, x - width // 2 : x + width // 2] = 60

    reading = PARSER.parse(Frame(image, 0.0, 0), scope_of(case))

    assert reading is not None and reading.tap_mark is not None
    assert reading.tap_mark.terrain is None


def test_the_hud_over_the_cell_above_the_mark_gives_no_terrain() -> None:
    case = next(case for case in RULED if case.id == "map20261112-20")
    image = load_image(case)
    lattice = read_lattice(image)
    assert lattice is not None and case.tap_mark is not None
    cell = lattice.cell_at(case.tap_mark.point)
    assert cell is not None
    # The HUD covers a part of the cell above that has no icon.
    x, y = (int(value) for value in lattice.project(cell[0] + 0.1, cell[1] - 0.9))
    scope = scope_of(case)
    covered = replace(scope, occluded=(*scope.occluded, (x, y, x + 30, y + 30)))

    reading = PARSER.parse(Frame(image, 0.0, 0), covered)

    assert reading is not None and reading.tap_mark is not None
    assert reading.tap_mark.terrain is None
