from __future__ import annotations

from ggge_ai_2.belief.contract import CameraView, CellPlace, CellReading, MapReading
from ggge_ai_2.agent.map_swipe import (
    CELL_PIXELS,
    MIN_SWIPE_PIXELS,
    SWIPE_AREA,
    SWIPE_CENTRE,
    camera_swipe,
    swipe_map,
)
from ggge_ai_2.cells import ScreenCell


def cell_place(cx: int, cy: int, size: int = CELL_PIXELS) -> CellPlace:
    half = size // 2
    corners = (
        (cx - half, cy - half),
        (cx + half, cy - half),
        (cx + half, cy + half),
        (cx - half, cy + half),
    )
    return CellPlace((cx, cy), corners)


def reading_with(
    empty: tuple[tuple[int, int], ...] = (),
    occupied: tuple[tuple[int, int], ...] = (),
) -> MapReading:
    cells: dict[ScreenCell, CellReading] = {}
    places: dict[ScreenCell, CellPlace] = {}
    for index, (cx, cy) in enumerate(empty):
        cells[ScreenCell((index, 0))] = CellReading.EMPTY
        places[ScreenCell((index, 0))] = cell_place(cx, cy)
    for index, (cx, cy) in enumerate(occupied):
        cells[ScreenCell((index, 1))] = CellReading.OCCUPIED
        places[ScreenCell((index, 1))] = cell_place(cx, cy)
    return MapReading(
        cells,
        frozenset(),
        (),
        {},
        places,
        None,
        None,
        CameraView((0.0, 0.0), 18.0, 18.0, 8.0),
    )


def test_upward_swipe_starts_lower_to_fit_full_drag() -> None:
    # A drag of -375 px does not fit from y=400 (clamped at 150), so the lower cell wins.
    reading = reading_with(empty=((1200, 400), (1200, 620)))

    swipe = swipe_map(reading, (0, -375))

    assert swipe is not None
    assert swipe.start == (1200, 620)
    assert swipe.end == (1200, 245)


def test_downward_swipe_starts_higher_to_fit_full_drag() -> None:
    reading = reading_with(empty=((1200, 220), (1200, 500)))

    swipe = swipe_map(reading, (0, 375))

    assert swipe is not None
    assert swipe.start == (1200, 220)
    assert swipe.end == (1200, 595)


def test_full_fit_starts_tie_break_by_midpoint_nearest_centre() -> None:
    # Both starts fit (0, -250) cleanly; y=575 has midpoint y=450 right on SWIPE_CENTRE.
    reading = reading_with(empty=((1170, 450), (1170, 575), (1170, 700)))

    swipe = swipe_map(reading, (0, -250))

    assert swipe is not None
    assert swipe.start == (1170, 575)
    assert swipe.end == (1170, 325)


def test_oversized_diagonal_swipe_scales_proportionally_to_keep_direction() -> None:
    # Vertical drag -750 exceeds SWIPE_AREA height (570 px), so both axes scale together.
    reading = reading_with(empty=((1400, 700),))

    swipe = swipe_map(reading, (-500, -750))

    assert swipe is not None
    dx = swipe.end[0] - swipe.start[0]
    dy = swipe.end[1] - swipe.start[1]
    assert swipe.end[1] == SWIPE_AREA.top
    assert abs(dx * (-750) - dy * (-500)) <= 750


def test_truncated_swipe_below_minimum_travel_returns_none() -> None:
    # Only empty cell sits 20 px from the top boundary, far below MIN_SWIPE_PIXELS.
    reading = reading_with(empty=((1170, SWIPE_AREA.top + 20),))

    assert MIN_SWIPE_PIXELS > 20
    assert swipe_map(reading, (0, -250)) is None


def test_zero_drag_returns_none() -> None:
    reading = reading_with(empty=(SWIPE_CENTRE,))

    assert swipe_map(reading, (0, 0)) is None


def test_no_empty_cell_in_safe_area_refuses_occupied_centre() -> None:
    reading = reading_with(occupied=(SWIPE_CENTRE,))

    assert swipe_map(reading, (0, -250)) is None


def test_empty_places_falls_back_to_centre_and_preserves_direction() -> None:
    reading = reading_with()

    swipe = swipe_map(reading, (-1000, -1000))

    assert swipe is not None
    assert swipe.start == SWIPE_CENTRE
    assert swipe.end[1] == SWIPE_AREA.top
    assert swipe.end[0] - swipe.start[0] == swipe.end[1] - swipe.start[1]


def test_a_camera_move_drags_the_map_the_other_way_by_whole_cells() -> None:
    # The camera moves one column right and one row up, so the finger moves left and down.
    reading = reading_with(empty=(SWIPE_CENTRE,))

    swipe = camera_swipe(reading, (1, -1))

    assert swipe is not None
    assert swipe.start == SWIPE_CENTRE
    assert (swipe.end[0] - swipe.start[0], swipe.end[1] - swipe.start[1]) == (
        -CELL_PIXELS,
        CELL_PIXELS,
    )
