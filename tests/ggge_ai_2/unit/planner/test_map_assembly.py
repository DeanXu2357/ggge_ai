from __future__ import annotations

from ggge_ai_2.belief.contract import (
    CameraView,
    CellPlace,
    CellReading,
    Edge,
    MapReading,
    Sensed,
    TapMarkReading,
    UnitPanel,
    UnitReading,
)
from ggge_ai_2.belief.decisions import DecisionRecord, TapEmptyIntent, TapEnemyIntent
from ggge_ai_2.cells import ScreenCell, WorldCell
from ggge_ai_2.mapgeom.contract import Side
from ggge_ai_2.mapgeom.stitch import StitchMapGeometry
from ggge_ai_2.planner.map_assembly import MapAssembler, offending_frames, reconstruct_map
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisim.contract import UiScreen
from tests.ggge_ai_2.unit.planner.survey_scenes import STAGE, panel

OVERVIEW = UiScreen.PLAYER_PHASE_OVERVIEW

SPARSE = (
    "....................",
    "..#.................",
    "..........#.........",
    "....................",
    ".................#..",
    "....................",
)

REPEATED = (
    "........................................",
    "........................................",
    "........................................",
    ".................#......................",
    "...........#.#..........................",
    "........................................",
    "...................#....................",
    ".....................#.#................",
    "..................#.....................",
    "........................................",
    "........................................",
    "........................................",
)


def _sensed(
    seq: int,
    rows: tuple[str, ...],
    left: int,
    top: int,
    width: int,
    height: int,
    *,
    mark: ScreenCell | None = None,
    borders: frozenset[Edge] | None = None,
    locked_at: ScreenCell | None = None,
    unit_panel: UnitPanel | None = None,
    screen: UiScreen = OVERVIEW,
) -> Sensed:
    cells: dict[ScreenCell, CellReading] = {}
    units: list[UnitReading] = []
    for y in range(height):
        for x in range(width):
            cell = ScreenCell((x, y))
            if rows[top + y][left + x] == "#":
                cells[cell] = CellReading.OCCUPIED
                units.append(
                    UnitReading(cell, (1, 1), False, False, enemy_selected=(cell == locked_at))
                )
            else:
                cells[cell] = CellReading.EMPTY
    if borders is None:
        borders = frozenset(
            edge
            for edge, seen in (
                (Edge.LEFT, left == 0),
                (Edge.TOP, top == 0),
                (Edge.RIGHT, left + width == len(rows[0])),
                (Edge.BOTTOM, top + height == len(rows)),
            )
            if seen
        )
    places = {c: CellPlace((0, 0), ((0, 0), (0, 0), (0, 0), (0, 0))) for c in cells}
    reading = MapReading(
        cells=cells,
        borders=borders,
        units=tuple(units),
        markers={},
        places=places,
        panel=None,
        enemy_panel=unit_panel,
        camera=CameraView((width / 2, height / 2), width, width, height),
        tap_mark=None if mark is None else TapMarkReading(mark, None),
    )
    return Sensed(StillWindow(float(seq) - 0.5, float(seq), seq), screen, map=reading)


def test_shared_tap_joins_sparse_views_via_decision_history() -> None:
    s1 = _sensed(1, SPARSE, 0, 0, 12, 6)
    s2 = _sensed(2, SPARSE, 0, 0, 12, 6, mark=ScreenCell((9, 4)))
    s3 = _sensed(3, SPARSE, 8, 0, 12, 6, mark=ScreenCell((1, 4)))
    decisions = (DecisionRecord(1, "tap", TapEmptyIntent(ScreenCell((9, 4)))),)

    geo = StitchMapGeometry()
    stateless = reconstruct_map((s1, s2, s3), decisions, 0, STAGE, geo)
    cached = MapAssembler(0, STAGE, geo).assemble((s1, s2, s3), decisions)

    assert stateless.result.unified
    assert cached.result.unified
    assert stateless.main_group is not None and cached.main_group is not None
    assert stateless.main_group.judgment.columns.length == 20
    assert cached.main_group.judgment.columns.length == 20
    assert stateless.frame_origins == cached.frame_origins


def test_two_unit_targets_join_sparse_views() -> None:
    s1 = _sensed(1, SPARSE, 0, 0, 12, 6)
    s2 = _sensed(2, SPARSE, 8, 0, 12, 6, locked_at=ScreenCell((2, 2)), unit_panel=panel(1))
    decisions = (DecisionRecord(1, "tap", TapEnemyIntent(ScreenCell((10, 2)))),)

    assembly = reconstruct_map((s1, s2), decisions, 0, STAGE, StitchMapGeometry())

    assert assembly.result.unified
    assert assembly.main_group is not None
    assert assembly.main_group.judgment.columns.length == 20


