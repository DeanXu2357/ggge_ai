from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from ggge_ai_2.belief.contract import MapReading, Sensed, Terrain
from ggge_ai_2.belief.decisions import DecisionRecord, TapEmptyIntent, TapEnemyIntent
from ggge_ai_2.cells import ScreenCell, WorldCell, to_world
from ggge_ai_2.mapgeom.contract import (
    Conflict,
    GeometryResult,
    MapGeometry,
    MapJudgment,
    Side,
    View,
    ViewGroup,
    ViewMark,
    as_view,
)
from ggge_ai_2.planner.map_moves import OVERVIEW
from ggge_ai_2.planner.map_view import view_of


@dataclass(frozen=True)
class MapAssembly:
    result: GeometryResult
    main_group: ViewGroup | None
    frame_origins: Mapping[int, WorldCell]
    group_frame_origins: tuple[Mapping[int, WorldCell], ...]
    terrain_boxes: Mapping[int, tuple[ScreenCell, frozenset[Terrain]]]
    views: tuple[View, ...]
    live_tap_active: bool


@dataclass(frozen=True)
class _PendingTap:
    is_enemy: bool
    source_seq: int | None
    source_cell: ScreenCell
    source_has_unit: bool
    tap_seq: int


@dataclass
class _TapBatch:
    source_seq: int | None
    source_cell: ScreenCell | None
    views: list[View]
    closed: bool = False


@dataclass
class _Block:
    judgment: MapJudgment
    frame_origins: dict[int, WorldCell]

    def copy(self) -> _Block:
        return _Block(self.judgment, dict(self.frame_origins))


@dataclass(frozen=True)
class _PendingConflict:
    block_a: int
    block_b: int
    side: Side
    shift: tuple[int, int]
    frames_a: frozenset[int]
    frames_b: frozenset[int]
    edge_a: int | None
    edge_b: int | None
    by_mark: bool


def reconstruct_map(
    history: Sequence[Sensed],
    decisions: Sequence[DecisionRecord],
    start_seq: int,
    stage: str,
    geometry: MapGeometry,
    *,
    extra_excluded: frozenset[int] = frozenset(),
) -> MapAssembly:
    """Reconstruct the map groups and conflicts solely from belief history and decisions."""
    return MapAssembler(start_seq, stage, geometry).assemble(
        history, decisions, extra_excluded=extra_excluded
    )


