from __future__ import annotations

import time
from collections.abc import Iterable, Mapping, Sequence

import numpy as np

from ggge_ai_2.cells import ScreenCell, WorldCell
from ggge_ai_2.mapgeom.contract import (
    CellContent,
    CellSeen,
    MapJudgment,
    MapUnit,
    NameMask,
    Side,
    UnitBrief,
    UnitRole,
    View,
    ViewMark,
    ViewUnit,
    as_view,
)
from ggge_ai_2.mapgeom.stitch import StitchMapGeometry

BIG = (
    ".#.#..#.#.##..#.....",
    ".#..##..#....###....",
    "...........#..#.#...",
    "..........#.......#.",
    "###.#...#..........#",
    "#.....#........#....",
    "..#.####.####.#..#..",
    ".#....##...##..#.#..",
    "....#..............#",
    "#...........##......",
)

SPARSE = (
    "....................",
    "..#.................",
    "..........#.........",
    "....................",
    ".................#..",
    "....................",
)

DIAGONAL = (
    "..............",
    "..#...........",
    "..............",
    ".....#........",
    "..............",
    "........#.....",
    "..............",
    "..............",
)

EVEN_ROW = (
    "..#.....#.....#....",
    "...................",
)


def occupancy(rows: Sequence[str]) -> dict[WorldCell, CellContent]:
    return {
        WorldCell((x, y)): CellContent.OCCUPIED if mark == "#" else CellContent.EMPTY
        for y, row in enumerate(rows)
        for x, mark in enumerate(row)
    }


def cut(
    rows: Sequence[str],
    left: int,
    top: int,
    width: int,
    height: int,
    *,
    unreadable: Iterable[ScreenCell] = (),
    flipped: Iterable[ScreenCell] = (),
    units: tuple[ViewUnit, ...] = (),
    mark: ViewMark | None = None,
    frames: frozenset[int] = frozenset(),
    borders: frozenset[Side] | None = None,
) -> View:
    hidden, swapped = set(unreadable), set(flipped)
    cells: dict[ScreenCell, CellSeen] = {}
    for y in range(height):
        for x in range(width):
            occupied = (rows[top + y][left + x] == "#") != ((x, y) in swapped)
            if (x, y) in hidden:
                cells[ScreenCell((x, y))] = CellSeen.UNREADABLE
            else:
                cells[ScreenCell((x, y))] = CellSeen.OCCUPIED if occupied else CellSeen.EMPTY
    if borders is None:
        borders = frozenset(
            side
            for side, seen in (
                (Side.LEFT, left == 0),
                (Side.TOP, top == 0),
                (Side.RIGHT, left + width == len(rows[0])),
                (Side.BOTTOM, top + height == len(rows)),
            )
            if seen
        )
    return View(None, None, None, cells, borders, units, mark=mark, frames=frames)


def brief(seed: int) -> UnitBrief:
    rng = np.random.default_rng(seed)
    mech = (rng.random((20, 60)) < 0.4).astype(np.uint8) * 255
    pilot = (rng.random((20, 60)) < 0.4).astype(np.uint8) * 255
    return UnitBrief(
        UnitRole.ATTACK, NameMask(mech), 1200, 150, UnitRole.SUPPORT, NameMask(pilot), 10, 20, None
    )


def quadrants() -> list[View]:
    return [cut(BIG, left, top, 12, 6) for left, top in ((0, 0), (8, 0), (0, 4), (8, 4))]


def judge(views: Sequence[View]) -> MapJudgment | None:
    result = StitchMapGeometry().judge(views)
    return result.groups[0].judgment if result.groups else None


def origins(views: Sequence[View]) -> Mapping[int, WorldCell]:
    result = StitchMapGeometry().judge(views)
    return result.groups[0].origins if result.groups else {}


def shown(views: Sequence[View]) -> frozenset[WorldCell] | None:
    """Return the world cells of the last view in the main group, or None when unplaced."""
    origin = origins(views).get(len(views) - 1)
    if origin is None:
        return None
    return frozenset(WorldCell((x + origin[0], y + origin[1])) for x, y in views[-1].cells)


