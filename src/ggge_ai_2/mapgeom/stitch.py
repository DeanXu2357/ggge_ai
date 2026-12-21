from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from ggge_ai_2.mapgeom.contract import (
    Axis,
    CellContent,
    CellSeen,
    MapCell,
    MapJudgment,
    MapUnit,
    Side,
    TapTarget,
    View,
    ViewCell,
    ViewUnit,
)

# A shift (dx, dy) moves a cell (x, y) of one frame to (x + dx, y + dy) of another frame.
Shift = tuple[int, int]
# A cell in the frame of the first view of a group.
_Cell = tuple[int, int]

MIN_SHAPE_OVERLAP = 12
MIN_SHAPE_OCCUPIED = 2
SHAPE_AGREEMENT = 0.9
MIN_CHECK_PLACES = 2
JOIN_AGREEMENT = 0.8
CELL_AGREEMENT = 2 / 3

_CONTENT = {CellSeen.OCCUPIED: CellContent.OCCUPIED, CellSeen.EMPTY: CellContent.EMPTY}


@dataclass
class _Group:
    members: dict[int, Shift]


class StitchMapGeometry:
    """Join views by a shared tap, a common map border on both axes, or the shape of the
    occupied cells, in this order. A view knows the cell of a tap by its mark or by a target.
    The brief of a unit is not join evidence: generic enemies share every value of the brief.

    The lattice of one view is either all right or all wrong, so a view is trusted inside
    itself. Only the shift between two views needs evidence, and the map borders limit
    every shift. A view that disagrees with the other camera places after the joins has a
    wrong shift, and the judgment leaves it out.

    The readings vote by camera place. A lock or a tap mark shows its unit or its cell
    directly, so it outweighs every other reading of that unit or cell.
    """

    def judge(self, views: Sequence[View]) -> MapJudgment | None:
        group = _placed_group(views)
        if group is None:
            return None
        last = len(views) - 1
        newest_first = sorted(group.members, reverse=True)
        verdicts = _place_verdicts(views, group)
        cells: dict[_Cell, CellContent] = {}
        for cell, places in verdicts.items():
            votes = Counter(verdict for verdict in places.values() if verdict is not None)
            if (content := _settled(votes)) is not None:
                cells[cell] = content
        reach = {
            (x + dx, y + dy)
            for member, (dx, dy) in group.members.items()
            for x, y in views[member].cells
        }
        left, top, right, bottom = _extent(reach)

        def to_map(cell: _Cell) -> MapCell:
            return (cell[0] - left, cell[1] - top)

        decided: list[tuple[frozenset[_Cell], list[_Seen]]] = []
        for cluster in _clusters(views, group, newest_first):
            footprint = _footprint(cluster)
            kept = any(_locked(item.unit) for item in cluster) or not _refuted(
                views, group, cluster, footprint
            )
            for cell in footprint:
                cells[cell] = CellContent.OCCUPIED if kept else CellContent.EMPTY
            if kept:
                decided.append((footprint, cluster))
        cells.update(_locked_cells(views, group))
        found = [
            (footprint, cluster)
            for footprint, cluster in decided
            if all(cells.get(cell) is CellContent.OCCUPIED for cell in footprint)
        ]
        found.sort(key=lambda entry: min((y, x) for x, y in entry[0]))
        unit_cells = {
            to_map(cell): unit_id
            for unit_id, (footprint, _) in enumerate(found)
            for cell in footprint
        }
        units = {unit_id: _unit(cluster) for unit_id, (_, cluster) in enumerate(found)}
        width, height = right - left + 1, bottom - top + 1
        map_cells = {to_map(cell): content for cell, content in cells.items()}
        uncertain = frozenset(
            (x, y) for x in range(width) for y in range(height) if (x, y) not in map_cells
        )
        borders = {side for member in group.members for side in views[member].borders}
        current = (
            frozenset(
                to_map((x + group.members[last][0], y + group.members[last][1]))
                for x, y in views[last].cells
            )
            if last in group.members
            else None
        )
        return MapJudgment(
            stage=next((views[m].stage for m in newest_first if views[m].stage is not None), None),
            turn=next((views[m].turn for m in newest_first if views[m].turn is not None), None),
            phase=next((views[m].phase for m in newest_first if views[m].phase is not None), None),
            columns=Axis(width, Side.LEFT in borders, Side.RIGHT in borders),
            rows=Axis(height, Side.TOP in borders, Side.BOTTOM in borders),
            cells=map_cells,
            uncertain=uncertain,
            unit_cells=unit_cells,
            units=units,
            current=current,
        )

    def placement(self, views: Sequence[View]) -> dict[int, Shift]:
        """Return the shift from view cells to map cells of each view in the group that
        'judge' outputs, by the index of the view."""
        group = _placed_group(views)
        if group is None:
            return {}
        reach = {
            (x + dx, y + dy)
            for member, (dx, dy) in group.members.items()
            for x, y in views[member].cells
        }
        left, top, _right, _bottom = _extent(reach)
        return {member: (dx - left, dy - top) for member, (dx, dy) in group.members.items()}

    def locate(self, judgment: MapJudgment, view: View, marked: MapCell | None) -> Shift | None:
        if not judgment.complete():
            raise ValueError("locate needs a finished map")
        if not view.cells:
            return None
        whole = _map_view(judgment)
        if marked is not None and view.tap_mark is not None:
            whole = replace(whole, tap_targets=(TapTarget(marked, view.tap_mark.tap),))
        return _join((whole, view), _Group({0: (0, 0)}), 0, _Group({1: (0, 0)}), 1)


