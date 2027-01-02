from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from ggge_ai_2.cells import ScreenCell, WorldCell
from ggge_ai_2.mapgeom.contract import (
    Axis,
    CellContent,
    CellSeen,
    CellVotes,
    Conflict,
    GeometryResult,
    MapJudgment,
    MapUnit,
    Side,
    UnitId,
    UnitVotes,
    View,
    ViewGroup,
    ViewMark,
    ViewUnit,
    as_view,
)

# A shift (dx, dy) moves a cell (x, y) of one frame to (x + dx, y + dy) of another frame.
Shift = tuple[int, int]
# A cell in the frame of the first view of a group.
_Cell = tuple[int, int]
_Box = tuple[int, int, int, int]

MIN_SHAPE_OVERLAP = 12
MIN_SHAPE_OCCUPIED = 2
SHAPE_AGREEMENT = 0.9
MIN_CHECK_PLACES = 2
JOIN_AGREEMENT = 0.8
CELL_AGREEMENT = 2 / 3

_CONTENT = {CellSeen.OCCUPIED: CellContent.OCCUPIED, CellSeen.EMPTY: CellContent.EMPTY}
_HORIZONTAL_SIDES = (Side.LEFT, Side.RIGHT)
_VERTICAL_SIDES = (Side.TOP, Side.BOTTOM)


@dataclass(frozen=True)
class _ViewData:
    box: _Box | None
    mark: ViewMark | None
    readable: dict[_Cell, CellSeen]
    occupied: tuple[_Cell, ...]
    edges: dict[Side, int]


@dataclass
class _Group:
    members: dict[int, Shift]
    box: _Box | None
    edges: dict[Side, int]


@dataclass(frozen=True)
class _BuiltGroup:
    view_group: ViewGroup
    group: _Group
    box: _Box
    edges: dict[Side, int]
    member_boxes: dict[int, _Box]
    as_data: _ViewData


class StitchMapGeometry:
    """Join views by a shared mark, a common map border on both axes, or the shape of the
    occupied cells, in this order. Within a single 'judge' call, every view carrying 'mark'
    refers to the same world cell. A view that disagrees with the other camera places after
    the joins has a wrong shift, and the judgment leaves it out.

    Groups that have strong mark or shape alignment blocked only by border evidence stay
    separate and are reported in 'GeometryResult.conflicts'.
    """

    def judge(self, views: Sequence[View]) -> GeometryResult:
        if not views:
            return GeometryResult((), ())
        data = [_prepare(view) for view in views]
        raw_groups = _form_groups(data)
        built: list[_BuiltGroup] = []
        for raw in raw_groups:
            if not any(views[member].cells for member in raw.members):
                continue
            consistent = _consistent(views, data, raw)
            if not consistent.members:
                continue
            built.append(_build_group(views, data, consistent))
        built.sort(
            key=lambda item: (
                -(len(item.view_group.frames) or len(item.view_group.origins)),
                -len(item.view_group.origins),
                min(item.view_group.origins),
            )
        )
        conflicts = _detect_conflicts(views, data, built)
        return GeometryResult(tuple(item.view_group for item in built), tuple(conflicts))

    def locate(
        self, judgment: MapJudgment, view: View, marked: WorldCell | None
    ) -> WorldCell | None:
        if not judgment.complete():
            raise ValueError("locate needs a finished map")
        if not view.cells:
            return None
        whole_mark = (
            ViewMark(ScreenCell(marked), empty=False)
            if marked is not None and view.mark is not None
            else None
        )
        whole = as_view(judgment, mark=whole_mark)
        candidate = view if whole_mark is not None else replace(view, mark=None)
        data = [_prepare(whole), _prepare(candidate)]
        old_group = _group_of(0, data[0])
        new_group = _group_of(1, data[1])
        shift = _join(data, old_group, 0, new_group, 1)
        return None if shift is None else WorldCell(shift)


def _prepare(view: View) -> _ViewData:
    if not view.cells:
        return _ViewData(None, view.mark, {}, (), {})
    box = _extent(view.cells)
    readable: dict[_Cell, CellSeen] = {}
    occupied: list[_Cell] = []
    for cell, seen in view.cells.items():
        if seen is CellSeen.UNREADABLE:
            continue
        plain = (cell[0], cell[1])
        readable[plain] = seen
        if seen is CellSeen.OCCUPIED:
            occupied.append(plain)
    edges = _view_edges(box, view.borders)
    return _ViewData(box, view.mark, readable, tuple(occupied), edges)


def _view_edges(box: _Box, borders: frozenset[Side]) -> dict[Side, int]:
    sides = {Side.LEFT: box[0], Side.TOP: box[1], Side.RIGHT: box[2], Side.BOTTOM: box[3]}
    return {side: sides[side] for side in borders}


def _group_of(index: int, view_data: _ViewData) -> _Group:
    return _Group({index: (0, 0)}, view_data.box, dict(view_data.edges))


