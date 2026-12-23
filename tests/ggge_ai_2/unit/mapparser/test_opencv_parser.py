import pytest

from ggge_ai_2.interpreter.elements.unit_panel import LEFT_PANEL_BOX
from ggge_ai_2.mapparser.contract import CellPlace
from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser
from ggge_ai_2.mapparser.region import HUD_SLACK
from ggge_ai_2.stream.contract import Frame
from tests.ggge_ai_2.dataset import Case, cases, load_image
from tests.ggge_ai_2.unit.mapparser.scope import scope_of

PARSER = OpenCvMapParser()
# These overview frames show no grid lines: the second stage of the recording and run
# 20261024-183527.
GRID_OFF_IDS = frozenset(
    {"rec20261014-1585", "rec20261014-1645", "rec20261014-1691", "run20261024-183527-15"}
)
GRID_OFF_CASES = [case for case in cases() if case.id in GRID_OFF_IDS]
# This frame shows no enemy panel, and its unit at the view cell (7, 1) stands in the area of
# the panel.
NO_PANEL_ID = "rec20261014-639"


def _frame(case: Case) -> Frame:
    return Frame(load_image(case), 0.0, case.index)


@pytest.mark.parametrize("case", GRID_OFF_CASES, ids=[case.id for case in GRID_OFF_CASES])
def test_parse_reads_nothing_on_a_map_screen_without_grid(case: Case) -> None:
    assert PARSER.parse(_frame(case), scope_of(case)) is None


def _under_left_panel(place: CellPlace) -> bool:
    xs = [x for x, _ in place.corners]
    ys = [y for _, y in place.corners]
    inset_x = (max(xs) - min(xs)) * HUD_SLACK
    inset_y = (max(ys) - min(ys)) * HUD_SLACK
    left, top, right, bottom = LEFT_PANEL_BOX
    return (
        min(xs) + inset_x < right
        and left < max(xs) - inset_x
        and min(ys) + inset_y < bottom
        and top < max(ys) - inset_y
    )


def test_reads_no_cell_under_the_enemy_panel_area_in_a_frame_without_the_panel() -> None:
    case = next(case for case in cases() if case.id == NO_PANEL_ID)

    reading = PARSER.parse(_frame(case), scope_of(case))

    assert reading is not None and reading.enemy_panel is None
    assert [cell for cell, place in reading.places.items() if _under_left_panel(place)] == []


def test_reads_a_unit_in_the_enemy_panel_area_as_cropped() -> None:
    case = next(case for case in cases() if case.id == NO_PANEL_ID)

    reading = PARSER.parse(_frame(case), scope_of(case))

    assert reading is not None
    assert [unit.cropped for unit in reading.units if unit.pos == (7, 1)] == [True]
