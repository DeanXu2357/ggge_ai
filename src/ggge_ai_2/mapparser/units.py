from __future__ import annotations

import functools
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.mapparser.contract import CellReading, Rect, ScreenPoint
from ggge_ai_2.mapparser.lattice import Lattice, LatticeCell, ridge
from ggge_ai_2.mapparser.markers import enemy_move_range
from ggge_ai_2.mapparser.rings import (
    RING_DEPTH,
    Ring,
    RingImage,
    clear_red,
    find_rings,
    hidden_arc_matches,
    ring_image,
    sample,
)
from ggge_ai_2.mapparser.topview import CELL, TopView, outside

TEMPLATES = Path(__file__).resolve().parents[3] / "assets" / "templates" / "mapparser"
CHEVRON_TEMPLATE = TEMPLATES / "chevron.png"
CHEVRON_ZONE = TEMPLATES / "chevron_zone.png"
HUD_MARGIN = 8

# In cells of the top view. The walk goes up from the middle of a hidden ring through
# the body in front of it, in steps, while the body keeps the color at the ring.
BODY_SPAN = (0.4, 0.6)
BODY_REFERENCE = (0.15, 0.25)
BODY_STEP = 0.1
BODY_GAP = 0.25
BODY_COLOR = 40
BODY_SHARE = 0.5
# A body that reaches into this share of a row covers the row: the top view draws a
# raised body higher than its cells.
BODY_REACH = 0.25

LINE_RIDGE = 20
LINE_NEAR = 5
TOP_SPAN = np.linspace(0.35, 0.65, 7)
SIDE_SPAN = np.linspace(0.35, 0.85, 9)
LINE_VISIBLE = 0.5
TOP_HIDDEN = 0.5
TOP_ARC = 0.5
SIDE_SHOWN = 0.4
SIDE_CLEAR = 0.7
# A body in front hides the middle of a wide ring, and with it the interior grid lines
# of its footprint. When those grid lines show clearly, the ring ends belong to separate
# objects or background wreckage rather than one large unit (map20261112-1, -3; run
# 20261130-191119).
MIDDLE_SPAN = np.linspace(-0.25, -0.02, 9)
MIDDLE_LINE_OFF = 0.5
INTERIOR_LINE_OFF = 0.75

# The templates show the chevron at this cell width, measured at the top edge of the footprint.
# The chevron grows in step with the cells: on the test phone, at cell widths of 90 to 280
# pixels, it is 1.00 to 1.02 times the scaled template (#140).
CHEVRON_PITCH = 114.0
# The search uses one scale in each band of rows where the cell width grows by at most this
# share.
CHEVRON_BAND = 0.02
CHEVRON_WHITE = 150
CHEVRON_SCORE = 0.75
# A place counts as without a chevron only when no place of the moving V matches, also the
# low places where the role icon hides most of the V.
CHEVRON_ABSENT = 0.6
# In cells. The chevron moves down CHEVRON_TRAVEL and back up.
CHEVRON_TRAVEL = 0.21
CHEVRON_STEP = 0.02
CHEVRON_GAP = 0.026
# Low in its move, the role icon hides most of the V, and the rest of the V matches the white
# parts of unit bodies (#140). Only a place that shows this share of the V tells a chevron.
CHEVRON_TELLING = 0.55
CHEVRON_SPACING = 0.5
# The chevron center is about half a cell above the top edge of the footprint, and at
# the middle of the footprint width. The bounds are in cells.
CHEVRON_ACROSS = 0.35
CHEVRON_RISE = (0.3, 0.8)

