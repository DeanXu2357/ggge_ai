from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np
import pytest

from ggge_ai_2.mapparser.border import read_border
from ggge_ai_2.mapparser.contract import MapScope, Rect, TapMarkReading, Terrain, ViewCell
from ggge_ai_2.mapparser.lattice import read_lattice
from ggge_ai_2.mapparser.opencv_parser import OpenCvMapParser, with_text_line
from ggge_ai_2.mapparser.region import read_region
from ggge_ai_2.mapparser.tap_mark import (
    ICON_CENTER_Y,
    ICON_PITCH,
    ICON_SIZE,
    box_hidden,
    find_tip,
    terrain_box,
)
from ggge_ai_2.mapparser.topview import top_view
from ggge_ai_2.stream.contract import Frame
from tests.ggge_ai_2.unit.mapparser.scope import scope_of
from tests.ggge_ai_2.dataset import Case, cases, load_image

PARSER = OpenCvMapParser()
RULED = [case for case in cases() if case.tap_mark_ruled]


def _ruled_cell(case: Case, image: np.ndarray, point: tuple[int, int]) -> ViewCell | None:
    lattice = read_lattice(image)
    assert lattice is not None
    rects = with_text_line(image, scope_of(case)).occluded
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


def test_the_hud_over_the_terrain_box_gives_no_terrain() -> None:
    case = next(case for case in RULED if case.id == "map20261112-20")
    image = load_image(case)
    lattice = read_lattice(image)
    assert lattice is not None and case.tap_mark is not None
    cell = lattice.cell_at(case.tap_mark.point)
    assert cell is not None
    # The HUD covers a part of the box that has no icon.
    x, y = (int(value) for value in lattice.project(cell[0] + 0.1, cell[1] - 0.9))
    scope = scope_of(case)
    covered = replace(scope, occluded=(*scope.occluded, (x, y, x + 30, y + 30)))

    reading = PARSER.parse(Frame(image, 0.0, 0), covered)

    assert reading is not None and reading.tap_mark is not None
    assert reading.tap_mark.terrain is None


FIXTURES = Path(__file__).resolve().parents[3] / "fixtures" / "decoded"
# The element boxes of the screen model on the frames of run 20261218-184100 and on the frames
# at other zooms.
OVERVIEW_HUD = (
    (150, 5, 800, 112),
    (150, 145, 442, 222),
    (150, 245, 442, 318),
    (160, 30, 600, 60),
    (168, 71, 327, 97),
    (195, 973, 1240, 1037),
    (1738, 17, 1897, 87),
    (1798, 963, 2170, 1037),
    (1933, 16, 2105, 89),
    (2140, 26, 2200, 86),
)

# The center of the cell that the frame 774340 marks: the cell is in the area of the enemy panel.
MARKED_IN_PANEL_AREA = (656, 176)


def _overview(seq: int | str) -> Frame:
    return _decoded(f"terrain_box_{seq}")


def _decoded(name: str) -> Frame:
    image = cv2.imread(str(FIXTURES / f"{name}.jpg"))
    assert image is not None
    return Frame(image, 0.0, 0)


# The two frames have top edges of 94 and 277 px. The ruled frames have 122 to 130 px.
@pytest.mark.parametrize(("zoom", "cell"), [("zoom_out", (0, 5)), ("zoom_in", (4, 1))])
def test_reads_the_terrain_box_at_another_zoom(zoom: str, cell: ViewCell) -> None:
    reading = PARSER.parse(_overview(zoom), MapScope(OVERVIEW_HUD, False))

    assert reading is not None
    assert reading.tap_mark == TapMarkReading(cell, (Terrain.SPACE,))


def test_a_box_just_under_a_hud_button_reads_its_terrain() -> None:
    # The cell above the mark touches the button '變更初期配置', but the box stays 4 px under it.
    reading = PARSER.parse(_overview(729294), MapScope(OVERVIEW_HUD, False))

    assert reading is not None
    assert reading.tap_mark == TapMarkReading((2, 3), (Terrain.SPACE,))
    assert (2, 3) not in reading.hidden_boxes


def test_reads_the_terrain_box_over_the_banner_of_the_victory_condition() -> None:
    # Run 20261224-041940, frame 424379: the yellow banner shows through the box.
    reading = PARSER.parse(_overview("banner"), MapScope(OVERVIEW_HUD, False))

    assert reading is not None
    assert reading.tap_mark == TapMarkReading((3, 0), (Terrain.SPACE,))


def test_a_mark_in_the_area_of_the_enemy_panel_gives_no_tap_mark() -> None:
    # The frame shows no enemy panel.
    reading = PARSER.parse(_overview(774340), MapScope(OVERVIEW_HUD, False))

    assert reading is not None
    assert MARKED_IN_PANEL_AREA not in {place.center for place in reading.places.values()}
    assert reading.tap_mark is None