def _map_view(judgment: MapJudgment) -> View:
    """Return the finished map as one view, so that the rules of a join apply to it."""
    seen = {content: cell_seen for cell_seen, content in _CONTENT.items()}
    return View(
        judgment.stage,
        judgment.turn,
        judgment.phase,
        {cell: seen[content] for cell, content in judgment.cells.items()},
        frozenset(Side),
        (),
        None,
    )


def _output_group(views: Sequence[View]) -> _Group | None:
    if not views:
        return None
    owner = list(range(len(views)))
    groups = {index: _Group({index: (0, 0)}) for index in range(len(views))}
    taps = [_tap_cells(view).keys() for view in views]
    for new in range(1, len(views)):
        if not views[new].cells:
            continue
        # The units of a newer view can repeat and fit at a wrong shift, but a tap that two
        # views share gives the shift of one cell. So a shared tap joins first (run
        # 20261221-062457, frames 2756798 to 2756953).
        for taps_only in (True, False):
            for old in range(new - 1, -1, -1):
                if owner[old] == owner[new] or not views[old].cells:
                    continue
                if taps_only and not taps[old] & taps[new]:
                    continue
                shift = _join(views, groups[owner[old]], old, groups[owner[new]], new, taps_only)
                if shift is None:
                    continue
                absorbed = groups.pop(owner[new])
                kept = groups[owner[old]]
                for member, (x, y) in absorbed.members.items():
                    kept.members[member] = (x + shift[0], y + shift[1])
                    owner[member] = owner[old]

    last = len(views) - 1
    # The rules below pick the group to output. The contract leaves the choice open.
    # - Output the group of the last view when other views joined it.
    # - When the last view joined no other view, output the group of the newest
    #   earlier view, and mark the range of the current view as unknown.
    # - When there is only one view, output that view alone.
    group = groups[owner[last]]
    if len(group.members) == 1 and last > 0:
        group = groups[owner[last - 1]]
    if not any(views[member].cells for member in group.members):
        return None
    return group


def _join(
    views: Sequence[View],
    old_group: _Group,
    old: int,
    new_group: _Group,
    new: int,
    taps_only: bool = False,
) -> Shift | None:
    """Return the shift from the frame of the new group to the frame of the old group."""

    def group_shift(pair: Shift) -> Shift:
        old_x, old_y = old_group.members[old]
        new_x, new_y = new_group.members[new]
        return (old_x + pair[0] - new_x, old_y + pair[1] - new_y)

    def fits(pair: Shift, agreement: float) -> bool:
        overlap, agreed, _ = _compare(views[old], views[new], pair)
        if overlap and agreed / overlap < agreement:
            return False
        return _borders_hold(_placed(views, old_group, new_group, group_shift(pair)))

    old_view, new_view = views[old], views[new]
    old_taps, new_taps = _tap_cells(old_view), _tap_cells(new_view)
    tap_pairs = {
        (old_taps[tap][0] - new_taps[tap][0], old_taps[tap][1] - new_taps[tap][1])
        for tap in old_taps.keys() & new_taps.keys()
    }
    # Two taps that give two different shifts mean that the planner gave a mark the wrong
    # tap, so no tap joins the two views.
    if len(tap_pairs) == 1:
        (pair,) = tap_pairs
        if fits(pair, JOIN_AGREEMENT):
            return group_shift(pair)
    if taps_only:
        return None

    border_shift = _border_shift(views, old_group, new_group)
    if border_shift is not None:
        old_x, old_y = old_group.members[old]
        new_x, new_y = new_group.members[new]
        pair = (border_shift[0] - old_x + new_x, border_shift[1] - old_y + new_y)
        if fits(pair, JOIN_AGREEMENT):
            return border_shift

    shape_fits = [
        pair for pair in _shape_candidates(old_view, new_view) if fits(pair, SHAPE_AGREEMENT)
    ]
    strongest = _strongest(old_view, new_view, shape_fits)
    return None if strongest is None else group_shift(strongest)


