"""The covered cells are the ruled cells that the parser does not read."""

import pytest

from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser
from ggge_ai_2.stream.contract import Frame
from tests.ggge_ai_2.dataset import Case, cases, load_image
from tests.ggge_ai_2.unit.mapparser.readable_map import (
    TEXT_LINE_CELLS,
    numbered_as_labeled,
    readable,
)
from tests.ggge_ai_2.unit.mapparser.scope import scope_of

MAP_CASES = [case for case in cases() if case.map is not None]


@pytest.mark.parametrize("case", MAP_CASES, ids=[case.id for case in MAP_CASES])
def test_lists_the_ruled_cells_under_the_text(case: Case) -> None:
    parsed = OpenCvMapParser().parse(Frame(load_image(case), 0.0, 0), scope_of(case))
    reading = numbered_as_labeled(parsed)

    assert reading is not None
    assert TEXT_LINE_CELLS.get(case.id, frozenset()) <= reading.covered_cells
    assert reading.covered_cells <= reading.max_covered_cells
    assert reading.covered_cells.isdisjoint(readable(case).cells)
    assert reading.covered_cells.isdisjoint(reading.cells)