@dataclass
class MapAssembler:
    """Incrementally caches closed tap blocks while matching 'reconstruct_map'."""

    start_seq: int
    stage: str
    geometry: MapGeometry
    _closed_blocks: list[_Block] = field(default_factory=lambda: list[_Block](), init=False)
    _closed_unlinked: list[View] = field(default_factory=lambda: list[View](), init=False)
    _closed_conflicts: list[_PendingConflict] = field(
        default_factory=lambda: list[_PendingConflict](), init=False
    )
    _closed_terrain: dict[int, tuple[ScreenCell, frozenset[Terrain]]] = field(
        default_factory=lambda: dict[int, tuple[ScreenCell, frozenset[Terrain]]](), init=False
    )
    _closed_views: list[View] = field(default_factory=lambda: list[View](), init=False)
    _cached_history_len: int = field(default=0, init=False)
    _cached_history_seqs: tuple[int, ...] = field(default=(), init=False)
    _cached_decisions_prefix: tuple[DecisionRecord, ...] = field(default=(), init=False)
    _cached_excluded: frozenset[int] = field(default=frozenset(), init=False)
    _cached_pending_tap: _PendingTap | None = field(default=None, init=False)

    def reset(self) -> None:
        self._closed_blocks.clear()
        self._closed_unlinked.clear()
        self._closed_conflicts.clear()
        self._closed_terrain.clear()
        self._closed_views.clear()
        self._cached_history_len = 0
        self._cached_history_seqs = ()
        self._cached_decisions_prefix = ()
        self._cached_excluded = frozenset()
        self._cached_pending_tap = None

    def assemble(
        self,
        history: Sequence[Sensed],
        decisions: Sequence[DecisionRecord],
        *,
        extra_excluded: frozenset[int] = frozenset(),
    ) -> MapAssembly:
        excluded = _all_excluded(decisions, extra_excluded)
        if not self._cache_valid(history, decisions, excluded):
            self.reset()
            self._cached_excluded = excluded

        suffix = history[self._cached_history_len :]
        # Build the incremental scan starting from the cached history boundary.
        decision_by_seq = _decision_map(decisions)
        scanned_items, terrain_tail, views_tail, live_tap, commit = _scan_segment(
            suffix,
            decision_by_seq,
            self.start_seq,
            self.stage,
            excluded,
            self._cached_pending_tap,
        )

        # Split scanned items into newly closed items (eligible to cache) and tail (open batch or last frame).
        closed_count = commit.closed_item_count
        if closed_count > 0:
            to_close = scanned_items[:closed_count]
            _fold_items(
                to_close,
                self.geometry,
                self._closed_blocks,
                self._closed_unlinked,
                self._closed_conflicts,
            )
            self._closed_terrain.update(commit.terrain_boxes)
            self._closed_views.extend(commit.views)
            new_len = self._cached_history_len + commit.history_consumed
            self._cached_history_len = new_len
            self._cached_history_seqs = tuple(
                s.still.frame_seq for s in history[:new_len]
            )
            last_closed_seq = history[new_len - 1].still.frame_seq if new_len > 0 else self.start_seq
            self._cached_decisions_prefix = tuple(
                d for d in decisions if d.frame_seq <= last_closed_seq
            )
            self._cached_pending_tap = commit.pending_tap

        # Copy closed state and fold remaining open items without mutating the cache.
        open_items = scanned_items[closed_count:]
        blocks = [block.copy() for block in self._closed_blocks]
        unlinked = list(self._closed_unlinked)
        pending_conflicts = list(self._closed_conflicts)
        _fold_items(open_items, self.geometry, blocks, unlinked, pending_conflicts)

        terrain_boxes = {**self._closed_terrain, **terrain_tail}
        all_views = (*self._closed_views, *views_tail)
        return _finalize(
            self.geometry,
            blocks,
            unlinked,
            pending_conflicts,
            terrain_boxes,
            all_views,
            live_tap,
        )

    def _cache_valid(
        self,
        history: Sequence[Sensed],
        decisions: Sequence[DecisionRecord],
        excluded: frozenset[int],
    ) -> bool:
        if excluded != self._cached_excluded:
            return False
        cached_len = self._cached_history_len
        if len(history) < cached_len:
            return False
        if cached_len > 0:
            seqs = tuple(s.still.frame_seq for s in history[:cached_len])
            if seqs != self._cached_history_seqs:
                return False
            last_seq = self._cached_history_seqs[-1]
            cur_prefix = tuple(d for d in decisions if d.frame_seq <= last_seq)
            if cur_prefix != self._cached_decisions_prefix:
                return False
        return True


def offending_frames(
    conflict: Conflict,
    loser: Literal["a", "b"],
    assembly: MapAssembly,
    history: Sequence[Sensed],
) -> frozenset[int]:
    """Return the subset of frames in the losing side that cause the border conflict."""
    raw = conflict.frames_a if loser == "a" else conflict.frames_b
    if len(raw) <= 1:
        return raw
    group_idx = conflict.group_a if loser == "a" else conflict.group_b
    if group_idx >= len(assembly.group_frame_origins):
        return raw
    origins = assembly.group_frame_origins[group_idx]
    other_edge = conflict.edge_b if loser == "a" else conflict.edge_a
    if other_edge is not None and loser == "b":
        # Convert group_a's edge into group_b's world coordinate system.
        sx, sy = conflict.shift
        delta = sx if conflict.side in (Side.LEFT, Side.RIGHT) else sy
        other_edge = other_edge - delta
    own_edge = conflict.edge_a if loser == "a" else conflict.edge_b
    by_seq = {s.still.frame_seq: s for s in history if s.map is not None}
    offenders: set[int] = set()
    side_name = conflict.side.value
    for seq in raw:
        sensed = by_seq.get(seq)
        origin = origins.get(seq)
        if sensed is None or sensed.map is None or origin is None or not sensed.map.cells:
            continue
        reading = sensed.map
        if own_edge is not None and any(edge.value == side_name for edge in reading.borders):
            offenders.add(seq)
            continue
        if other_edge is not None:
            xs = [x + origin[0] for x, _ in reading.cells]
            ys = [y + origin[1] for _, y in reading.cells]
            if _box_exceeds((min(xs), min(ys), max(xs), max(ys)), conflict.side, other_edge):
                offenders.add(seq)
    return frozenset(offenders) if offenders else raw