def _tap_cells(view: View) -> dict[int, ViewCell]:
    """Return the cell of each tap that the view knows, by the number of the tap."""
    cells = {target.tap: target.cell for target in view.tap_targets}
    if view.tap_mark is not None:
        cells[view.tap_mark.tap] = view.tap_mark.cell
    return cells


def _border_shift(views: Sequence[View], old_group: _Group, new_group: _Group) -> Shift | None:
    """Return the shift of the new group when the two groups show a common border on each
    axis. Return None when an axis has no common border.
    """
    old_edges = _edges(views, old_group)
    new_edges = _edges(views, new_group)

    def common(sides: tuple[Side, Side]) -> int | None:
        return next(
            (
                old_edges[side] - new_edges[side]
                for side in sides
                if side in old_edges and side in new_edges
            ),
            None,
        )

    x, y = common((Side.LEFT, Side.RIGHT)), common((Side.TOP, Side.BOTTOM))
    return None if x is None or y is None else (x, y)


def _edges(views: Sequence[View], group: _Group) -> dict[Side, int]:
    edges: dict[Side, int] = {}
    for member, (dx, dy) in group.members.items():
        x0, y0, x1, y1 = _extent(views[member].cells)
        sides = {Side.LEFT: x0 + dx, Side.TOP: y0 + dy, Side.RIGHT: x1 + dx, Side.BOTTOM: y1 + dy}
        for side in views[member].borders:
            edges[side] = sides[side]
    return edges


def _strongest(old: View, new: View, pairs: Sequence[Shift]) -> Shift | None:
    # Evenly spaced units let several shifts fit two views of one camera place. A
    # demand for one fitting shift drops the true shift, and the join then takes an
    # older view at a wrong shift. So the shift with the most agreeing occupied cells
    # wins, then the shift with the highest agreement. A tie gives no join.
    def evidence(pair: Shift) -> tuple[int, float]:
        overlap, agreed, occupied = _compare(old, new, pair)
        return occupied, agreed / overlap

    ranked = sorted(((evidence(pair), pair) for pair in pairs), reverse=True)
    if not ranked or (len(ranked) > 1 and ranked[0][0] == ranked[1][0]):
        return None
    return ranked[0][1]


def _shape_candidates(old: View, new: View) -> list[Shift]:
    old_x0, old_y0, old_x1, old_y1 = _extent(old.cells)
    new_x0, new_y0, new_x1, new_y1 = _extent(new.cells)
    candidates: list[Shift] = []
    for dx in range(old_x0 - new_x1, old_x1 - new_x0 + 1):
        for dy in range(old_y0 - new_y1, old_y1 - new_y0 + 1):
            overlap, agreed, occupied = _compare(old, new, (dx, dy))
            if (
                overlap >= MIN_SHAPE_OVERLAP
                and occupied >= MIN_SHAPE_OCCUPIED
                and agreed / overlap >= SHAPE_AGREEMENT
            ):
                candidates.append((dx, dy))
    return candidates


def _compare(old: View, new: View, shift: Shift) -> tuple[int, int, int]:
    """Return the overlap, the agreeing cells and the agreeing occupied cells.

    Only cells that both views read as occupied or empty count.
    """
    overlap = agreed = occupied = 0
    for (x, y), seen in new.cells.items():
        if seen is CellSeen.UNREADABLE:
            continue
        other = old.cells.get((x + shift[0], y + shift[1]))
        if other is None or other is CellSeen.UNREADABLE:
            continue
        overlap += 1
        if other is seen:
            agreed += 1
            if seen is CellSeen.OCCUPIED:
                occupied += 1
    return overlap, agreed, occupied


def _placed(
    views: Sequence[View], old_group: _Group, new_group: _Group, shift: Shift
) -> Iterable[tuple[View, Shift]]:
    for member, place in old_group.members.items():
        yield views[member], place
    for member, (x, y) in new_group.members.items():
        yield views[member], (x + shift[0], y + shift[1])