def test_one_view_is_the_judgment():
    judgment = judge([cut(BIG, 0, 0, 12, 6)])

    assert judgment is not None
    assert judgment.cells == {
        cell: content for cell, content in occupancy(BIG).items() if cell[0] < 12 and cell[1] < 6
    }
    assert (judgment.columns.size(), judgment.rows.size()) == (None, None)
    assert judgment.columns.start_closed and judgment.rows.start_closed


def test_shape_joins_four_corners_into_the_whole_map():
    result = StitchMapGeometry().judge(quadrants())

    assert result.unified
    assert result.complete
    judgment = result.groups[0].judgment
    assert judgment.cells == occupancy(BIG)
    assert judgment.uncertain == frozenset()
    assert (judgment.columns.size(), judgment.rows.size()) == (20, 10)
    assert shown(quadrants()) == frozenset((x, y) for x in range(8, 20) for y in range(4, 10))


def test_shape_joins_views_in_any_order():
    views = quadrants()
    judgment = judge([views[3], views[0], views[2], views[1]])

    assert judgment is not None
    assert judgment.cells == occupancy(BIG)


def test_shape_cannot_join_sparse_views():
    views = [cut(SPARSE, 0, 0, 12, 6), cut(SPARSE, 8, 0, 12, 6)]

    result = StitchMapGeometry().judge(views)

    assert len(result.groups) == 2
    assert not result.has_conflict
    assert not result.unified
    assert result.groups[0].judgment.columns.length == 12
    assert shown(views) is None


def test_the_shape_with_the_most_matching_units_joins_an_evenly_spaced_pattern():
    view = cut(DIAGONAL, 1, 1, 12, 6)

    judgment = judge([view, view])

    assert judgment is not None
    assert shown([view, view]) == frozenset((x, y) for x in range(12) for y in range(6))


def test_two_shapes_with_the_same_evidence_do_not_join():
    views = [cut(EVEN_ROW, 1, 0, 17, 2), cut(EVEN_ROW, 2, 0, 7, 2)]

    judgment = judge(views)

    assert judgment is not None
    assert shown(views) is None


def test_borders_on_both_axes_join_sparse_views():
    views = [cut(SPARSE, 0, 0, 12, 6), cut(SPARSE, 0, 0, 9, 6)]

    judgment = judge(views)

    assert judgment is not None
    assert shown(views) == frozenset((x, y) for x in range(9) for y in range(6))


def test_a_border_on_one_axis_breaks_a_tie_of_two_shapes():
    rows = ("." * 19, *EVEN_ROW, "." * 19)
    views = [cut(rows, 0, 1, 17, 2), cut(rows, 0, 1, 9, 2)]

    judgment = judge(views)

    assert judgment is not None
    assert shown(views) == frozenset((x, y) for x in range(9) for y in range(2))


def test_units_with_the_same_brief_do_not_join_sparse_views():
    same = brief(1)
    views = [
        cut(SPARSE, 0, 0, 12, 6, units=(ViewUnit(ScreenCell((10, 2)), (1, 1), None, True, same),)),
        cut(SPARSE, 8, 0, 12, 6, units=(ViewUnit(ScreenCell((2, 2)), (1, 1), None, True, same),)),
    ]

    judgment = judge(views)

    assert judgment is not None
    assert shown(views) is None


def test_shared_mark_joins_sparse_views_and_marks_empty():
    views = [
        cut(SPARSE, 0, 0, 12, 6, mark=ViewMark(ScreenCell((9, 4)), True)),
        cut(SPARSE, 8, 0, 12, 6, mark=ViewMark(ScreenCell((1, 4)), True)),
    ]

    result = StitchMapGeometry().judge(views)

    assert result.unified
    assert result.groups[0].judgment.cells == occupancy(SPARSE)