def _all_excluded(
    decisions: Sequence[DecisionRecord], extra_excluded: frozenset[int]
) -> frozenset[int]:
    if not decisions:
        return extra_excluded
    return extra_excluded.union(*(d.excluded_frames for d in decisions))


def _decision_map(decisions: Sequence[DecisionRecord]) -> dict[int, DecisionRecord]:
    return {entry.frame_seq: entry for entry in decisions}


@dataclass
class _CommitPoint:
    closed_item_count: int = 0
    history_consumed: int = 0
    pending_tap: _PendingTap | None = None
    terrain_boxes: dict[int, tuple[ScreenCell, frozenset[Terrain]]] = field(
        default_factory=lambda: dict[int, tuple[ScreenCell, frozenset[Terrain]]]()
    )
    views: list[View] = field(default_factory=lambda: list[View]())


def _scan_segment(
    senses: Sequence[Sensed],
    decision_by_seq: Mapping[int, DecisionRecord],
    start_seq: int,
    stage: str,
    excluded: frozenset[int],
    initial_pending: _PendingTap | None,
) -> tuple[
    list[_TapBatch | View],
    dict[int, tuple[ScreenCell, frozenset[Terrain]]],
    list[View],
    bool,
    _CommitPoint,
]:
    """Scan a suffix of senses into tap batches and unlinked views.

    A batch becomes eligible to commit into the cache once it is closed (a new tap settles
    or the mark disappears) AND there is at least one later sense after it, so the decision
    for every cached frame has already been finalized.
    """
    items: list[_TapBatch | View] = []
    terrain_tail: dict[int, tuple[ScreenCell, frozenset[Terrain]]] = {}
    views_tail: list[View] = []
    pending_tap = initial_pending
    active_batch: _TapBatch | None = None
    live_tap_active = False
    commit = _CommitPoint(pending_tap=initial_pending)
    terrain_by_sense: list[tuple[int, int, tuple[ScreenCell, frozenset[Terrain]]]] = []
    views_by_sense: list[tuple[int, View]] = []

    def close_active() -> None:
        nonlocal active_batch
        if active_batch is not None:
            active_batch.closed = True
            active_batch = None

    def flush_if_closed(consumed: int, next_pending: _PendingTap | None) -> None:
        # Never commit a batch while it is still open, and never commit the very last sense.
        if active_batch is not None:
            return
        # Also don't commit the tap-source frame of a pending tap before that tap settles.
        if next_pending is not None:
            return
        if not items:
            return
        commit_count = len(items)
        commit.closed_item_count = commit_count
        commit.history_consumed = consumed
        commit.pending_tap = next_pending

    for idx, sensed in enumerate(senses):
        seq, reading = sensed.still.frame_seq, sensed.map
        is_excluded = seq in excluded
        pending_before = pending_tap
        mark_for_view: ViewMark | None = None
        settled_source_seq: int | None = None
        settled_source_cell: ScreenCell | None = None
        settled_new_batch = False

        if pending_tap is not None and seq > pending_tap.tap_seq:
            tap = pending_tap
            pending_tap = None
            mark = None if reading is None else reading.tap_mark
            if mark is not None:
                close_active()
                live_tap_active = True
                settled_source_seq = tap.source_seq
                settled_source_cell = tap.source_cell
                mark_for_view = ViewMark(mark.cell, empty=True)
                settled_new_batch = True
            else:
                close_active()
                live_tap_active = False
                if tap.is_enemy and tap.source_has_unit and reading is not None:
                    lock_cell = _single_lock(reading)
                    if lock_cell is not None:
                        settled_source_seq = tap.source_seq
                        settled_source_cell = tap.source_cell
                        mark_for_view = ViewMark(lock_cell, empty=False)
                        settled_new_batch = True

        on_overview = sensed.screen is OVERVIEW and reading is not None
        if not on_overview and not settled_new_batch:
            if not is_excluded:
                close_active()
                live_tap_active = False
        elif not is_excluded and reading is not None and reading.tap_mark is None and not settled_new_batch:
            close_active()
            live_tap_active = False

        added_view: View | None = None
        if (
            not is_excluded
            and reading is not None
            and reading.cells
            and seq > start_seq
        ):
            mark = reading.tap_mark
            if mark is not None and mark.terrain:
                terrain_by_sense.append((idx, seq, (mark.cell, frozenset(mark.terrain))))
            if settled_new_batch and mark_for_view is not None:
                added_view = view_of(sensed, stage, mark=mark_for_view)
                batch = _TapBatch(
                    settled_source_seq,
                    settled_source_cell,
                    [added_view],
                    closed=not mark_for_view.empty or sensed.screen is not OVERVIEW,
                )
                items.append(batch)
                if not batch.closed:
                    active_batch = batch
                if idx < len(senses) - 1 and len(items) > 1:
                    commit.closed_item_count = len(items) - 1
                    commit.history_consumed = idx
                    commit.pending_tap = pending_before
            elif active_batch is not None and on_overview and mark is not None:
                added_view = view_of(sensed, stage, mark=ViewMark(mark.cell, empty=True))
                active_batch.views.append(added_view)
            else:
                close_active()
                added_view = view_of(sensed, stage, mark=None)
                items.append(added_view)
            views_by_sense.append((idx, added_view))
        elif is_excluded and sensed.screen is not OVERVIEW:
            close_active()
            live_tap_active = False

        # Consume decision recorded at this sense to arm pending_tap for the next frame.
        decision = decision_by_seq.get(seq)
        if decision is not None and idx < len(senses) - 1:
            if isinstance(decision.intent, TapEmptyIntent):
                source_seq = None if is_excluded or added_view is None else seq
                pending_tap = _PendingTap(
                    is_enemy=False,
                    source_seq=source_seq,
                    source_cell=decision.intent.cell,
                    source_has_unit=False,
                    tap_seq=seq,
                )
            elif isinstance(decision.intent, TapEnemyIntent):
                has_unit = added_view is not None and any(
                    u.pos == decision.intent.cell for u in added_view.units
                )
                source_seq = None if is_excluded or added_view is None else seq
                pending_tap = _PendingTap(
                    is_enemy=True,
                    source_seq=source_seq,
                    source_cell=decision.intent.cell,
                    source_has_unit=has_unit,
                    tap_seq=seq,
                )

        if idx < len(senses) - 1:
            flush_if_closed(idx + 1, pending_tap)

    # Split terrain_by_sense and views_by_sense at commit.history_consumed.
    consumed = commit.history_consumed
    for sense_idx, seq, box in terrain_by_sense:
        if sense_idx < consumed:
            commit.terrain_boxes[seq] = box
        else:
            terrain_tail[seq] = box
    for sense_idx, view in views_by_sense:
        if sense_idx < consumed:
            commit.views.append(view)
        else:
            views_tail.append(view)
    return items, terrain_tail, views_tail, live_tap_active, commit