def _merge_groups(owner: list[int], groups: dict[int, _Group], old_id: int, new_id: int, shift: Shift) -> None:
    absorbed = groups.pop(new_id)
    kept = groups[old_id]
    sx, sy = shift
    for member, (x, y) in absorbed.members.items():
        kept.members[member] = (x + sx, y + sy)
        owner[member] = old_id
    if absorbed.box is not None:
        ax0, ay0, ax1, ay1 = absorbed.box
        shifted = (ax0 + sx, ay0 + sy, ax1 + sx, ay1 + sy)
        if kept.box is None:
            kept.box = shifted
        else:
            kx0, ky0, kx1, ky1 = kept.box
            kept.box = (
                min(kx0, shifted[0]),
                min(ky0, shifted[1]),
                max(kx1, shifted[2]),
                max(ky1, shifted[3]),
            )
    for side, edge in absorbed.edges.items():
        kept.edges[side] = edge + (sx if side in _HORIZONTAL_SIDES else sy)


def _form_groups(data: Sequence[_ViewData]) -> list[_Group]:
    owner = list(range(len(data)))
    groups = {index: _group_of(index, data[index]) for index in range(len(data))}
    for new in range(1, len(data)):
        if data[new].box is None:
            continue
        for marks_only in (True, False):
            for old in range(new - 1, -1, -1):
                old_id, new_id = owner[old], owner[new]
                if old_id == new_id or data[old].box is None:
                    continue
                if marks_only and (data[old].mark is None or data[new].mark is None):
                    continue
                shift = _join(data, groups[old_id], old, groups[new_id], new, marks_only)
                if shift is None:
                    continue
                _merge_groups(owner, groups, old_id, new_id, shift)
    return list(groups.values())


def _join(
    data: Sequence[_ViewData],
    old_group: _Group,
    old: int,
    new_group: _Group,
    new: int,
    marks_only: bool = False,
) -> Shift | None:
    """Return the shift from the frame of the new group to the frame of the old group."""
    ox, oy = old_group.members[old]
    nx, ny = new_group.members[new]
    old_data, new_data = data[old], data[new]

    if old_data.mark is not None and new_data.mark is not None:
        pair = (old_data.mark.cell[0] - new_data.mark.cell[0], old_data.mark.cell[1] - new_data.mark.cell[1])
        group_shift = (ox + pair[0] - nx, oy + pair[1] - ny)
        overlap, agreed, _ = _compare(old_data.readable, new_data.readable, pair)
        if (not overlap or agreed / overlap >= JOIN_AGREEMENT) and _borders_hold(
            old_group, new_group, group_shift
        ):
            return group_shift
    if marks_only:
        return None

    border_shift = _border_shift(old_group, new_group)
    if border_shift is not None:
        pair = (border_shift[0] - ox + nx, border_shift[1] - oy + ny)
        overlap, agreed, _ = _compare(old_data.readable, new_data.readable, pair)
        if (not overlap or agreed / overlap >= JOIN_AGREEMENT) and _borders_hold(
            old_group, new_group, border_shift
        ):
            return border_shift

    best = _best_shape(old_data, new_data, old_group, new_group, (ox - nx, oy - ny))
    return None if best is None else (ox + best[0] - nx, oy + best[1] - ny)


def _border_shift(old_group: _Group, new_group: _Group) -> Shift | None:
    """Return the shift of the new group when the two groups show a common border on each
    axis. Return None when an axis has no common border.
    """
    old_edges, new_edges = old_group.edges, new_group.edges

    def common(sides: tuple[Side, Side]) -> int | None:
        return next(
            (
                old_edges[side] - new_edges[side]
                for side in sides
                if side in old_edges and side in new_edges
            ),
            None,
        )

    x, y = common(_HORIZONTAL_SIDES), common(_VERTICAL_SIDES)
    return None if x is None or y is None else (x, y)


def _best_shape(
    old_data: _ViewData,
    new_data: _ViewData,
    old_group: _Group | None = None,
    new_group: _Group | None = None,
    offset: Shift = (0, 0),
) -> Shift | None:
    """Find the unique strongest shape-aligned shift via occupied-pair voting.

    Because valid matches need at least 'MIN_SHAPE_OCCUPIED' aligned occupied cells, every
    eligible shift appears at least that many times among pairwise differences of occupied
    coordinates.
    """
    if (
        len(old_data.occupied) < MIN_SHAPE_OCCUPIED
        or len(new_data.occupied) < MIN_SHAPE_OCCUPIED
    ):
        return None
    off_x, off_y = offset
    bounds: tuple[int, int, int, int] | None = None
    if old_group is not None and new_group is not None:
        bounds = _shift_bounds(old_group, new_group, off_x, off_y)
        if bounds is None:
            return None
    counts: Counter[Shift] = Counter()
    if bounds is None:
        for ox, oy in old_data.occupied:
            for nx, ny in new_data.occupied:
                counts[(ox - nx, oy - ny)] += 1
    else:
        px_min, px_max, py_min, py_max = bounds
        for ox, oy in old_data.occupied:
            for nx, ny in new_data.occupied:
                px = ox - nx
                if px_min <= px <= px_max:
                    py = oy - ny
                    if py_min <= py <= py_max:
                        counts[(px, py)] += 1
    old_readable, new_readable = old_data.readable, new_data.readable
    best_evidence: tuple[int, float] | None = None
    best_pair: Shift | None = None
    tied = False
    for pair, hits in counts.items():
        if hits < MIN_SHAPE_OCCUPIED:
            continue
        overlap, agreed, occupied = _compare(old_readable, new_readable, pair)
        if (
            overlap < MIN_SHAPE_OVERLAP
            or occupied < MIN_SHAPE_OCCUPIED
            or agreed / overlap < SHAPE_AGREEMENT
        ):
            continue
        evidence = (occupied, agreed / overlap)
        if best_evidence is None or evidence > best_evidence:
            best_evidence = evidence
            best_pair = pair
            tied = False
        elif evidence == best_evidence:
            tied = True
    return None if best_pair is None or tied else best_pair