# The selection circle lies on the ground around the selected unit. In footprint widths,
# its center is this far above the bottom edge, and the radii cover its glow. The angles
# keep to the two sides, because the sprite hides the top and the ring lies at the bottom.
# The rise comes from the brightest ring on 17 frames with a selected enemy: the ring
# centers 0.46 cells below the top edge of the cell (run 20261115-213514).
CIRCLE_RISE = 0.54
CIRCLE_RADII = (0.55, 0.62, 0.69)
CIRCLE_ANGLES = np.radians(np.linspace(-60.0, 40.0, 11))
GLOW_HUE = (95, 118)
GLOW_SATURATION = 25
GLOW_VALUE = 225
CIRCLE_SIDE = 0.4
CIRCLE_ON = 0.5
# A tap on an enemy unit while no unit of the player is selected draws a red circle around
# the enemy. The red tint of the enemy's move range is darker than the glow of the circle.
RED_GLOW_HUES = ((0, 10), (165, 179))
RED_GLOW_SATURATION = 25
RED_GLOW_VALUE = 240
# On dark ground the translucent circle is darker than RED_GLOW_VALUE. There its saturation
# is 98 to 140, and the tint of the move range has 245 (run 20261224-015614).
DIM_GLOW_SATURATION = (80, 160)
DIM_GLOW_VALUE = 170
# The circle is dashed and the sprite hides part of it, so a circle is fitted to the glow
# around each cell. Bounds in cells, from 24 frames with a selected enemy of one cell and
# 3556 other cells (ruled frames and run 20261115-213514): the circle of a selected enemy
# has a radius of 0.626 to 0.636, a center within 0.09 of the expected center, and glow in
# at least 5 of the 6 sectors on each side. Another cell with a radius in the bounds shows
# glow in at most 3 sectors on a side.
RED_RING_WINDOW = (0.45, 0.80)
RED_RING_INLIER = 3.0
RED_RING_CENTER_OFF = 0.1
RED_RING_RADIUS = (0.615, 0.65)
RED_RING_SECTOR = 30
RED_RING_SECTORS = 5
# The dim glow also lets in the tint of the move range on bright ground. The share of the glow
# in the window that lies on the circle is 0.41 to 0.46 for a lock and at most 0.25 for a tint
# (runs 20261224-015614 and verify-uc-hard-2-20261201-101654).
DIM_RING_SHARE = 0.33
# The sprite of a wide unit can hide most of the red circle (map20261112-1, -4). The move
# range of the selected enemy lies around its cell, so a weaker circle counts in a cell
# near the center of the range. The value lies between the best circle share of a
# frame without a selected enemy (0.09) and of a hidden circle (0.27).
RANGE_CENTER_REACH = 1.0
RED_CIRCLE_AT_CENTER = 0.18


@dataclass(frozen=True)
class _Footprint:
    pos: LatticeCell
    width: int
    height: int

    @staticmethod
    def square(pos: LatticeCell, width: int) -> _Footprint:
        return _Footprint(pos, width, width)

    def cells(self) -> tuple[LatticeCell, ...]:
        column, row = self.pos
        return tuple(
            (column + dx, row + dy) for dy in range(self.height) for dx in range(self.width)
        )

    def reach(self) -> tuple[LatticeCell, ...]:
        """Return the cells next to the footprint that the sprite can cover.

        A sprite overflows into the cells above. A large sprite also covers the cells
        at its sides and diagonally above.
        """
        column, row = self.pos
        if self.width == 1:
            return ((column, row - 1),)
        return tuple(
            (column + dx, row + dy)
            for dx in range(-1, self.width + 1)
            for dy in range(-1, self.height)
            if not (0 <= dx < self.width and 0 <= dy)
        )


@dataclass(frozen=True)
class GridLines:
    rows: np.ndarray
    columns: np.ndarray


@dataclass(frozen=True)
class LatticeUnit:
    pos: LatticeCell
    size: tuple[int, int]
    controllable: bool | None
    selected: bool
    enemy_selected: bool