def _single_lock(reading: MapReading) -> ScreenCell | None:
    locks = [
        unit.pos
        for unit in reading.units
        if not unit.cropped
        and (unit.enemy_selected or (unit.selected and reading.panel is not None))
    ]
    return locks[0] if len(locks) == 1 else None


def _fold_items(
    items: Sequence[_TapBatch | View],
    geometry: MapGeometry,
    blocks: list[_Block],
    unlinked: list[View],
    pending_conflicts: list[_PendingConflict],
) -> None:
    for item in items:
        if isinstance(item, View):
            unlinked.append(item)
            continue
        if not item.views:
            continue
        if item.source_seq is not None and item.source_cell is not None:
            owner_idx = _find_owner_block(blocks, item.source_seq)
            if owner_idx is None:
                promoted = _promote_unlinked(unlinked, item.source_seq, geometry)
                if promoted is not None:
                    owner_idx = len(blocks)
                    blocks.append(promoted)
            if owner_idx is not None:
                _merge_batch_into_block(
                    blocks, owner_idx, item.source_seq, item.source_cell, item.views, geometry, pending_conflicts
                )
                continue
        _append_unbridged_batch(blocks, item.views, geometry, pending_conflicts)


def _find_owner_block(blocks: Sequence[_Block], source_seq: int) -> int | None:
    for idx, block in enumerate(blocks):
        if source_seq in block.frame_origins:
            return idx
    return None


def _promote_unlinked(
    unlinked: list[View], source_seq: int, geometry: MapGeometry
) -> _Block | None:
    for idx, view in enumerate(unlinked):
        if source_seq in view.frames:
            unlinked.pop(idx)
            res = geometry.judge([view])
            if not res.groups:
                return None
            vg = res.groups[0]
            return _Block(vg.judgment, {source_seq: vg.origins[0]})
    return None