def _shift_bounds(
    old_group: _Group, new_group: _Group, off_x: int, off_y: int
) -> tuple[int, int, int, int] | None:
    """Return inclusive (px_min, px_max, py_min, py_max) for which '_borders_hold' holds."""
    if old_group.box is None or new_group.box is None:
        return None
    ox0, oy0, ox1, oy1 = old_group.box
    nx0, ny0, nx1, ny1 = new_group.box
    oe, ne = old_group.edges, new_group.edges
    # Wide finite sentinels derived from group extents; only needed when a side is unconstrained.
    span_x = (ox1 - ox0) + (nx1 - nx0) + 2
    span_y = (oy1 - oy0) + (ny1 - ny0) + 2
    sx_min = ox0 - nx1 - span_x
    sx_max = ox1 - nx0 + span_x
    sy_min = oy0 - ny1 - span_y
    sy_max = oy1 - ny0 + span_y
    if Side.LEFT in oe:
        if Side.LEFT in ne:
            exact = oe[Side.LEFT] - ne[Side.LEFT]
            sx_min = max(sx_min, exact)
            sx_max = min(sx_max, exact)
        sx_min = max(sx_min, oe[Side.LEFT] - nx0)
    if Side.LEFT in ne:
        sx_max = min(sx_max, ox0 - ne[Side.LEFT])
    if Side.RIGHT in oe:
        if Side.RIGHT in ne:
            exact = oe[Side.RIGHT] - ne[Side.RIGHT]
            sx_min = max(sx_min, exact)
            sx_max = min(sx_max, exact)
        sx_max = min(sx_max, oe[Side.RIGHT] - nx1)
    if Side.RIGHT in ne:
        sx_min = max(sx_min, ox1 - ne[Side.RIGHT])
    if sx_min > sx_max:
        return None
    if Side.TOP in oe:
        if Side.TOP in ne:
            exact = oe[Side.TOP] - ne[Side.TOP]
            sy_min = max(sy_min, exact)
            sy_max = min(sy_max, exact)
        sy_min = max(sy_min, oe[Side.TOP] - ny0)
    if Side.TOP in ne:
        sy_max = min(sy_max, oy0 - ne[Side.TOP])
    if Side.BOTTOM in oe:
        if Side.BOTTOM in ne:
            exact = oe[Side.BOTTOM] - ne[Side.BOTTOM]
            sy_min = max(sy_min, exact)
            sy_max = min(sy_max, exact)
        sy_max = min(sy_max, oe[Side.BOTTOM] - ny1)
    if Side.BOTTOM in ne:
        sy_min = max(sy_min, oy1 - ne[Side.BOTTOM])
    if sy_min > sy_max:
        return None
    return (sx_min - off_x, sx_max - off_x, sy_min - off_y, sy_max - off_y)


def _compare(
    old_readable: dict[_Cell, CellSeen], new_readable: dict[_Cell, CellSeen], shift: Shift
) -> tuple[int, int, int]:
    """Return the overlap, the agreeing cells and the agreeing occupied cells.

    Only cells that both views read as occupied or empty count.
    """
    overlap = agreed = occupied = 0
    dx, dy = shift
    for (x, y), seen in new_readable.items():
        other = old_readable.get((x + dx, y + dy))
        if other is None:
            continue
        overlap += 1
        if other is seen:
            agreed += 1
            if seen is CellSeen.OCCUPIED:
                occupied += 1
    return overlap, agreed, occupied


def _borders_hold(old_group: _Group, new_group: _Group, shift: Shift) -> bool:
    """Return False when either group reaches past a border that the other group shows."""
    if old_group.box is None or new_group.box is None:
        return True
    sx, sy = shift
    oe, ne = old_group.edges, new_group.edges
    for side in oe.keys() & ne.keys():
        if oe[side] != ne[side] + (sx if side in _HORIZONTAL_SIDES else sy):
            return False
    left = min(old_group.box[0], new_group.box[0] + sx)
    top = min(old_group.box[1], new_group.box[1] + sy)
    right = max(old_group.box[2], new_group.box[2] + sx)
    bottom = max(old_group.box[3], new_group.box[3] + sy)
    if Side.LEFT in oe and oe[Side.LEFT] > left:
        return False
    if Side.LEFT in ne and ne[Side.LEFT] + sx > left:
        return False
    if Side.RIGHT in oe and oe[Side.RIGHT] < right:
        return False
    if Side.RIGHT in ne and ne[Side.RIGHT] + sx < right:
        return False
    if Side.TOP in oe and oe[Side.TOP] > top:
        return False
    if Side.TOP in ne and ne[Side.TOP] + sy > top:
        return False
    if Side.BOTTOM in oe and oe[Side.BOTTOM] < bottom:
        return False
    return not (Side.BOTTOM in ne and ne[Side.BOTTOM] + sy < bottom)


