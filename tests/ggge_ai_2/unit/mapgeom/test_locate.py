from __future__ import annotations

from ggge_ai_2.cells import ScreenCell, WorldCell
from ggge_ai_2.mapgeom.contract import (
    Axis,
    CellContent,
    CellSeen,
    MapJudgment,
    Side,
    TapMark,
    View,
)
from ggge_ai_2.mapgeom.stitch import StitchMapGeometry

COLUMNS, ROWS = 12, 10
UNITS = frozenset({(2, 2), (5, 3), (9, 2), (4, 7)})
VIEW = (6, 5)


def finished(units: frozenset[tuple[int, int]] = UNITS) -> MapJudgment:
    return MapJudgment(
        stage=None,
        turn=None,
        phase=None,
        columns=Axis(COLUMNS, True, True),
        rows=Axis(ROWS, True, True),
        cells={
            WorldCell((x, y)): CellContent.OCCUPIED if (x, y) in units else CellContent.EMPTY
            for x in range(COLUMNS)
            for y in range(ROWS)
        },
        uncertain=frozenset(),
        unit_cells={},
        units={},
    )


def view(
    origin: WorldCell,
    borders: frozenset[Side] = frozenset(),
    units: frozenset[tuple[int, int]] = UNITS,
    mark: ScreenCell | None = None,
) -> View:
    """The view whose cell (0, 0) is the world cell 'origin'."""
    return View(
        stage=None,
        turn=None,
        phase=None,
        cells={
            ScreenCell((x, y)): CellSeen.OCCUPIED
            if (x + origin[0], y + origin[1]) in units
            else CellSeen.EMPTY
            for x in range(VIEW[0])
            for y in range(VIEW[1])
        },
        borders=borders,
        units=(),
        tap_mark=None if mark is None else TapMark(mark, 1),
    )


def locate(judgment: MapJudgment, seen: View, marked: WorldCell | None = None) -> WorldCell | None:
    return StitchMapGeometry().locate(judgment, seen, marked)


def test_the_units_of_the_view_give_its_place() -> None:
    assert locate(finished(), view(WorldCell((1, 1)))) == (1, 1)


def test_the_borders_on_both_axes_give_the_place_of_a_view_without_units() -> None:
    empty: frozenset[tuple[int, int]] = frozenset()
    corner = view(WorldCell((6, 5)), frozenset({Side.RIGHT, Side.BOTTOM}), empty)

    assert locate(finished(empty), corner) == (6, 5)


def test_a_mark_on_a_known_cell_gives_the_place_of_a_view_without_units() -> None:
    empty: frozenset[tuple[int, int]] = frozenset()

    assert locate(
        finished(empty),
        view(WorldCell((3, 2)), units=empty, mark=ScreenCell((4, 1))),
        WorldCell((7, 3)),
    ) == (3, 2)


def test_a_view_without_evidence_has_no_place() -> None:
    empty: frozenset[tuple[int, int]] = frozenset()

    assert locate(finished(empty), view(WorldCell((3, 2)), units=empty)) is None


def test_a_mark_without_its_known_cell_is_no_evidence() -> None:
    empty: frozenset[tuple[int, int]] = frozenset()

    assert (
        locate(finished(empty), view(WorldCell((3, 2)), units=empty, mark=ScreenCell((4, 1))))
        is None
    )


def test_a_mark_that_puts_the_view_outside_the_map_is_rejected() -> None:
    empty: frozenset[tuple[int, int]] = frozenset()

    assert (
        locate(
            finished(empty),
            view(WorldCell((3, 2)), units=empty, mark=ScreenCell((4, 1))),
            WorldCell((1, 1)),
        )
        is None
    )


def test_a_mark_that_contradicts_a_border_is_rejected() -> None:
    empty: frozenset[tuple[int, int]] = frozenset()
    left = view(WorldCell((3, 2)), frozenset({Side.LEFT}), empty, mark=ScreenCell((4, 1)))

    assert locate(finished(empty), left, WorldCell((7, 3))) is None


def test_units_that_fit_two_places_give_no_place() -> None:
    units = frozenset({(1, 2), (3, 2), (7, 2), (9, 2)})

    assert locate(finished(units), view(WorldCell((0, 0)), units=units)) is None


def test_a_view_without_cells_has_no_place() -> None:
    seen = View(None, None, None, {}, frozenset(), (), None)

    assert locate(finished(), seen) is None