def _merge_batch_into_block(
    blocks: list[_Block],
    owner_idx: int,
    source_seq: int,
    source_cell: ScreenCell,
    batch_views: Sequence[View],
    geometry: MapGeometry,
    pending_conflicts: list[_PendingConflict],
) -> None:
    owner = blocks[owner_idx]
    bridge_world = to_world(owner.frame_origins[source_seq], source_cell)
    bridge_view = as_view(owner.judgment, mark=ViewMark(ScreenCell(bridge_world), empty=False))
    res = geometry.judge([bridge_view, *batch_views])
    if not res.groups:
        return
    group_to_block: dict[int, int] = {}
    owner_group_idx = next(
        (gi for gi, vg in enumerate(res.groups) if 0 in vg.origins),
        0,
    )
    for gi, vg in enumerate(res.groups):
        frame_origins: dict[int, WorldCell] = {}
        if 0 in vg.origins:
            ox, oy = vg.origins[0]
            for seq, (fx, fy) in owner.frame_origins.items():
                frame_origins[seq] = WorldCell((fx + ox, fy + oy))
        for view_idx, origin in vg.origins.items():
            if view_idx == 0:
                continue
            for seq in batch_views[view_idx - 1].frames:
                frame_origins[seq] = origin
        new_block = _Block(vg.judgment, frame_origins)
        if gi == owner_group_idx:
            blocks[owner_idx] = new_block
            group_to_block[gi] = owner_idx
        else:
            group_to_block[gi] = len(blocks)
            blocks.append(new_block)
    _record_conflicts(res.conflicts, group_to_block, pending_conflicts)


def _append_unbridged_batch(
    blocks: list[_Block],
    batch_views: Sequence[View],
    geometry: MapGeometry,
    pending_conflicts: list[_PendingConflict],
) -> None:
    res = geometry.judge(batch_views)
    group_to_block: dict[int, int] = {}
    for gi, vg in enumerate(res.groups):
        frame_origins: dict[int, WorldCell] = {}
        for view_idx, origin in vg.origins.items():
            for seq in batch_views[view_idx].frames:
                frame_origins[seq] = origin
        group_to_block[gi] = len(blocks)
        blocks.append(_Block(vg.judgment, frame_origins))
    _record_conflicts(res.conflicts, group_to_block, pending_conflicts)


def _record_conflicts(
    conflicts: Sequence[Conflict],
    group_to_block: Mapping[int, int],
    pending_conflicts: list[_PendingConflict],
) -> None:
    for conflict in conflicts:
        ba = group_to_block.get(conflict.group_a)
        bb = group_to_block.get(conflict.group_b)
        if ba is None or bb is None or ba == bb:
            continue
        pending_conflicts.append(
            _PendingConflict(
                block_a=ba,
                block_b=bb,
                side=conflict.side,
                shift=conflict.shift,
                frames_a=conflict.frames_a,
                frames_b=conflict.frames_b,
                edge_a=conflict.edge_a,
                edge_b=conflict.edge_b,
                by_mark=conflict.by_mark,
            )
        )