def read_units(
    image: np.ndarray, lattice: Lattice, rects: tuple[Rect, ...], view: TopView, chevrons: bool
) -> tuple[tuple[LatticeUnit, ...], dict[LatticeCell, CellReading]]:
    """Return the units and the reading of each frame cell.

    The controllable state of every unit is None when 'chevrons' is False.
    """
    visible = outside(image, rects, 0)
    frame_cells = lattice.cells()
    hud = frozenset(cell for cell in frame_cells if covered(lattice.center(cell), rects))
    # The panels have soft colored edges a few pixels past their rectangles.
    rings = ring_image(image, outside(image, rects, HUD_MARGIN))
    enemy = _enemy_selected(view, frame_cells - hud)
    tinted = enemy_move_range(view, frame_cells)
    if tinted:
        # The move range of the selected enemy has the colors of the red rings, so a red
        # ring inside it cannot be told from the tint. Clear it even when a 2x2 or occluded
        # selected enemy is not matched by the 1x1 red-circle detector.
        # Warning: other enemy units inside the range are not found by their rings.
        rings = clear_red(rings, _cells_region(image.shape[:2], lattice, tinted))
    lines = grid_lines(image)
    found = [
        ring
        for ring in find_rings(rings, lattice, view, frame_cells)
        if not _middle_shown(lattice, lines, visible, ring)
    ]
    taken = {cell for ring in found for cell in ring.cells()}
    footprints = [_body(view, ring, taken) for ring in found]
    if enemy is not None:
        # The sprite of a wide unit can make its ring body wider than its cell
        # (map20261112-1). The red circle marks the cell of the unit.
        footprints = [footprint for footprint in footprints if enemy.pos not in footprint.cells()]
        footprints.append(enemy)
    white = (image.min(axis=2) > CHEVRON_WHITE).astype(np.float32)
    if chevrons:
        # Warning: this search finds the units that show only their chevron. Roadmap
        # section 8.14 rules to delete it. Without it, the parser loses 4 ruled units
        # (map20261112-4, map20261026-51, rec20261014-639). The user decides at the review
        # of task B2.
        marks = _chevrons(white, lattice, visible)
        footprints.extend(_chevron_units(marks, footprints))
    hidden = _hidden(lattice, lines, rings, view, visible, frame_cells - hud, footprints)
    footprints.extend(hidden.units)
    selected = _selected(view, footprints)
    units = tuple(
        LatticeUnit(
            pos=footprint.pos,
            size=(footprint.width, footprint.height),
            controllable=_controllable(white, lattice, visible, footprint) if chevrons else None,
            selected=footprint == selected,
            enemy_selected=footprint == enemy,
        )
        for footprint in sorted(footprints, key=lambda footprint: footprint.pos[::-1])
    )
    occupied = {cell for footprint in footprints for cell in footprint.cells()}
    cells: dict[LatticeCell, CellReading] = {}
    for cell in frame_cells:
        if cell in hud or cell in hidden.unreadable:
            cells[cell] = CellReading.UNREADABLE
        elif cell in occupied:
            cells[cell] = CellReading.OCCUPIED
        else:
            cells[cell] = CellReading.EMPTY
    return units, cells


def covered(point: ScreenPoint, rects: tuple[Rect, ...]) -> bool:
    x, y = point
    return any(left <= x < right and top <= y < bottom for left, top, right, bottom in rects)


def _body(view: TopView, ring: Ring, taken: set[LatticeCell]) -> _Footprint:
    """Return the footprint of the unit or object on the ring.

    A ring spans the width of the footprint and lies on its bottom row. The footprint is
    square, except for a long object that stands in front of the middle of its own ring:
    its body reaches further back than its width, and the footprint reaches to the back
    of the body. The footprint does not reach into the cells of another ring.
    """
    footprint = _Footprint.square(ring.pos, ring.width)
    if not ring.hidden_middle or ring.width == 1:
        return footprint
    top = _body_top(view, ring)
    if top is None:
        return footprint
    column, row = ring.pos
    bottom = row + ring.width - 1
    first = row
    while first > math.floor(top + BODY_REACH) and all(
        (column + dx, first - 1) not in taken for dx in range(ring.width)
    ):
        first -= 1
    taken.update((column + dx, line) for dx in range(ring.width) for line in range(first, row))
    return _Footprint((column, first), ring.width, bottom - first + 1)


def _body_top(view: TopView, ring: Ring) -> float | None:
    """Return the row coordinate of the back of the body in front of the ring."""
    column, row = ring.pos
    width = ring.width
    left, right = (column + width * share for share in BODY_SPAN)
    base = row + width - width * RING_DEPTH
    low, high = BODY_REFERENCE
    reference = _patch(view, left, right, base - width * high, base - width * low)
    if reference is None:
        return None
    color = np.median(reference.reshape(-1, 3), axis=0)
    top = y = base - width * low
    while top - y <= BODY_GAP:
        patch = _patch(view, left, right, y - BODY_STEP, y)
        if patch is None:
            break
        if (np.abs(patch.astype(np.int16) - color).max(axis=2) <= BODY_COLOR).mean() >= BODY_SHARE:
            top = y - BODY_STEP
        y -= BODY_STEP
    return top


def _patch(
    view: TopView, left: float, right: float, top: float, bottom: float
) -> np.ndarray | None:
    """Return the top-view pixels in the box of cell coordinates, or None if any is hidden."""
    x0, y0 = view.origin((0, 0))
    columns = slice(round(x0 + left * CELL), round(x0 + right * CELL))
    rows = slice(round(y0 + top * CELL), round(y0 + bottom * CELL))
    patch = view.image[rows, columns]
    if patch.size == 0 or not view.visible[rows, columns].all():
        return None
    return patch