def _extent(cells: Iterable[tuple[int, int]]) -> _Box:
    xs, ys = zip(*cells, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def _settled[T](count: Counter[T]) -> T | None:
    if not count:
        return None
    content, agreed = count.most_common(1)[0]
    return content if agreed / count.total() >= CELL_AGREEMENT else None


def _settled_pair(positive: int, negative: int) -> bool | None:
    total = positive + negative
    if total == 0:
        return None
    if max(positive, negative) < CELL_AGREEMENT * total:
        return None
    return positive > negative


def _raw_place_verdicts(
    views: Sequence[View], group: _Group
) -> dict[_Cell, dict[Shift, CellContent | None]]:
    """Return the content that each camera place of raw views reads on each cell."""
    counts: dict[_Cell, dict[Shift, Counter[CellContent]]] = {}
    for member, shift in group.members.items():
        view = views[member]
        if view.cell_votes is not None:
            continue
        dx, dy = shift
        for (x, y), seen in view.cells.items():
            if seen is not CellSeen.UNREADABLE:
                place = counts.setdefault((x + dx, y + dy), {})
                place.setdefault(shift, Counter())[_CONTENT[seen]] += 1
    return {
        cell: {shift: _settled(count) for shift, count in places.items()}
        for cell, places in counts.items()
    }


def _block_cell_totals(
    views: Sequence[View], group: _Group
) -> dict[_Cell, tuple[int, int, int, int, int, int]]:
    """Return (occ, emp, lock_occ, lock_emp, latest_lock_occ, latest_lock_emp) from block views."""
    totals: dict[_Cell, list[int]] = {}
    for member, (dx, dy) in group.members.items():
        votes = views[member].cell_votes
        if votes is None:
            continue
        for (x, y), count in votes.items():
            cell = (x + dx, y + dy)
            entry = totals.get(cell)
            if entry is None:
                entry = [0, 0, 0, 0, -1, -1]
                totals[cell] = entry
            entry[0] += count.occupied
            entry[1] += count.empty
            entry[2] += count.locked_occupied
            entry[3] += count.locked_empty
            if count.locked_occupied > 0:
                entry[4] = max(entry[4], member)
            if count.locked_empty > 0:
                entry[5] = max(entry[5], member)
    return {cell: (v[0], v[1], v[2], v[3], v[4], v[5]) for cell, v in totals.items()}


def _consistent(views: Sequence[View], data: Sequence[_ViewData], group: _Group) -> _Group:
    """Leave out each view that agrees with the other camera places less than a shape join
    demands. The join put such a view at a wrong shift, so its locks are void too.
    """
    raw_verdicts = _raw_place_verdicts(views, group)
    block_totals = _block_cell_totals(views, group)
    all_cells = raw_verdicts.keys() | block_totals.keys()
    raw_tallies = {
        cell: Counter(verdict for verdict in raw_verdicts.get(cell, {}).values() if verdict is not None)
        for cell in all_cells
    }
    kept: dict[int, Shift] = {}
    for member, shift in group.members.items():
        view = views[member]
        dx, dy = shift
        overlap = agreed = 0
        own_votes = view.cell_votes
        for (x, y), seen in view.cells.items():
            if seen is CellSeen.UNREADABLE:
                continue
            cell = (x + dx, y + dy)
            block = block_totals.get(cell, (0, 0, 0, 0, -1, -1))
            raw_tally = raw_tallies[cell]
            occupied = raw_tally[CellContent.OCCUPIED] + block[0]
            empty = raw_tally[CellContent.EMPTY] + block[1]
            if own_votes is None:
                own = raw_verdicts.get(cell, {}).get(shift)
                occupied -= own is CellContent.OCCUPIED
                empty -= own is CellContent.EMPTY
            else:
                local = own_votes.get(ScreenCell((x, y)))
                if local is not None:
                    occupied -= local.occupied
                    empty -= local.empty
            if occupied + empty < MIN_CHECK_PLACES or max(occupied, empty) < CELL_AGREEMENT * (
                occupied + empty
            ):
                continue
            overlap += 1
            agreed += (occupied > empty) == (seen is CellSeen.OCCUPIED)
        if overlap < MIN_SHAPE_OVERLAP or agreed >= SHAPE_AGREEMENT * overlap:
            kept[member] = shift
    return _rebuild_group_bounds(data, kept)


def _rebuild_group_bounds(data: Sequence[_ViewData], members: dict[int, Shift]) -> _Group:
    box: _Box | None = None
    edges: dict[Side, int] = {}
    for member, (dx, dy) in members.items():
        vbox = data[member].box
        if vbox is None:
            continue
        shifted = (vbox[0] + dx, vbox[1] + dy, vbox[2] + dx, vbox[3] + dy)
        if box is None:
            box = shifted
        else:
            box = (
                min(box[0], shifted[0]),
                min(box[1], shifted[1]),
                max(box[2], shifted[2]),
                max(box[3], shifted[3]),
            )
        for side, edge in data[member].edges.items():
            edges[side] = edge + (dx if side in _HORIZONTAL_SIDES else dy)
    return _Group(members, box, edges)


def _build_group(views: Sequence[View], data: Sequence[_ViewData], group: _Group) -> _BuiltGroup:
    newest_first = sorted(group.members, reverse=True)
    raw_verdicts = _raw_place_verdicts(views, group)
    block_totals = _block_cell_totals(views, group)
    raw_locked = _raw_locked_votes(views, group)
    all_cells = raw_verdicts.keys() | block_totals.keys() | raw_locked.keys()

    cell_vote_map: dict[_Cell, CellVotes] = {}
    cells: dict[_Cell, CellContent] = {}
    for cell in all_cells:
        raw_tally = Counter(
            verdict for verdict in raw_verdicts.get(cell, {}).values() if verdict is not None
        )
        block = block_totals.get(cell, (0, 0, 0, 0, -1, -1))
        occ = raw_tally[CellContent.OCCUPIED] + block[0]
        emp = raw_tally[CellContent.EMPTY] + block[1]
        r_lo, r_le, r_lat_lo, r_lat_le = raw_locked.get(cell, (0, 0, -1, -1))
        lo = r_lo + block[2]
        le = r_le + block[3]
        if occ or emp or lo or le:
            cell_vote_map[cell] = CellVotes(occ, emp, lo, le)
        settled = _settled_pair(occ, emp)
        if settled is not None:
            cells[cell] = CellContent.OCCUPIED if settled else CellContent.EMPTY

    reach = {
        (x + dx, y + dy)
        for member, (dx, dy) in group.members.items()
        for x, y in views[member].cells
    }
    left, top, right, bottom = _extent(reach)

    def to_world(cell: _Cell) -> WorldCell:
        return WorldCell((cell[0] - left, cell[1] - top))

    decided: list[tuple[frozenset[_Cell], list[_Seen]]] = []
    for cluster in _clusters(views, group, newest_first):
        footprint = _footprint(cluster)
        kept = any(_is_locked(item.unit) for item in cluster) or not _refuted(
            views, group, cluster, footprint
        )
        for cell in footprint:
            cells[cell] = CellContent.OCCUPIED if kept else CellContent.EMPTY
        if kept:
            decided.append((footprint, cluster))

    for cell in raw_locked.keys() | block_totals.keys():
        block = block_totals.get(cell, (0, 0, 0, 0, -1, -1))
        r_lo, r_le, r_lat_lo, r_lat_le = raw_locked.get(cell, (0, 0, -1, -1))
        lo = r_lo + block[2]
        le = r_le + block[3]
        if lo == 0 and le == 0:
            continue
        if lo > le:
            cells[cell] = CellContent.OCCUPIED
        elif le > lo:
            cells[cell] = CellContent.EMPTY
        else:
            lat_lo = max(r_lat_lo, block[4])
            lat_le = max(r_lat_le, block[5])
            cells[cell] = CellContent.OCCUPIED if lat_lo >= lat_le else CellContent.EMPTY

    found = [
        (footprint, cluster)
        for footprint, cluster in decided
        if all(cells.get(cell) is CellContent.OCCUPIED for cell in footprint)
    ]
    found.sort(key=lambda entry: min((y, x) for x, y in entry[0]))
    unit_cells = {
        to_world(cell): unit_id
        for unit_id, (footprint, _) in enumerate(found)
        for cell in footprint
    }
    units: dict[UnitId, MapUnit] = {}
    unit_votes: dict[UnitId, UnitVotes] = {}
    for unit_id, (footprint, cluster) in enumerate(found):
        map_unit, votes = _unit(views, group, cluster, footprint)
        units[unit_id] = map_unit
        unit_votes[unit_id] = votes

    width, height = right - left + 1, bottom - top + 1
    world_cells = {to_world(cell): content for cell, content in cells.items()}
    world_votes = {to_world(cell): count for cell, count in cell_vote_map.items()}
    uncertain: frozenset[WorldCell] = frozenset(
        cell
        for x in range(width)
        for y in range(height)
        if (cell := WorldCell((x, y))) not in world_cells
    )
    borders = {side for member in group.members for side in views[member].borders}
    frames = frozenset[int]().union(*(views[member].frames for member in group.members))
    judgment = MapJudgment(
        stage=next((views[m].stage for m in newest_first if views[m].stage is not None), None),
        turn=next((views[m].turn for m in newest_first if views[m].turn is not None), None),
        phase=next((views[m].phase for m in newest_first if views[m].phase is not None), None),
        columns=Axis(width, Side.LEFT in borders, Side.RIGHT in borders),
        rows=Axis(height, Side.TOP in borders, Side.BOTTOM in borders),
        cells=world_cells,
        uncertain=uncertain,
        unit_cells=unit_cells,
        units=units,
        frames=frames,
        cell_votes=world_votes,
        unit_votes=unit_votes,
    )
    norm_members = {member: (dx - left, dy - top) for member, (dx, dy) in group.members.items()}
    origins = {member: WorldCell(shift) for member, shift in norm_members.items()}
    norm_box = (0, 0, width - 1, height - 1)
    norm_edges = _view_edges(norm_box, frozenset(borders))
    member_boxes: dict[int, _Box] = {}
    for member, (dx, dy) in norm_members.items():
        vbox = data[member].box
        if vbox is not None:
            member_boxes[member] = (vbox[0] + dx, vbox[1] + dy, vbox[2] + dx, vbox[3] + dy)
    norm_group = _Group(norm_members, norm_box, norm_edges)
    return _BuiltGroup(
        view_group=ViewGroup(judgment, origins),
        group=norm_group,
        box=norm_box,
        edges=norm_edges,
        member_boxes=member_boxes,
        as_data=_prepare(as_view(judgment)),
    )


def _raw_locked_votes(
    views: Sequence[View], group: _Group
) -> dict[_Cell, tuple[int, int, int, int]]:
    """Return (locked_occ, locked_emp, latest_occ, latest_emp) from raw views."""
    readings: dict[_Cell, list[tuple[int, Shift, CellContent]]] = {}
    for member, shift in group.members.items():
        view = views[member]
        if view.cell_votes is not None:
            continue
        mark = view.mark
        if mark is not None and mark.empty and mark.cell in view.cells:
            cell = (mark.cell[0] + shift[0], mark.cell[1] + shift[1])
            readings.setdefault(cell, []).append((member, shift, CellContent.EMPTY))
        for unit in view.units:
            if _locked(unit):
                for cell in _cells_of(unit, shift):
                    readings.setdefault(cell, []).append((member, shift, CellContent.OCCUPIED))
    out: dict[_Cell, tuple[int, int, int, int]] = {}
    for cell, items in readings.items():
        places: dict[Shift, Counter[CellContent]] = {}
        newest: dict[Shift, int] = {}
        for member, shift, value in items:
            places.setdefault(shift, Counter())[value] += 1
            newest[shift] = max(newest.get(shift, member), member)
        lo = le = 0
        lat_lo = lat_le = -1
        for shift, count in places.items():
            verdict = _settled(count)
            if verdict is CellContent.OCCUPIED:
                lo += 1
                lat_lo = max(lat_lo, newest[shift])
            elif verdict is CellContent.EMPTY:
                le += 1
                lat_le = max(lat_le, newest[shift])
        if lo or le:
            out[cell] = (lo, le, lat_lo, lat_le)
    return out


@dataclass(frozen=True)
class _Seen:
    member: int
    shift: Shift
    unit: ViewUnit
    footprint: frozenset[_Cell]
    from_block: bool


def _clusters(
    views: Sequence[View], group: _Group, newest_first: Sequence[int]
) -> list[list[_Seen]]:
    """Return the unit readings in groups of overlapping footprints, the newest first."""
    clusters: list[list[_Seen]] = []
    for member in newest_first:
        view = views[member]
        dx, dy = group.members[member]
        from_block = view.cell_votes is not None
        for unit in view.units:
            item = _Seen(member, (dx, dy), unit, _cells_of(unit, (dx, dy)), from_block)
            touching = [
                cluster
                for cluster in clusters
                if any(item.footprint & other.footprint for other in cluster)
            ]
            merged = [item] + [other for cluster in touching for other in cluster]
            clusters = [cluster for cluster in clusters if all(cluster is not t for t in touching)]
            clusters.append(sorted(merged, key=lambda other: -other.member))
    return clusters


def _locked(unit: ViewUnit) -> bool:
    # A panel shows only the unit that a tap locked, and only a panel gives 'attackable'.
    return unit.attackable is not None


def _is_locked(unit: ViewUnit) -> bool:
    return _locked(unit) or (unit.votes is not None and unit.votes.locked > 0)


def _cells_of(unit: ViewUnit, shift: Shift) -> frozenset[_Cell]:
    x, y = unit.pos[0] + shift[0], unit.pos[1] + shift[1]
    width, height = unit.size
    return frozenset((x + i, y + j) for i in range(width) for j in range(height))


def _footprint(cluster: Sequence[_Seen]) -> frozenset[_Cell]:
    locked_items = [item for item in cluster if _is_locked(item.unit)]
    for readings in (locked_items, cluster):
        counts: Counter[frozenset[_Cell]] = Counter()
        latest: dict[frozenset[_Cell], int] = {}
        raw_places: dict[Shift, Counter[frozenset[_Cell]]] = {}
        raw_newest: dict[Shift, int] = {}
        for item in readings:
            if item.from_block and item.unit.votes is not None:
                weight = item.unit.votes.locked if readings is locked_items else item.unit.votes.seen
                if weight > 0:
                    counts[item.footprint] += weight
                    latest[item.footprint] = max(latest.get(item.footprint, item.member), item.member)
            else:
                raw_places.setdefault(item.shift, Counter())[item.footprint] += 1
                raw_newest[item.shift] = max(raw_newest.get(item.shift, item.member), item.member)
        for shift, place_count in raw_places.items():
            if (fp := _settled(place_count)) is not None:
                counts[fp] += 1
                latest[fp] = max(latest.get(fp, raw_newest[shift]), raw_newest[shift])
        if counts:
            return max(counts, key=lambda fp: (counts[fp], latest[fp]))
    return Counter(item.footprint for item in cluster).most_common(1)[0][0]


def _refuted_counts(
    views: Sequence[View], group: _Group, cluster: Sequence[_Seen], footprint: frozenset[_Cell]
) -> tuple[int, int]:
    """Return (seen_places, refuted_places) for the unit cluster."""
    readers = {item.member for item in cluster}
    x0, y0, x1, y1 = _extent(footprint)
    ring = [(x, y) for x in range(x0 - 1, x1 + 2) for y in range(y0 - 1, y1 + 2)]
    true_votes = 0
    false_votes = 0
    for item in cluster:
        if item.from_block and item.unit.votes is not None:
            true_votes += item.unit.votes.seen
            false_votes += item.unit.votes.refuted
    places: dict[Shift, Counter[bool]] = {}
    for member, (dx, dy) in group.members.items():
        view = views[member]
        if view.cell_votes is not None:
            if member in readers:
                continue
            cells = view.cells
            around = [cells.get(ScreenCell((x - dx, y - dy))) for x, y in ring]
            if any(seen is None or seen is CellSeen.UNREADABLE for seen in around):
                continue
            if all(cells[ScreenCell((x - dx, y - dy))] is CellSeen.EMPTY for x, y in footprint):
                empties = [
                    view.cell_votes[ScreenCell((x - dx, y - dy))].empty
                    for x, y in footprint
                    if ScreenCell((x - dx, y - dy)) in view.cell_votes
                ]
                false_votes += min(empties) if empties else 1
            continue
        if member in readers:
            places.setdefault((dx, dy), Counter())[True] += 1
            continue
        cells = view.cells
        around = [cells.get(ScreenCell((x - dx, y - dy))) for x, y in ring]
        if any(seen is None or seen is CellSeen.UNREADABLE for seen in around):
            continue
        if all(cells[ScreenCell((x - dx, y - dy))] is CellSeen.EMPTY for x, y in footprint):
            places.setdefault((dx, dy), Counter())[False] += 1
    for count in places.values():
        verdict = _settled(count)
        if verdict is True:
            true_votes += 1
        elif verdict is False:
            false_votes += 1
    return true_votes, false_votes


def _refuted(
    views: Sequence[View], group: _Group, cluster: Sequence[_Seen], footprint: frozenset[_Cell]
) -> bool:
    """Return True when more camera places see the footprint as empty than places read the
    unit."""
    seen_places, refuted_places = _refuted_counts(views, group, cluster, footprint)
    return refuted_places > seen_places


def _unit_bool_counts(
    cluster: Sequence[_Seen],
    *,
    locked_only: bool,
    attr: str,
) -> tuple[int, int, int, int]:
    """Return (true_count, false_count, latest_true, latest_false)."""
    true_count = false_count = 0
    latest_true = latest_false = -1
    raw_places: dict[Shift, Counter[bool]] = {}
    raw_newest: dict[Shift, int] = {}
    for item in cluster:
        if locked_only and not _is_locked(item.unit):
            continue
        if item.from_block and item.unit.votes is not None:
            uv = item.unit.votes
            if attr == "controllable":
                tc = uv.locked_controllable_true if locked_only else uv.controllable_true
                fc = uv.locked_controllable_false if locked_only else uv.controllable_false
            else:
                tc, fc = uv.attackable_true, uv.attackable_false
            true_count += tc
            false_count += fc
            if tc > 0:
                latest_true = max(latest_true, item.member)
            if fc > 0:
                latest_false = max(latest_false, item.member)
            continue
        value = item.unit.controllable if attr == "controllable" else item.unit.attackable
        if value is not None:
            raw_places.setdefault(item.shift, Counter())[value] += 1
            raw_newest[item.shift] = max(raw_newest.get(item.shift, item.member), item.member)
    for shift, count in raw_places.items():
        verdict = _settled(count)
        if verdict is True:
            true_count += 1
            latest_true = max(latest_true, raw_newest[shift])
        elif verdict is False:
            false_count += 1
            latest_false = max(latest_false, raw_newest[shift])
    return true_count, false_count, latest_true, latest_false


def _pick_bool(counts: tuple[int, int, int, int]) -> bool | None:
    tc, fc, lat_t, lat_f = counts
    if tc == 0 and fc == 0:
        return None
    if tc > fc:
        return True
    if fc > tc:
        return False
    return lat_t >= lat_f


def _unit(
    views: Sequence[View], group: _Group, cluster: Sequence[_Seen], footprint: frozenset[_Cell]
) -> tuple[MapUnit, UnitVotes]:
    seen_places, refuted_places = _refuted_counts(views, group, cluster, footprint)
    locked_places = _count_locked_places(cluster)
    lct, lcf, lat_lct, lat_lcf = _unit_bool_counts(
        cluster, locked_only=True, attr="controllable"
    )
    ct, cf, lat_ct, lat_cf = _unit_bool_counts(
        cluster, locked_only=False, attr="controllable"
    )
    at, af, lat_at, lat_af = _unit_bool_counts(
        cluster, locked_only=True, attr="attackable"
    )
    controllable = _pick_bool((lct, lcf, lat_lct, lat_lcf))
    if controllable is None:
        controllable = _pick_bool((ct, cf, lat_ct, lat_cf))
    attackable = _pick_bool((at, af, lat_at, lat_af))
    locked_items = [item for item in cluster if _is_locked(item.unit)]
    brief = next(
        (
            item.unit.brief
            for item in locked_items
            if item.unit.brief is not None and item.unit.attackable == attackable
        ),
        None,
    )
    votes = UnitVotes(
        seen=seen_places,
        refuted=refuted_places,
        locked=locked_places,
        controllable_true=ct,
        controllable_false=cf,
        locked_controllable_true=lct,
        locked_controllable_false=lcf,
        attackable_true=at,
        attackable_false=af,
    )
    return MapUnit(controllable, attackable, brief), votes


def _count_locked_places(cluster: Sequence[_Seen]) -> int:
    total = 0
    raw_shifts: set[Shift] = set()
    for item in cluster:
        if not _is_locked(item.unit):
            continue
        if item.from_block and item.unit.votes is not None:
            total += item.unit.votes.locked
        else:
            raw_shifts.add(item.shift)
    return total + len(raw_shifts)


def _detect_conflicts(
    views: Sequence[View], data: Sequence[_ViewData], built: Sequence[_BuiltGroup]
) -> list[Conflict]:
    conflicts: list[Conflict] = []
    for idx_a in range(len(built)):
        ga = built[idx_a]
        for idx_b in range(idx_a + 1, len(built)):
            gb = built[idx_b]
            shift, by_mark = _conflict_alignment(data, ga, gb)
            if shift is None:
                continue
            if _borders_hold(ga.group, gb.group, shift):
                continue
            conflicts.extend(_side_conflicts(views, data, idx_a, ga, idx_b, gb, shift, by_mark))
    return conflicts


def _conflict_alignment(
    data: Sequence[_ViewData], ga: _BuiltGroup, gb: _BuiltGroup
) -> tuple[Shift | None, bool]:
    # Check mark alignment first.
    marked_a = [m for m in ga.group.members if data[m].mark is not None]
    marked_b = [m for m in gb.group.members if data[m].mark is not None]
    if marked_a and marked_b:
        shifts: set[Shift] = set()
        for ma in marked_a:
            mark_a = data[ma].mark
            assert mark_a is not None
            ax, ay = ga.group.members[ma]
            for mb in marked_b:
                mark_b = data[mb].mark
                assert mark_b is not None
                bx, by = gb.group.members[mb]
                pair = (mark_a.cell[0] - mark_b.cell[0], mark_a.cell[1] - mark_b.cell[1])
                shifts.add((ax + pair[0] - bx, ay + pair[1] - by))
        if len(shifts) == 1:
            (shift,) = shifts
            overlap, agreed, _ = _compare(ga.as_data.readable, gb.as_data.readable, shift)
            if not overlap or agreed / overlap >= JOIN_AGREEMENT:
                return shift, True
    shape_shift = _best_shape(ga.as_data, gb.as_data)
    if shape_shift is not None:
        return shape_shift, False
    return None, False


def _side_conflicts(
    views: Sequence[View],
    data: Sequence[_ViewData],
    idx_a: int,
    ga: _BuiltGroup,
    idx_b: int,
    gb: _BuiltGroup,
    shift: Shift,
    by_mark: bool,
) -> list[Conflict]:
    sx, sy = shift
    out: list[Conflict] = []
    for side in Side:
        delta = sx if side in _HORIZONTAL_SIDES else sy
        edge_a = ga.edges.get(side)
        raw_edge_b = gb.edges.get(side)
        edge_b = None if raw_edge_b is None else raw_edge_b + delta
        off_a: set[int] = set()
        off_b: set[int] = set()
        if edge_a is not None and edge_b is not None:
            if edge_a == edge_b:
                continue
            off_a.update(m for m in ga.group.members if side in data[m].edges)
            off_b.update(m for m in gb.group.members if side in data[m].edges)
            off_a.update(
                m for m, box in ga.member_boxes.items() if _exceeds(box, side, edge_b)
            )
            off_b.update(
                m for m, box in gb.member_boxes.items() if _exceeds(_shift_box(box, sx, sy), side, edge_a)
            )
        elif edge_a is not None:
            off_b.update(
                m for m, box in gb.member_boxes.items() if _exceeds(_shift_box(box, sx, sy), side, edge_a)
            )
            if not off_b:
                continue
            off_a.update(m for m in ga.group.members if side in data[m].edges)
        elif edge_b is not None:
            off_a.update(
                m for m, box in ga.member_boxes.items() if _exceeds(box, side, edge_b)
            )
            if not off_a:
                continue
            off_b.update(m for m in gb.group.members if side in data[m].edges)
        else:
            continue
        frames_a = frozenset[int]().union(*(views[m].frames for m in off_a))
        frames_b = frozenset[int]().union(*(views[m].frames for m in off_b))
        out.append(
            Conflict(
                group_a=idx_a,
                group_b=idx_b,
                side=side,
                shift=shift,
                views_a=frozenset(off_a),
                views_b=frozenset(off_b),
                frames_a=frames_a,
                frames_b=frames_b,
                edge_a=edge_a,
                edge_b=edge_b,
                by_mark=by_mark,
            )
        )
    return out


def _shift_box(box: _Box, sx: int, sy: int) -> _Box:
    return (box[0] + sx, box[1] + sy, box[2] + sx, box[3] + sy)


def _exceeds(box: _Box, side: Side, limit: int) -> bool:
    if side is Side.LEFT:
        return box[0] < limit
    if side is Side.RIGHT:
        return box[2] > limit
    if side is Side.TOP:
        return box[1] < limit
    return box[3] > limit