def _borders_hold(placed: Iterable[tuple[View, Shift]]) -> bool:
    """Return False when a placed view reaches past a border that another view shows."""
    edges: dict[Side, set[int]] = {side: set() for side in Side}
    boxes: list[tuple[int, int, int, int]] = []
    for view, (dx, dy) in placed:
        x0, y0, x1, y1 = _extent(view.cells)
        box = (x0 + dx, y0 + dy, x1 + dx, y1 + dy)
        boxes.append(box)
        sides = {Side.LEFT: box[0], Side.TOP: box[1], Side.RIGHT: box[2], Side.BOTTOM: box[3]}
        for side in view.borders:
            edges[side].add(sides[side])
    if any(len(found) > 1 for found in edges.values()):
        return False
    left = min(box[0] for box in boxes)
    top = min(box[1] for box in boxes)
    right = max(box[2] for box in boxes)
    bottom = max(box[3] for box in boxes)
    return (
        all(edge <= top for edge in edges[Side.TOP])
        and all(edge >= bottom for edge in edges[Side.BOTTOM])
        and all(edge <= left for edge in edges[Side.LEFT])
        and all(edge >= right for edge in edges[Side.RIGHT])
    )


def _extent(cells: Iterable[tuple[int, int]]) -> tuple[int, int, int, int]:
    xs, ys = zip(*cells, strict=True)
    return min(xs), min(ys), max(xs), max(ys)


def _settled[T](count: Counter[T]) -> T | None:
    if not count:
        return None
    content, agreed = count.most_common(1)[0]
    return content if agreed / count.total() >= CELL_AGREEMENT else None


def _vote[T](readings: Iterable[tuple[int, Shift, T | None]]) -> T | None:
    """Return the value that the most camera places read, from (view index, shift, value).

    The views of one camera place give one vote, so that the still frames of a tap cannot
    outweigh the other places. A place votes for the value of 'CELL_AGREEMENT' of its views
    or more. A tie goes to the place of the newest view.
    """
    places: dict[Shift, Counter[T]] = {}
    newest: dict[Shift, int] = {}
    for member, shift, value in readings:
        if value is not None:
            places.setdefault(shift, Counter())[value] += 1
            newest[shift] = max(newest.get(shift, member), member)
    tally: Counter[T] = Counter()
    latest: dict[T, int] = {}
    for shift, count in places.items():
        if (value := _settled(count)) is not None:
            tally[value] += 1
            latest[value] = max(latest.get(value, newest[shift]), newest[shift])
    if not tally:
        return None
    return max(tally, key=lambda value: (tally[value], latest[value]))


def _place_verdicts(
    views: Sequence[View], group: _Group
) -> dict[_Cell, dict[Shift, CellContent | None]]:
    """Return the content that each camera place reads on each cell of the group. A place
    whose views disagree reads None."""
    counts: dict[_Cell, dict[Shift, Counter[CellContent]]] = {}
    for member, shift in group.members.items():
        dx, dy = shift
        for (x, y), seen in views[member].cells.items():
            if seen is not CellSeen.UNREADABLE:
                place = counts.setdefault((x + dx, y + dy), {})
                place.setdefault(shift, Counter())[_CONTENT[seen]] += 1
    return {
        cell: {shift: _settled(count) for shift, count in places.items()}
        for cell, places in counts.items()
    }


def _placed_group(views: Sequence[View]) -> _Group | None:
    group = _output_group(views)
    if group is None:
        return None
    group = _consistent(views, group)
    return group if group.members else None


def _consistent(views: Sequence[View], group: _Group) -> _Group:
    """Leave out each view that agrees with the other camera places less than a shape join
    demands. The join put such a view at a wrong shift, so its locks are void too.

    A cell counts only when 'MIN_CHECK_PLACES' other places read it, because two places
    that disagree do not tell which place is wrong.
    """
    verdicts = _place_verdicts(views, group)
    tallies = {
        cell: Counter(verdict for verdict in places.values() if verdict is not None)
        for cell, places in verdicts.items()
    }
    kept: dict[int, Shift] = {}
    for member, shift in group.members.items():
        dx, dy = shift
        overlap = agreed = 0
        for (x, y), seen in views[member].cells.items():
            if seen is CellSeen.UNREADABLE:
                continue
            cell = (x + dx, y + dy)
            own = verdicts[cell][shift]
            occupied = tallies[cell][CellContent.OCCUPIED] - (own is CellContent.OCCUPIED)
            empty = tallies[cell][CellContent.EMPTY] - (own is CellContent.EMPTY)
            if occupied + empty < MIN_CHECK_PLACES or max(occupied, empty) < CELL_AGREEMENT * (
                occupied + empty
            ):
                continue
            overlap += 1
            agreed += (occupied > empty) == (seen is CellSeen.OCCUPIED)
        if overlap < MIN_SHAPE_OVERLAP or agreed >= SHAPE_AGREEMENT * overlap:
            kept[member] = shift
    return _Group(kept)