def _selected(view: TopView, footprints: list[_Footprint]) -> _Footprint | None:
    """Return the unit with the selection circle, or None."""
    hsv = cv2.cvtColor(view.image, cv2.COLOR_BGR2HSV)
    hue, saturation, value = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    glow = (
        (hue >= GLOW_HUE[0])
        & (hue <= GLOW_HUE[1])
        & (saturation >= GLOW_SATURATION)
        & (value >= GLOW_VALUE)
    )
    best: tuple[float, _Footprint | None] = (CIRCLE_ON, None)
    for footprint in footprints:
        sides = _circle_sides(view, glow, footprint)
        if len(sides) < 2 or min(sides) < CIRCLE_SIDE:
            continue
        score = sum(sides) / 2
        if score >= best[0]:
            best = (score, footprint)
    return best[1]


def _enemy_selected(view: TopView, cells: frozenset[LatticeCell]) -> _Footprint | None:
    """Return the one-cell footprint in the red selection circle, or None."""
    hsv = cv2.cvtColor(view.image, cv2.COLOR_BGR2HSV)
    hue, saturation, value = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    red = np.zeros(hue.shape, bool)
    for low, high in RED_GLOW_HUES:
        red |= (hue >= low) & (hue <= high)
    glow = red & (saturation >= RED_GLOW_SATURATION) & (value >= RED_GLOW_VALUE)
    circle = _fitted_red_circle(view, glow & view.visible, cells)
    if circle is not None:
        return circle
    tinted = enemy_move_range(view, cells)
    if not tinted:
        return None
    center_x = sum(column for column, _ in tinted) / len(tinted)
    center_y = sum(row for _, row in tinted) / len(tinted)
    # When the selected enemy sits near a viewport edge or HUD, part of its move-range
    # diamond is clipped off-screen and the centroid shifts away from the unit, while the
    # unit cell itself still touches multiple tinted neighbors.
    near = frozenset(
        cell
        for cell in cells - tinted
        if math.hypot(cell[0] - center_x, cell[1] - center_y) <= RANGE_CENTER_REACH
        or sum(
            1
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
            if (cell[0] + dx, cell[1] + dy) in tinted
        )
        >= 2
    )
    hidden = _red_circle(view, glow, near, RED_CIRCLE_AT_CENTER)
    if hidden is not None:
        return hidden
    dim = (
        red
        & (saturation >= DIM_GLOW_SATURATION[0])
        & (saturation <= DIM_GLOW_SATURATION[1])
        & (value >= DIM_GLOW_VALUE)
    )
    return _fitted_red_circle(view, (glow | dim) & view.visible, cells - tinted, DIM_RING_SHARE)


def _fitted_red_circle(
    view: TopView, glow: np.ndarray, cells: frozenset[LatticeCell], least_share: float = 0.0
) -> _Footprint | None:
    """Return the one-cell footprint whose surrounding glow fits the red circle, or None."""
    inner, outer = (bound * CELL for bound in RED_RING_WINDOW)
    reach = math.ceil(outer)
    height, width = glow.shape
    best: tuple[tuple[int, int], _Footprint | None] = ((0, 0), None)
    for cell in sorted(cells):
        left, top = view.origin(cell)
        expected_x, expected_y = left + 0.5 * CELL, top + (1 - CIRCLE_RISE) * CELL
        x_low, y_low = max(0, int(expected_x) - reach), max(0, int(expected_y) - reach)
        x_high = min(width, int(expected_x) + reach + 1)
        y_high = min(height, int(expected_y) + reach + 1)
        if x_low >= x_high or y_low >= y_high:
            continue
        ys, xs = np.nonzero(glow[y_low:y_high, x_low:x_high])
        xs = xs + x_low - expected_x
        ys = ys + y_low - expected_y
        distance = np.hypot(xs, ys)
        keep = (distance >= inner) & (distance <= outer)
        circle = _fit_circle(xs[keep], ys[keep])
        if circle is None:
            continue
        center_x, center_y, radius, sectors, share = circle
        if (
            math.hypot(center_x, center_y) > RED_RING_CENTER_OFF * CELL
            or not RED_RING_RADIUS[0] * CELL <= radius <= RED_RING_RADIUS[1] * CELL
            or share < least_share
        ):
            continue
        left_sectors = sum(1 for sector in sectors if 90 <= sector * RED_RING_SECTOR < 270)
        score = (min(left_sectors, len(sectors) - left_sectors), len(sectors))
        if score[0] >= RED_RING_SECTORS and score > best[0]:
            best = (score, _Footprint.square(cell, 1))
    return best[1]