# 'between_units' has the sprites of two units over the cell. 'flash' is the frame just after
# the tap, where the fill glows past the sides of the cell.
@pytest.mark.parametrize(("name", "cell"), [("between_units", (3, 4)), ("flash", (8, 2))])
def test_reads_a_mark_with_an_impure_fill(name: str, cell: ViewCell) -> None:
    reading = PARSER.parse(_decoded(f"tap_mark_{name}"), MapScope(OVERVIEW_HUD, False))

    assert reading is not None and reading.tap_mark is not None
    assert reading.tap_mark.cell == cell


def _under_text(name: str) -> tuple[np.ndarray, MapScope]:
    if name == "tap_mark_under_text":
        return _decoded(name).image, MapScope(OVERVIEW_HUD, False)
    case = next(case for case in RULED if case.id == name)
    return load_image(case), scope_of(case)


@pytest.mark.parametrize(
    ("name", "marked", "under_text"),
    [
        ("tap_mark_under_text", (9, 0), {(8, 0), (9, 0)}),
        ("map20261112-13", (8, 0), {(8, 0), (9, 0)}),
        ("map20261112-30", (7, 0), {(7, 0), (8, 0), (9, 0)}),
    ],
)
def test_the_text_line_hides_the_marked_cell(
    name: str, marked: ViewCell, under_text: set[ViewCell]
) -> None:
    image, scope = _under_text(name)
    lattice = read_lattice(image)
    assert lattice is not None
    border = read_border(top_view(image, lattice, scope.occluded))
    without_text = read_region(lattice, scope.occluded, border)
    with_text = read_region(lattice, with_text_line(image, scope).occluded, border)
    hidden = {
        without_text.to_view(cell)
        for cell in lattice.cells()
        if without_text.holds(cell) and not with_text.holds(cell)
    }

    reading = PARSER.parse(Frame(image, 0.0, 0), scope)

    assert hidden == under_text
    assert marked in hidden
    assert reading is not None
    assert hidden.isdisjoint(reading.cells)
    assert reading.tap_mark is None


def test_a_flash_without_the_triangle_gives_no_tap_mark() -> None:
    frame = _decoded("tap_mark_flash")
    lattice = read_lattice(frame.image)
    assert lattice is not None
    x, y = (int(value) for value in lattice.project(15.5, 3))
    frame.image[y - 50 : y - 25, x - 60 : x + 60] = 60

    reading = PARSER.parse(frame, MapScope(OVERVIEW_HUD, False))

    assert reading is not None
    assert reading.tap_mark is None


def test_the_hidden_boxes_are_the_cells_whose_box_the_rule_hides() -> None:
    frame, scope = _overview(774340), MapScope(OVERVIEW_HUD, False)
    rects = with_text_line(frame.image, scope).occluded

    reading = PARSER.parse(frame, scope)

    assert reading is not None
    expected = {
        cell
        for cell, place in reading.places.items()
        if box_hidden(terrain_box(*place.corners[:2]), rects, 2340, 1080)
    }
    assert reading.hidden_boxes == expected
    assert reading.hidden_boxes and set(reading.places) - reading.hidden_boxes


def test_the_terrain_box_of_a_128_px_top_edge_spans_96_to_4_px_above_its_middle() -> None:
    assert terrain_box((400, 500), (528, 500)) == (358, 404, 570, 496)


@pytest.mark.parametrize(
    ("top_left", "top_right", "box"),
    [
        ((400, 500), (464, 500), (379, 452, 485, 498)),
        ((400, 500), (656, 500), (316, 308, 740, 492)),
    ],
)
def test_the_terrain_box_scales_with_the_top_edge_of_the_cell(
    top_left: tuple[float, float], top_right: tuple[float, float], box: Rect
) -> None:
    assert terrain_box(top_left, top_right) == box


@pytest.mark.parametrize(
    ("box", "hidden"),
    [
        ((354, 322, 566, 414), False),
        ((354, 317, 566, 414), True),
        ((-1, 322, 211, 414), True),
        ((2130, 322, 2342, 414), True),
        ((354, -1, 566, 91), True),
        ((1700, 80, 1912, 172), True),
    ],
    ids=["clear", "under_a_button", "left_edge", "right_edge", "top_edge", "fixed_hud"],
)
def test_a_box_is_hidden_by_a_hud_rect_or_the_frame_edge(
    box: tuple[int, int, int, int], hidden: bool
) -> None:
    assert box_hidden(box, ((150, 245, 442, 318),), 2340, 1080) is hidden