def test_non_empty_mark_joins_without_overriding_occupancy():
    assert BIG[0][10] == "#"
    views = [
        cut(BIG, 0, 0, 12, 6, mark=ViewMark(ScreenCell((10, 0)), False)),
        cut(BIG, 8, 0, 12, 6, mark=ViewMark(ScreenCell((2, 0)), False)),
    ]

    result = StitchMapGeometry().judge(views)

    assert result.unified
    assert result.groups[0].judgment.cells[WorldCell((10, 0))] is CellContent.OCCUPIED


def test_an_unjoined_last_view_keeps_the_earlier_result():
    empty = ("." * 20,) * 10
    views = [*quadrants(), cut(empty, 4, 2, 12, 6)]

    result = StitchMapGeometry().judge(views)

    assert len(result.groups) == 2
    assert result.groups[0].judgment.cells == occupancy(BIG)
    assert shown(views) is None


def test_two_against_one_settles_a_cell():
    views = [*quadrants(), cut(BIG, 0, 0, 12, 6, flipped=[ScreenCell((5, 5))])]

    judgment = judge(views)

    assert judgment is not None
    assert judgment.cells == occupancy(BIG)


def test_one_against_one_leaves_a_cell_uncertain():
    views = [cut(BIG, 0, 0, 12, 6), cut(BIG, 0, 0, 12, 6, flipped=[ScreenCell((5, 5))])]

    judgment = judge(views)

    assert judgment is not None
    assert (5, 5) in judgment.uncertain
    assert (5, 5) not in judgment.cells


def test_an_unreadable_cell_stays_uncertain_until_another_view_reads_it():
    hud = [ScreenCell((x, 5)) for x in range(4)]
    alone = judge([cut(BIG, 0, 0, 12, 6, unreadable=hud)])
    joined = judge([cut(BIG, 0, 0, 12, 6, unreadable=hud), cut(BIG, 0, 4, 12, 6)])

    assert alone is not None and joined is not None
    assert set(hud) <= alone.uncertain
    assert joined.cells == {
        cell: content for cell, content in occupancy(BIG).items() if cell[0] < 12
    }


def test_stationary_bad_frames_at_one_shift_count_as_one_vote():
    bad_left = cut(BIG, 0, 0, 12, 6, flipped=[ScreenCell((5, 5))])
    right = cut(BIG, 4, 0, 12, 6)
    down = cut(BIG, 0, 2, 12, 6)

    judgment = judge([*[bad_left] * 10, right, down])

    assert judgment is not None
    assert judgment.cells[WorldCell((5, 5))] is occupancy(BIG)[WorldCell((5, 5))]


def test_stationary_tie_at_one_shift_abstains_without_blocking_other_shifts():
    good_left = cut(BIG, 0, 0, 12, 6)
    bad_left = cut(BIG, 0, 0, 12, 6, flipped=[ScreenCell((5, 5))])
    right = cut(BIG, 4, 0, 12, 6)

    alone = judge([good_left, bad_left])
    with_right = judge([good_left, bad_left, right])

    assert alone is not None and with_right is not None
    assert (5, 5) in alone.uncertain
    assert with_right.cells[WorldCell((5, 5))] is occupancy(BIG)[WorldCell((5, 5))]


def test_stationary_conflict_below_threshold_stays_uncertain():
    good_left = cut(BIG, 0, 0, 12, 6)
    bad_left = cut(BIG, 0, 0, 12, 6, flipped=[ScreenCell((5, 5))])

    judgment = judge([good_left, good_left, good_left, bad_left, bad_left])

    assert judgment is not None
    assert (5, 5) in judgment.uncertain
    assert (5, 5) not in judgment.cells


def test_a_tap_mark_shows_an_empty_cell_that_other_views_read_as_occupied():
    assert BIG[0][10] == "#"
    marked = cut(BIG, 0, 0, 12, 6, mark=ViewMark(ScreenCell((10, 0)), True))

    judgment = judge([*quadrants(), marked])

    assert judgment is not None
    assert judgment.cells[WorldCell((10, 0))] is CellContent.EMPTY