@dataclass(frozen=True)
class _Seen:
    member: int
    shift: Shift
    unit: ViewUnit
    footprint: frozenset[_Cell]


def _clusters(
    views: Sequence[View], group: _Group, newest_first: Sequence[int]
) -> list[list[_Seen]]:
    """Return the unit readings in groups of overlapping footprints, the newest first."""
    clusters: list[list[_Seen]] = []
    for member in newest_first:
        dx, dy = group.members[member]
        for unit in views[member].units:
            item = _Seen(member, (dx, dy), unit, _cells_of(unit, (dx, dy)))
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


def _cells_of(unit: ViewUnit, shift: Shift) -> frozenset[_Cell]:
    x, y = unit.pos[0] + shift[0], unit.pos[1] + shift[1]
    width, height = unit.size
    return frozenset((x + i, y + j) for i in range(width) for j in range(height))


def _footprint(cluster: Sequence[_Seen]) -> frozenset[_Cell]:
    for readings in ([item for item in cluster if _locked(item.unit)], cluster):
        footprint = _vote((item.member, item.shift, item.footprint) for item in readings)
        if footprint is not None:
            return footprint
    return Counter(item.footprint for item in cluster).most_common(1)[0][0]


def _refuted(
    views: Sequence[View], group: _Group, cluster: Sequence[_Seen], footprint: frozenset[_Cell]
) -> bool:
    """Return True when more camera places see the footprint as empty than places read the
    unit. A view misses a unit on the edge of the frame, so only a view that reads every
    cell around the footprint counts against the unit."""
    readers = {item.member for item in cluster}
    x0, y0, x1, y1 = _extent(footprint)
    ring = [(x, y) for x in range(x0 - 1, x1 + 2) for y in range(y0 - 1, y1 + 2)]
    places: dict[Shift, Counter[bool]] = {}
    for member, (dx, dy) in group.members.items():
        if member in readers:
            places.setdefault((dx, dy), Counter())[True] += 1
            continue
        cells = views[member].cells
        around = [cells.get((x - dx, y - dy)) for x, y in ring]
        if any(seen is None or seen is CellSeen.UNREADABLE for seen in around):
            continue
        if all(cells[(x - dx, y - dy)] is CellSeen.EMPTY for x, y in footprint):
            places.setdefault((dx, dy), Counter())[False] += 1
    tally = Counter(
        verdict for count in places.values() if (verdict := _settled(count)) is not None
    )
    return tally[False] > tally[True]


def _locked_cells(views: Sequence[View], group: _Group) -> dict[_Cell, CellContent]:
    """Return the content of each cell that a lock or a tap mark shows. The mark shows only
    on a cell without a unit, and a lock only on a unit, so both outweigh every other
    reading of the cell. A tap target is no reading of its cell."""
    readings: dict[_Cell, list[tuple[int, Shift, CellContent]]] = {}
    for member, shift in group.members.items():
        view = views[member]
        mark = view.tap_mark
        if mark is not None and mark.cell in view.cells:
            cell = (mark.cell[0] + shift[0], mark.cell[1] + shift[1])
            readings.setdefault(cell, []).append((member, shift, CellContent.EMPTY))
        for unit in view.units:
            if _locked(unit):
                for cell in _cells_of(unit, shift):
                    readings.setdefault(cell, []).append((member, shift, CellContent.OCCUPIED))
    return {
        cell: content for cell, votes in readings.items() if (content := _vote(votes)) is not None
    }


def _unit(cluster: Sequence[_Seen]) -> MapUnit:
    locked = [item for item in cluster if _locked(item.unit)]
    controllable = _vote((item.member, item.shift, item.unit.controllable) for item in locked)
    if controllable is None:
        controllable = _vote((item.member, item.shift, item.unit.controllable) for item in cluster)
    attackable = _vote((item.member, item.shift, item.unit.attackable) for item in locked)
    brief = next(
        (
            item.unit.brief
            for item in locked
            if item.unit.brief is not None and item.unit.attackable == attackable
        ),
        None,
    )
    return MapUnit(controllable, attackable, brief)