def _finalize(
    geometry: MapGeometry,
    blocks: Sequence[_Block],
    unlinked: Sequence[View],
    pending_conflicts: Sequence[_PendingConflict],
    terrain_boxes: Mapping[int, tuple[ScreenCell, frozenset[Terrain]]],
    views: tuple[View, ...],
    live_tap_active: bool,
) -> MapAssembly:
    if not blocks and not unlinked:
        return MapAssembly(
            result=GeometryResult((), ()),
            main_group=None,
            frame_origins={},
            group_frame_origins=(),
            terrain_boxes=terrain_boxes,
            views=views,
            live_tap_active=live_tap_active,
        )
    if len(blocks) == 1 and not unlinked and not pending_conflicts:
        block = blocks[0]
        vg = ViewGroup(block.judgment, {0: WorldCell((0, 0))})
        result = GeometryResult((vg,), ())
        return MapAssembly(
            result=result,
            main_group=vg,
            frame_origins=block.frame_origins,
            group_frame_origins=(block.frame_origins,),
            terrain_boxes=terrain_boxes,
            views=views,
            live_tap_active=live_tap_active,
        )

    level2_inputs: list[View] = [as_view(block.judgment) for block in blocks]
    level2_inputs.extend(unlinked)
    res = geometry.judge(level2_inputs)
    block_to_group: dict[int, int] = {}
    group_frame_origins: list[dict[int, WorldCell]] = []
    for gi, vg in enumerate(res.groups):
        origins: dict[int, WorldCell] = {}
        for input_idx, origin in vg.origins.items():
            if input_idx < len(blocks):
                block_to_group[input_idx] = gi
                ox, oy = origin
                for seq, (fx, fy) in blocks[input_idx].frame_origins.items():
                    origins[seq] = WorldCell((fx + ox, fy + oy))
            else:
                for seq in level2_inputs[input_idx].frames:
                    origins[seq] = origin
        group_frame_origins.append(origins)

    # Prefer precise Level-1 pending conflicts when both endpoints remain in separate groups.
    block_shifts: dict[int, WorldCell] = {}
    for vg in res.groups:
        for input_idx, origin in vg.origins.items():
            if input_idx < len(blocks):
                block_shifts[input_idx] = origin
    precise: dict[tuple[int, int, Side], Conflict] = {}
    for pc in pending_conflicts:
        ga = block_to_group.get(pc.block_a)
        gb = block_to_group.get(pc.block_b)
        if ga is None or gb is None or ga == gb:
            continue
        oa = block_shifts[pc.block_a]
        ob = block_shifts[pc.block_b]
        # Shift from block_b's post-final coords to block_a's post-final coords.
        sx = pc.shift[0] + oa[0] - ob[0]
        sy = pc.shift[1] + oa[1] - ob[1]
        delta_a = oa[0] if pc.side in (Side.LEFT, Side.RIGHT) else oa[1]
        edge_a_in_ga = None if pc.edge_a is None else pc.edge_a + delta_a
        edge_b_in_ga = None if pc.edge_b is None else pc.edge_b + delta_a
        if ga < gb:
            conflict = Conflict(
                group_a=ga,
                group_b=gb,
                side=pc.side,
                shift=(sx, sy),
                views_a=frozenset(),
                views_b=frozenset(),
                frames_a=pc.frames_a,
                frames_b=pc.frames_b,
                edge_a=edge_a_in_ga,
                edge_b=edge_b_in_ga,
                by_mark=pc.by_mark,
            )
        else:
            delta = sx if pc.side in (Side.LEFT, Side.RIGHT) else sy
            edge_a = None if edge_b_in_ga is None else edge_b_in_ga - delta
            edge_b = None if edge_a_in_ga is None else edge_a_in_ga - delta
            conflict = Conflict(
                group_a=gb,
                group_b=ga,
                side=pc.side,
                shift=(-sx, -sy),
                views_a=frozenset(),
                views_b=frozenset(),
                frames_a=pc.frames_b,
                frames_b=pc.frames_a,
                edge_a=edge_a,
                edge_b=edge_b,
                by_mark=pc.by_mark,
            )
        key = (conflict.group_a, conflict.group_b, conflict.side)
        if key not in precise or (conflict.by_mark and not precise[key].by_mark):
            precise[key] = conflict

    merged_conflicts: list[Conflict] = []
    seen_keys: set[tuple[int, int, Side]] = set()
    for conflict in res.conflicts:
        key = (conflict.group_a, conflict.group_b, conflict.side)
        seen_keys.add(key)
        override = precise.get(key)
        merged_conflicts.append(
            override if override is not None and (override.by_mark or not conflict.by_mark) else conflict
        )
    for key, conflict in precise.items():
        if key not in seen_keys:
            merged_conflicts.append(conflict)

    final_result = GeometryResult(res.groups, tuple(merged_conflicts))
    main_group = final_result.groups[0] if final_result.groups else None
    main_origins: Mapping[int, WorldCell] = group_frame_origins[0] if group_frame_origins else {}
    return MapAssembly(
        result=final_result,
        main_group=main_group,
        frame_origins=main_origins,
        group_frame_origins=tuple(group_frame_origins),
        terrain_boxes=terrain_boxes,
        views=views,
        live_tap_active=live_tap_active,
    )


def _box_exceeds(box: tuple[int, int, int, int], side: Side, limit: int) -> bool:
    if side is Side.LEFT:
        return box[0] < limit
    if side is Side.RIGHT:
        return box[2] > limit
    if side is Side.TOP:
        return box[1] < limit
    return box[3] > limit