def test_a_tap_mark_on_a_cell_out_of_the_view_adds_no_cell_to_the_map():
    marked = cut(BIG, 0, 0, 12, 6, mark=ViewMark(ScreenCell((-3, 0)), True))

    judgment = judge([marked])

    assert judgment is not None
    assert all(
        0 <= x < judgment.columns.length and 0 <= y < judgment.rows.length
        for x, y in judgment.cells
    )


def test_a_unit_with_its_panel_keeps_its_cell_occupied_when_a_view_on_its_edge_misses_it():
    assert BIG[1][9] == "."
    seen = [
        cut(BIG, 0, 0, 12, 6, flipped=[ScreenCell((9, 1))]),
        cut(BIG, 4, 0, 12, 6, flipped=[ScreenCell((5, 1))]),
    ]
    missed = [cut(BIG, 8, 0, 12, 6), cut(BIG, 0, 1, 12, 6)]
    unit = ViewUnit(ScreenCell((9, 1)), (1, 1), False, True, brief(2))
    tapped = cut(BIG, 0, 0, 12, 6, flipped=[ScreenCell((9, 1))], units=(unit,))

    tied = judge([*seen, *missed])
    judgment = judge([*seen, *missed, tapped])

    assert tied is not None and (9, 1) in tied.uncertain
    assert judgment is not None
    assert judgment.cells[WorldCell((9, 1))] is CellContent.OCCUPIED
    assert (9, 1) in judgment.unit_cells


def chevron(pos: ScreenCell, controllable: bool | None = True) -> ViewUnit:
    return ViewUnit(pos, (1, 1), controllable, None, None)


def enemy_lock(pos: ScreenCell, seen: UnitBrief) -> ViewUnit:
    return ViewUnit(pos, (1, 1), False, True, seen)


def command_menu(pos: ScreenCell, seen: UnitBrief) -> ViewUnit:
    return ViewUnit(pos, (1, 1), True, False, seen)


def test_a_unit_that_two_camera_places_see_as_an_empty_inner_cell_is_dropped():
    assert BIG[3][9] == "."
    ghost = cut(
        BIG, 4, 2, 12, 6, flipped=[ScreenCell((5, 1))], units=(chevron(ScreenCell((5, 1))),)
    )

    judgment = judge([*quadrants(), ghost])

    assert judgment is not None
    assert judgment.cells[WorldCell((9, 3))] is CellContent.EMPTY
    assert (9, 3) not in judgment.unit_cells


def test_a_unit_stays_when_the_other_camera_places_miss_it_only_on_the_edge_of_the_frame():
    assert BIG[1][9] == "."
    edges = [cut(BIG, 9, 0, 11, 10), cut(BIG, 0, 1, 12, 9)]
    seen = cut(
        BIG, 4, 0, 12, 10, flipped=[ScreenCell((5, 1))], units=(chevron(ScreenCell((5, 1))),)
    )
    views = [*edges, seen]

    judgment = judge(views)

    assert judgment is not None
    assert set(origins(views)) == {0, 1, 2}
    assert judgment.cells[WorldCell((9, 1))] is CellContent.OCCUPIED
    assert (9, 1) in judgment.unit_cells


def test_a_view_that_disagrees_with_the_other_camera_places_is_left_out_with_its_lock():
    assert BIG[3][9] == "."
    flipped = list(map(ScreenCell, ((4, 0), (5, 0), (6, 0), (4, 1), (5, 1), (0, 2))))
    wrong = cut(
        BIG, 4, 2, 12, 6, flipped=flipped, units=(enemy_lock(ScreenCell((5, 1)), brief(5)),)
    )
    views = [*quadrants(), wrong]

    judgment = judge(views)

    assert judgment is not None
    assert judgment.cells == occupancy(BIG)
    assert (9, 3) not in judgment.unit_cells
    assert shown(views) is None
    assert set(origins(views)) == {0, 1, 2, 3}