def _fit_circle(
    xs: np.ndarray, ys: np.ndarray
) -> tuple[float, float, float, frozenset[int], float] | None:
    """Return the center, the radius, the sectors with inliers and the share of inliers of
    the circle through the points, or None for too few points. The second fit uses only the
    points within RED_RING_INLIER pixels of the first circle."""
    xs, ys = xs.astype(np.float64), ys.astype(np.float64)
    if len(xs) < 20:
        return None
    center_x, center_y, radius = _least_squares_circle(xs, ys)
    near = np.abs(np.hypot(xs - center_x, ys - center_y) - radius) <= RED_RING_INLIER
    if near.sum() < 20:
        return None
    center_x, center_y, radius = _least_squares_circle(xs[near], ys[near])
    near = np.abs(np.hypot(xs - center_x, ys - center_y) - radius) <= RED_RING_INLIER
    angles = np.degrees(np.arctan2(ys[near] - center_y, xs[near] - center_x)) % 360
    sectors = frozenset((angles // RED_RING_SECTOR).astype(int).tolist())
    return center_x, center_y, radius, sectors, float(near.mean())


def _least_squares_circle(xs: np.ndarray, ys: np.ndarray) -> tuple[float, float, float]:
    system = np.column_stack([xs, ys, np.ones_like(xs)])
    (a, b, c), *_ = np.linalg.lstsq(system, xs**2 + ys**2, rcond=None)
    center_x, center_y = float(a) / 2, float(b) / 2
    return center_x, center_y, math.sqrt(max(float(c) + center_x**2 + center_y**2, 0.0))


def _red_circle(
    view: TopView, glow: np.ndarray, cells: frozenset[LatticeCell], least: float
) -> _Footprint | None:
    best: tuple[float, _Footprint | None] = (least, None)
    for cell in sorted(cells):
        footprint = _Footprint.square(cell, 1)
        sides = _circle_sides(view, glow, footprint)
        if len(sides) == 2 and min(sides) >= best[0]:
            best = (min(sides), footprint)
    return best[1]


def _circle_sides(view: TopView, glow: np.ndarray, footprint: _Footprint) -> list[float]:
    """Return the share of glow on the left and the right side of the selection circle
    around the footprint. The list is shorter when too little of a side shows."""
    x0, y0 = view.origin((0, 0))
    column, row = footprint.pos
    width = footprint.width
    center_x = column + width / 2
    center_y = row + footprint.height - CIRCLE_RISE * width
    sides: list[float] = []
    for sign in (-1.0, 1.0):
        hits = np.zeros(len(CIRCLE_ANGLES), bool)
        shown = np.zeros(len(CIRCLE_ANGLES), bool)
        for radius in CIRCLE_RADII:
            xs = x0 + (center_x + sign * radius * width * np.cos(CIRCLE_ANGLES)) * CELL
            ys = y0 + (center_y + radius * width * np.sin(CIRCLE_ANGLES)) * CELL
            hit, seen = sample(glow, view.visible, xs, ys)
            hits |= hit
            shown |= seen
        if shown.sum() < len(CIRCLE_ANGLES) / 2:
            break
        sides.append(float(hits.sum()) / float(shown.sum()))
    return sides


def _cells_region(
    shape: tuple[int, int], lattice: Lattice, cells: frozenset[LatticeCell]
) -> np.ndarray:
    """Return the screen pixels inside the cells."""
    region = np.zeros(shape, np.uint8)
    for column, row in cells:
        corners = [
            lattice.project(column + dx, row + dy) for dx, dy in ((0, 0), (1, 0), (1, 1), (0, 1))
        ]
        cv2.fillConvexPoly(region, np.round(np.array(corners)).astype(np.int32), 1)
    return region.astype(bool)


def _visible(visible: np.ndarray, x: float, y: float) -> bool:
    height, width = visible.shape
    column, row = math.floor(x), math.floor(y)
    return 0 <= column < width and 0 <= row < height and bool(visible[row, column])


def grid_lines(image: np.ndarray) -> GridLines:
    white = image.min(axis=2).astype(np.int16)
    rows = cv2.dilate(ridge(white, axis=0), np.ones((LINE_NEAR, 1), np.uint8)) > LINE_RIDGE
    columns = cv2.dilate(ridge(white, axis=1), np.ones((1, LINE_NEAR), np.uint8)) > LINE_RIDGE
    return GridLines(rows, columns)


def _middle_shown(lattice: Lattice, lines: GridLines, visible: np.ndarray, ring: Ring) -> bool:
    """Return True when a wide ring with a hidden middle shows interior grid lines."""
    if not ring.hidden_middle or ring.width < 2:
        return False
    rows = ring.pos[1] + ring.width + MIDDLE_SPAN
    full_rows = np.linspace(ring.pos[1] + 0.1, ring.pos[1] + ring.width - 0.1, 15 * ring.width)
    full_columns = np.linspace(ring.pos[0] + 0.1, ring.pos[0] + ring.width - 0.1, 15 * ring.width)
    for step in range(1, ring.width):
        column = np.full(len(MIDDLE_SPAN), float(ring.pos[0] + step))
        share = _line_share(lines.columns, visible, lattice, column, rows)
        if share is not None and share >= MIDDLE_LINE_OFF:
            return True
        col_full = np.full(len(full_rows), float(ring.pos[0] + step))
        col_share = _line_share(lines.columns, visible, lattice, col_full, full_rows)
        if col_share is not None and col_share >= INTERIOR_LINE_OFF:
            return True
        row_full = np.full(len(full_columns), float(ring.pos[1] + step))
        row_share = _line_share(lines.rows, visible, lattice, full_columns, row_full)
        if row_share is not None and row_share >= INTERIOR_LINE_OFF:
            return True
    return False


def _line_share(
    mask: np.ndarray, visible: np.ndarray, lattice: Lattice, us: np.ndarray, vs: np.ndarray
) -> float | None:
    """Return the share of the visible points that are on a visible grid line."""
    xs, ys = lattice.project_many(us, vs)
    hit, shown = sample(mask, visible, xs, ys)
    count = int(shown.sum())
    if count < LINE_VISIBLE * len(us):
        return None
    return float(hit.sum()) / count


@dataclass(frozen=True)
class _Hidden:
    units: list[_Footprint]
    unreadable: frozenset[LatticeCell]


def _hidden(
    lattice: Lattice,
    lines: GridLines,
    rings: RingImage,
    view: TopView,
    visible: np.ndarray,
    readable: frozenset[LatticeCell],
    footprints: list[_Footprint],
) -> _Hidden:
    """Find the units that show no ring, from the grid lines that their sprites hide.

    The game draws the grid over the map art and under the sprites. A sprite overflows
    into the cell above, so it hides the middle of the top edge of its cell, and the
    grid lines at the two sides of its base stay visible. The rows go from the front to
    the back, because a sprite in front can also hide the top edge of the cell behind
    it. Such a cell is unreadable.
    """
    taken = {cell for footprint in footprints for cell in footprint.cells()}
    near = {cell for footprint in footprints for cell in footprint.reach()}
    units: list[_Footprint] = []
    unreadable: set[LatticeCell] = set()
    for column, row in sorted(readable, key=lambda cell: (-cell[1], cell[0])):
        # The ring and the glow of a unit cover the edge below it, so that edge is no cue.
        if (column, row) in taken or (column, row - 1) in taken:
            continue
        if not _top_hidden(lattice, lines, rings.any_color, visible, (column, row)):
            continue
        if (column, row) in near:
            unreadable.add((column, row))
            continue
        if not hidden_arc_matches(view, (column, row)):
            continue
        unit = _Footprint.square((column, row), 1)
        units.append(unit)
        taken.add((column, row))
        near.update(unit.reach())
    return _Hidden(units, frozenset(unreadable))


def _top_hidden(
    lattice: Lattice, lines: GridLines, arcs: np.ndarray, visible: np.ndarray, cell: LatticeCell
) -> bool:
    """Return True when a sprite hides the middle of the top edge of the cell.

    The arc of a unit or an object in the row above can also hide that edge. So the
    hidden part must show more than the ring colors.
    """
    column, row = cell
    xs, ys = lattice.project_many(column + TOP_SPAN, np.full(len(TOP_SPAN), float(row)))
    shown_line, shown = sample(lines.rows, visible, xs, ys)
    if shown.sum() < LINE_VISIBLE * len(TOP_SPAN):
        return False
    hidden = shown & ~shown_line
    if hidden.sum() < TOP_HIDDEN * shown.sum():
        return False
    if sample(arcs, visible, xs, ys)[0][hidden].mean() >= TOP_ARC:
        return False
    sides = [
        _line_share(
            lines.columns,
            visible,
            lattice,
            np.full(len(SIDE_SPAN), float(column + side)),
            row + SIDE_SPAN,
        )
        for side in (0, 1)
    ]
    shares = [share for share in sides if share is not None]
    return len(shares) == 2 and min(shares) >= SIDE_SHOWN and max(shares) >= SIDE_CLEAR


@dataclass(frozen=True)
class _ChevronKernels:
    """The matching kernels of the places of the moving chevron, at one cell width.

    'telling' holds the places that show enough of the V to tell a chevron; 'every' holds
    all places.
    """

    telling: tuple[np.ndarray, ...]
    every: tuple[np.ndarray, ...]


def _kernels_at(lattice: Lattice, row: float) -> _ChevronKernels:
    """Return the kernels of the chevron above a footprint whose top edge is at this row."""
    return _chevron(round(lattice.pitch(lattice.project(0.0, row)[1]) / CHEVRON_PITCH, 2))


def _template(path: Path, scale: float) -> np.ndarray:
    template = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
    if template is None:
        raise FileNotFoundError(path)
    return cv2.resize(template, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST) == 255


@functools.cache
def _chevron(scale: float) -> _ChevronKernels:
    """Return the matching kernels of the places of the chevron at this scale of the templates.

    Each kernel matches the V and the darker pixels next to it. It leaves out the zone that
    the role icon below the chevron can cover, whichever icon it is.
    """
    pitch = scale * CHEVRON_PITCH
    travel = round(CHEVRON_TRAVEL * pitch)
    step = max(1, round(CHEVRON_STEP * pitch))
    gap = max(1, round(CHEVRON_GAP * pitch))
    v = _template(CHEVRON_TEMPLATE, scale)
    height = v.shape[0]
    # Low in its move, the V leaves the canvas through the bottom, inside the zone.
    pad = ((0, travel + gap), (0, 0))
    shown = ~np.pad(_template(CHEVRON_ZONE, scale), pad, constant_values=True)
    v = np.pad(v, pad)
    near = np.ones((2 * gap + 1, 2 * gap + 1), np.uint8)

    def moved(shift: int) -> np.ndarray:
        out = np.zeros_like(v)
        out[shift:] = v[: v.shape[0] - shift]
        return out

    whole = np.count_nonzero(v)
    deepest = max(
        shift
        for shift in range(travel + 1)
        if np.count_nonzero((moved(shift) & shown)[:height]) >= CHEVRON_TELLING * whole
    )
    telling: list[np.ndarray] = []
    every: list[np.ndarray] = []
    for shift in sorted({*_spread(0, deepest, step), *_spread(deepest, travel, step)}):
        v_at = moved(shift)
        around = cv2.dilate(v_at.astype(np.uint8), near).astype(bool)
        arms = (v_at & shown)[:height].astype(np.float32)
        gaps = (around & ~v_at & shown)[:height].astype(np.float32)
        kernel = arms / arms.sum() - gaps / gaps.sum()
        every.append(kernel)
        if shift <= deepest:
            telling.append(kernel)
    return _ChevronKernels(tuple(telling), tuple(every))


def _spread(start: int, stop: int, step: int) -> list[int]:
    """Return whole numbers from start to stop, both included, evenly spread, at most step apart."""
    count = max(1, math.ceil((stop - start) / step))
    return [round(start + (stop - start) * i / count) for i in range(count + 1)]


def _response(white: np.ndarray, kernels: tuple[np.ndarray, ...], seen: np.ndarray) -> np.ndarray:
    """Return the best score of the kernels at each pixel, and -1 where the frame hides it."""
    response = np.full(white.shape, -1.0, np.float32)
    for kernel in kernels:
        np.maximum(
            response, cv2.filter2D(white, -1, kernel, borderType=cv2.BORDER_CONSTANT), out=response
        )
    response[~seen] = -1.0
    return response


def _chevrons(white: np.ndarray, lattice: Lattice, visible: np.ndarray) -> np.ndarray:
    """Return the (column, row) lattice coordinates of the center of each chevron."""
    height = white.shape[0]
    response = np.full(white.shape, -1.0, np.float32)
    rise = sum(CHEVRON_RISE) / 2
    top = max(0, math.floor(lattice.horizon) + 1)
    while top < height:
        grown = lattice.horizon + (top - lattice.horizon) * (1.0 + CHEVRON_BAND)
        bottom = min(height, max(top + 1, math.ceil(grown)))
        kernels = _kernels_at(lattice, lattice.row_coordinate((top + bottom) / 2) + rise).telling
        reach = max(kernel.shape[0] for kernel in kernels)
        start, stop = max(0, top - reach), min(height, bottom + reach)
        band = _response(white[start:stop], kernels, visible[start:stop])
        response[top:bottom] = band[top - start : bottom - start]
        top = bottom
    radius = max(3, round(CHEVRON_SPACING * lattice.pitch(height / 2)))
    peaks = (response >= CHEVRON_SCORE) & (
        response >= cv2.dilate(response, np.ones((radius, radius), np.uint8))
    )
    ys, xs = np.nonzero(peaks)
    ys = ys.astype(np.float64)
    rows = (1.0 / (ys - lattice.horizon) - lattice.row_origin) / lattice.row_step
    columns = (
        (xs - lattice.apex) / (ys - lattice.horizon) - lattice.column_origin
    ) / lattice.column_step
    return np.stack([columns, rows], axis=1)


def _owns(footprint: _Footprint, chevron: np.ndarray) -> bool:
    column, row = footprint.pos
    across = chevron[0] - (column + footprint.width / 2)
    rise = row - chevron[1]
    return abs(across) <= CHEVRON_ACROSS and CHEVRON_RISE[0] <= rise <= CHEVRON_RISE[1]


def _chevron_units(chevrons: np.ndarray, footprints: list[_Footprint]) -> list[_Footprint]:
    """Return a unit under each chevron that no found unit owns.

    The ring of such a unit is under the HUD or under the sprite of a unit in front.
    """
    taken = {cell for footprint in footprints for cell in footprint.cells()}
    found: list[_Footprint] = []
    for chevron in chevrons:
        if any(_owns(footprint, chevron) for footprint in footprints + found):
            continue
        unit = _Footprint.square((math.floor(chevron[0]), math.floor(chevron[1]) + 1), 1)
        if unit.pos not in taken and _owns(unit, chevron):
            found.append(unit)
            taken.add(unit.pos)
    return found


def _controllable(
    white: np.ndarray, lattice: Lattice, visible: np.ndarray, footprint: _Footprint
) -> bool | None:
    """Return True when the chevron of a unit that can act shows above the footprint, False when
    the frame shows the place of the chevron without it, and None otherwise.

    None also covers a chevron so low in its move that the role icon hides too much of it.
    """
    column, row = footprint.pos
    middle = column + footprint.width / 2
    low, high = CHEVRON_RISE
    corners = [
        lattice.project(middle + across, row - rise)
        for across in (-CHEVRON_ACROSS, CHEVRON_ACROSS)
        for rise in (low, high)
    ]
    kernels = _kernels_at(lattice, row)
    reach = max(max(kernel.shape) for kernel in kernels.every)
    height, width = white.shape
    left = max(0, math.floor(min(x for x, _ in corners)) - reach)
    right = min(width, math.ceil(max(x for x, _ in corners)) + reach + 1)
    top = max(0, math.floor(min(y for _, y in corners)) - reach)
    bottom = min(height, math.ceil(max(y for _, y in corners)) + reach + 1)
    absent = True
    if left < right and top < bottom:
        window = white[top:bottom, left:right]
        seen = visible[top:bottom, left:right]

        def matched(scores: np.ndarray) -> bool:
            ys, xs = np.nonzero(scores)
            ys = ys.astype(np.float64) + top
            columns = (
                (xs + left - lattice.apex) / (ys - lattice.horizon) - lattice.column_origin
            ) / lattice.column_step
            rises = row - (1.0 / (ys - lattice.horizon) - lattice.row_origin) / lattice.row_step
            inside = (np.abs(columns - middle) <= CHEVRON_ACROSS) & (rises >= low) & (rises <= high)
            return bool(inside.any())

        if matched(_response(window, kernels.telling, seen) >= CHEVRON_SCORE):
            return True
        absent = not matched(_response(window, kernels.every, seen) >= CHEVRON_ABSENT)
    if absent and all(_visible(visible, x, y) for x, y in corners):
        return False
    return None
