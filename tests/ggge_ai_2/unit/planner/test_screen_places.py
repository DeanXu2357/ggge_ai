"""The places on the screen, from one frame alone. No test here has a map."""

from __future__ import annotations

from collections.abc import Collection

import pytest

from ggge_ai_2.belief.contract import CameraView, CellReading, Edge, MapReading
from ggge_ai_2.cells import ScreenCell
from ggge_ai_2.mapparser.camera import read_camera
from ggge_ai_2.planner.screen_places import (
    box_places,
    cell_for_mark,
    in_frame,
    mark_can_hide,
    mark_stays_visible,
    move_toward,
    moves_onto,
    unit_places,
)
from tests.ggge_ai_2.unit.mapparser.test_camera import lattice_with_middle, squares_in_frame

COLUMNS, ROWS = 9, 5


def frame(
    covered: Collection[tuple[int, int]] = (), can_cover: Collection[tuple[int, int]] = ()
) -> MapReading:
    """A screen of 9 by 5 squares. The HUD covers 'covered', and an opened panel also covers
    'can_cover'."""
    squares = frozenset(ScreenCell((x, y)) for x in range(COLUMNS) for y in range(ROWS))
    hud = frozenset(map(ScreenCell, covered))
    return MapReading(
        dict.fromkeys(squares - hud, CellReading.EMPTY),
        frozenset(),
        (),
        {},
        {},
        None,
        None,
        CameraView((COLUMNS / 2, ROWS / 2), COLUMNS, COLUMNS, ROWS),
        covered_cells=hud,
        max_covered_cells=hud | set(map(ScreenCell, can_cover)),
    )


@pytest.mark.parametrize("middle", [(8.95, 4.03), (9.5, 4.5), (10.2, 5.71)])
def test_the_camera_tells_which_squares_the_slanted_edges_of_the_screen_cut(
    middle: tuple[float, float],
) -> None:
    lattice = lattice_with_middle(*middle)
    left, top = (
        min(x for x, _ in squares_in_frame(lattice)),
        min(y for _, y in squares_in_frame(lattice)),
    )
    read = read_camera(lattice, (left, top))
    camera = CameraView(read.centre, read.top_columns, read.bottom_columns, read.rows)

    shown = {
        (x + left, y + top)
        for x in range(-3, 30)
        for y in range(-3, 20)
        if in_frame(camera, ScreenCell((x, y)))
    }

    assert shown == squares_in_frame(lattice)
    assert len(shown) < len({x for x, _ in shown}) * len({y for _, y in shown})


def test_a_box_needs_the_row_above_and_the_columns_beside_its_cell() -> None:
    assert box_places(frame()) == {(x, y) for x in range(1, COLUMNS - 1) for y in range(1, ROWS)}


def test_the_hud_hides_the_box_of_each_cell_around_it() -> None:
    hidden = box_places(frame()) - box_places(frame(covered=[(4, 2)]))

    assert hidden == {(3, 2), (4, 2), (5, 2), (3, 3), (4, 3), (5, 3)}


def test_a_unit_needs_one_free_cell_on_each_side() -> None:
    assert unit_places(frame(), (1, 1)) == {(x, y) for x in range(1, 8) for y in range(1, 4)}
    assert unit_places(frame(), (2, 2)) == {(x, y) for x in range(1, 7) for y in range(1, 3)}


def test_a_panel_that_a_tap_opens_takes_unit_places_and_no_box_places() -> None:
    panel = [(0, 0), (1, 0), (0, 1), (1, 1)]

    assert box_places(frame(can_cover=panel)) == box_places(frame())
    assert (2, 1) not in unit_places(frame(can_cover=panel), (1, 1))
    assert (3, 1) in unit_places(frame(can_cover=panel), (1, 1))


def test_a_move_brings_the_target_onto_a_place() -> None:
    places = [ScreenCell((4, 2)), ScreenCell((4, 4)), ScreenCell((7, 2))]

    # The target is on the place (7, 2) already.
    assert moves_onto(places, ScreenCell((7, 2)), {}) == [(3, 0), (3, -2)]
    assert moves_onto(places, ScreenCell((7, 2)), {Edge.TOP: 1}) == [(3, 0)]
    assert moves_onto(places, ScreenCell((7, 2)), {Edge.RIGHT: 2}) == []


def test_a_move_toward_a_far_target_goes_at_most_to_the_edge_of_the_screen() -> None:
    camera = frame().camera

    assert move_toward(camera, ScreenCell((20, 2))) == (4, 0)
    assert move_toward(camera, ScreenCell((5, -9))) == (1, -2)
    assert move_toward(camera, ScreenCell((4, 2))) is None


# The camera moves two cells left, or three when it goes too far. The mark on (x, 2) then shows on
# (x + 2, 2) or (x + 3, 2), and the HUD stays where it is.
@pytest.mark.parametrize(
    ("mark", "hud", "stays"),
    [
        ((1, 2), [], True),
        ((1, 2), [(3, 2)], False),
        ((1, 2), [(4, 2)], False),
        ((1, 2), [(5, 2)], True),
        ((5, 2), [], True),
        ((6, 2), [], False),
    ],
    ids=["free", "under_the_hud", "too_far_under_the_hud", "beside_the_hud", "edge", "off_screen"],
)
def test_a_mark_stays_visible_when_it_lands_on_a_free_square(
    mark: ScreenCell, hud: list[tuple[int, int]], stays: bool
) -> None:
    assert mark_stays_visible(frame(covered=hud), mark, (-2, 0)) is stays


def test_the_cell_for_a_mark_keeps_the_mark_visible_and_near_the_middle() -> None:
    assert cell_for_mark(frame(), (-2, 0)) == (1, 2)
    assert cell_for_mark(frame(covered=[(4, 2)]), (-2, 0)) in {(0, 2), (2, 2), (1, 1), (1, 3)}
    assert cell_for_mark(frame(), (-COLUMNS, 0)) is None


def test_a_mark_can_hide_when_the_hud_is_one_cell_from_where_it_lands() -> None:
    mark = ScreenCell((2, 2))

    assert not mark_can_hide(frame(), mark, (-2.0, 0.0))
    assert mark_can_hide(frame(can_cover=[(5, 3)]), mark, (-2.0, 0.0))
    assert not mark_can_hide(frame(can_cover=[(6, 3)]), mark, (-2.0, 0.0))