def test_locks_from_more_camera_places_outweigh_a_tap_mark_on_the_same_cell():
    assert BIG[1][9] == "."
    seen = brief(2)
    views = [
        cut(
            BIG,
            0,
            0,
            12,
            6,
            flipped=[ScreenCell((9, 1))],
            units=(enemy_lock(ScreenCell((9, 1)), seen),),
        ),
        cut(
            BIG,
            4,
            0,
            12,
            6,
            flipped=[ScreenCell((5, 1))],
            units=(enemy_lock(ScreenCell((5, 1)), seen),),
        ),
        *quadrants()[2:],
        cut(BIG, 8, 0, 12, 6, mark=ViewMark(ScreenCell((1, 1)), True)),
    ]

    judgment = judge(views)

    assert judgment is not None
    assert judgment.cells[WorldCell((9, 1))] is CellContent.OCCUPIED
    assert judgment.units[judgment.unit_cells[WorldCell((9, 1))]].attackable is True


def unit_at(cell: WorldCell, views: Sequence[View]) -> MapUnit:
    judgment = judge(views)
    assert judgment is not None
    return judgment.units[judgment.unit_cells[cell]]


def test_the_control_state_of_most_camera_places_outweighs_the_newest_reading():
    assert BIG[3][10] == "#"
    views = [
        cut(BIG, 0, 0, 12, 6, units=(chevron(ScreenCell((10, 3))),)),
        *quadrants()[2:],
        cut(BIG, 8, 0, 12, 6, units=(chevron(ScreenCell((2, 3))),)),
        cut(BIG, 4, 2, 12, 6, units=(chevron(ScreenCell((6, 1)), False),)),
    ]

    assert unit_at(WorldCell((10, 3)), views).controllable is True


def test_a_lock_outweighs_the_control_state_of_more_camera_places():
    views = [
        cut(BIG, 0, 0, 12, 6, units=(enemy_lock(ScreenCell((10, 3)), brief(4)),)),
        *quadrants()[2:],
        cut(BIG, 8, 0, 12, 6, units=(chevron(ScreenCell((2, 3))),)),
        cut(BIG, 4, 2, 12, 6, units=(chevron(ScreenCell((6, 1))),)),
    ]

    unit = unit_at(WorldCell((10, 3)), views)

    assert (unit.controllable, unit.attackable) == (False, True)


def test_the_locks_of_more_camera_places_outweigh_a_newer_lock():
    enemy, ally = brief(4), brief(6)
    views = [
        cut(BIG, 0, 0, 12, 6, units=(enemy_lock(ScreenCell((10, 3)), enemy),)),
        *quadrants()[2:],
        cut(BIG, 8, 0, 12, 6, units=(enemy_lock(ScreenCell((2, 3)), enemy),)),
        cut(BIG, 4, 2, 12, 6, units=(command_menu(ScreenCell((6, 1)), ally),)),
    ]

    unit = unit_at(WorldCell((10, 3)), views)

    assert (unit.controllable, unit.attackable) == (False, True)
    assert unit.brief is enemy


def test_a_tie_of_locks_goes_to_the_newest_camera_place():
    enemy, ally = brief(4), brief(6)
    views = [
        cut(BIG, 0, 0, 12, 6, units=(enemy_lock(ScreenCell((10, 3)), enemy),)),
        *quadrants()[1:],
        cut(BIG, 4, 2, 12, 6, units=(command_menu(ScreenCell((6, 1)), ally),)),
    ]

    unit = unit_at(WorldCell((10, 3)), views)

    assert (unit.controllable, unit.attackable) == (True, False)
    assert unit.brief is ally