def test_repeated_pattern_stays_aligned_by_tap_bridge() -> None:
    s1 = _sensed(1, REPEATED, 10, 2, 10, 8, mark=ScreenCell((2, 5)))
    s2 = _sensed(2, REPEATED, 10, 2, 10, 8, mark=ScreenCell((2, 5)))
    s3 = _sensed(3, REPEATED, 10, 2, 6, 8, mark=ScreenCell((2, 5)))
    s4 = _sensed(4, REPEATED, 16, 2, 10, 8)
    decisions = (DecisionRecord(1, "tap", TapEmptyIntent(ScreenCell((2, 5)))),)

    assembly = reconstruct_map((s1, s2, s3, s4), decisions, 0, STAGE, StitchMapGeometry())

    assert assembly.frame_origins[2] == assembly.frame_origins[3]


def test_incremental_assembler_matches_stateless_reconstruct_across_multiple_taps() -> None:
    geo = StitchMapGeometry()
    assembler = MapAssembler(0, STAGE, geo)
    history = [
        _sensed(1, SPARSE, 0, 0, 12, 6),
        _sensed(2, SPARSE, 0, 0, 12, 6, mark=ScreenCell((8, 2))),
        _sensed(3, SPARSE, 4, 0, 12, 6, mark=ScreenCell((4, 2))),
        _sensed(4, SPARSE, 4, 0, 12, 6, mark=ScreenCell((8, 3))),
        _sensed(5, SPARSE, 8, 0, 12, 6, mark=ScreenCell((4, 3))),
        _sensed(6, SPARSE, 8, 0, 12, 6),
    ]
    decisions = (
        DecisionRecord(1, "tap", TapEmptyIntent(ScreenCell((8, 2)))),
        DecisionRecord(3, "tap", TapEmptyIntent(ScreenCell((8, 3)))),
    )

    for end in range(1, len(history) + 1):
        sub_h = tuple(history[:end])
        sub_d = tuple(d for d in decisions if d.frame_seq < end)
        inc = assembler.assemble(sub_h, sub_d)
        full = reconstruct_map(sub_h, sub_d, 0, STAGE, geo)
        assert inc.frame_origins == full.frame_origins
        assert inc.result.has_conflict == full.result.has_conflict
        assert (inc.main_group is None) == (full.main_group is None)
        if inc.main_group is not None and full.main_group is not None:
            assert inc.main_group.judgment.cells == full.main_group.judgment.cells
            assert inc.main_group.judgment.columns == full.main_group.judgment.columns
            assert inc.main_group.judgment.rows == full.main_group.judgment.rows


def test_excluded_frames_remove_bad_view_and_keep_surviving_tap_chain() -> None:
    geo = StitchMapGeometry()
    # Frame 3 overhangs bottom row (no BOTTOM border), frame 4 has true BOTTOM border.
    s1 = _sensed(1, SPARSE, 0, 0, 12, 5, borders=frozenset({Edge.LEFT, Edge.TOP}))
    s2 = _sensed(
        2, SPARSE, 0, 0, 12, 5, mark=ScreenCell((5, 2)), borders=frozenset({Edge.LEFT, Edge.TOP})
    )
    s3 = _sensed(
        3, SPARSE, 0, 0, 12, 6, mark=ScreenCell((5, 2)), borders=frozenset({Edge.LEFT, Edge.TOP})
    )
    s4 = _sensed(
        4,
        SPARSE,
        0,
        0,
        12,
        5,
        mark=ScreenCell((5, 2)),
        borders=frozenset({Edge.LEFT, Edge.TOP, Edge.BOTTOM}),
    )
    decisions = (DecisionRecord(1, "tap", TapEmptyIntent(ScreenCell((5, 2)))),)

    conflicted = reconstruct_map((s1, s2, s3, s4), decisions, 0, STAGE, geo)
    assert conflicted.result.has_conflict
    [conflict] = conflicted.result.conflicts
    assert conflict.side is Side.BOTTOM
    assert conflict.frames_a == frozenset({3})
    assert conflict.frames_b == frozenset({4})
    assert offending_frames(conflict, "a", conflicted, (s1, s2, s3, s4)) == frozenset({3})

    resolved_decisions = (
        *decisions,
        DecisionRecord(4, "resolve", excluded_frames=frozenset({3})),
    )
    resolved = reconstruct_map((s1, s2, s3, s4), resolved_decisions, 0, STAGE, geo)
    assert resolved.result.unified
    assert resolved.main_group is not None
    assert resolved.main_group.judgment.rows.end_closed is True
    assert resolved.main_group.judgment.rows.length == 5
    assert 3 not in resolved.frame_origins
    assert set(resolved.frame_origins) == {1, 2, 4}
    assert resolved.frame_origins[4] == WorldCell((0, 0))