def test_as_view_preserves_vote_weights_borders_and_provenance():
    geo = StitchMapGeometry()
    # Two agreeing places vs one noisy place.
    good = [
        cut(BIG, 0, 0, 12, 6, frames=frozenset({1})),
        cut(BIG, 2, 0, 12, 6, frames=frozenset({2})),
        cut(BIG, 4, 0, 12, 6, frames=frozenset({3})),
    ]
    block = geo.judge(good).groups[0].judgment
    assert block.frames == frozenset({1, 2, 3})

    noisy = cut(BIG, 0, 0, 12, 6, flipped=[ScreenCell((5, 5))], frames=frozenset({4}))
    merged = geo.judge([as_view(block), noisy])

    assert merged.unified
    j = merged.groups[0].judgment
    assert j.frames == frozenset({1, 2, 3, 4})
    assert j.cells[WorldCell((5, 5))] is occupancy(BIG)[WorldCell((5, 5))]


def test_as_view_preserves_extent_with_uncertain_corners():
    geo = StitchMapGeometry()
    v0 = cut(
        BIG,
        0,
        0,
        12,
        6,
        unreadable=[ScreenCell((0, 0)), ScreenCell((11, 5))],
        borders=frozenset({Side.LEFT, Side.TOP}),
    )
    block = geo.judge([v0]).groups[0].judgment
    rebuilt = as_view(block)

    assert (0, 0) in rebuilt.cells and (11, 5) in rebuilt.cells
    assert rebuilt.borders == frozenset({Side.LEFT, Side.TOP})


def test_mark_border_conflict_reports_offending_views_and_frames():
    geo = StitchMapGeometry()
    overhang = cut(
        BIG,
        0,
        0,
        12,
        10,
        borders=frozenset({Side.LEFT, Side.TOP}),
        mark=ViewMark(ScreenCell((5, 5)), False),
        frames=frozenset({124}),
    )
    bounded = cut(
        BIG,
        0,
        0,
        12,
        9,
        borders=frozenset({Side.LEFT, Side.TOP, Side.BOTTOM}),
        mark=ViewMark(ScreenCell((5, 5)), False),
        frames=frozenset({125}),
    )

    result = geo.judge([overhang, bounded])

    assert len(result.groups) == 2
    assert result.has_conflict
    assert not result.unified
    [conflict] = result.conflicts
    assert conflict.side is Side.BOTTOM
    assert conflict.by_mark is True
    assert conflict.frames_a == frozenset({124})
    assert conflict.frames_b == frozenset({125})
    assert conflict.edge_a is None
    assert conflict.edge_b == 8


def test_three_groups_with_two_conflicts_are_all_reported():
    geo = StitchMapGeometry()
    base = cut(
        BIG,
        0,
        0,
        12,
        10,
        borders=frozenset({Side.LEFT, Side.TOP}),
        frames=frozenset({1}),
    )
    bottom_conflict = cut(
        BIG,
        0,
        0,
        12,
        9,
        borders=frozenset({Side.LEFT, Side.TOP, Side.BOTTOM}),
        frames=frozenset({2}),
    )
    right_conflict = cut(
        BIG,
        0,
        0,
        11,
        10,
        borders=frozenset({Side.LEFT, Side.TOP, Side.RIGHT}),
        frames=frozenset({3}),
    )

    result = geo.judge([base, bottom_conflict, right_conflict])

    assert len(result.groups) == 3
    assert result.has_conflict
    sides = {c.side for c in result.conflicts}
    assert Side.BOTTOM in sides and Side.RIGHT in sides


def test_two_large_conflicting_groups_stitch_quickly():
    geo = StitchMapGeometry()
    big_a = [
        cut(
            BIG,
            0,
            0,
            12,
            10,
            borders=frozenset({Side.LEFT, Side.TOP}),
            mark=ViewMark(ScreenCell((5, 5)), False),
            frames=frozenset({i}),
        )
        for i in range(60)
    ]
    big_b = [
        cut(
            BIG,
            0,
            0,
            12,
            9,
            borders=frozenset({Side.LEFT, Side.TOP, Side.BOTTOM}),
            frames=frozenset({100 + i}),
        )
        for i in range(40)
    ]
    started = time.perf_counter()
    result = geo.judge([*big_a, *big_b])
    elapsed = time.perf_counter() - started

    assert len(result.groups) == 2
    assert result.has_conflict
    assert elapsed < 0.2
