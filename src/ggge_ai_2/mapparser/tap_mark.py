from __future__ import annotations

import functools
import math
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.mapparser.contract import Rect, TapMarkReading, Terrain, ViewCell
from ggge_ai_2.mapparser.lattice import Lattice
from ggge_ai_2.mapparser.region import Region
from ggge_ai_2.mapparser.topview import CELL, TopView

TERRAIN_TEMPLATES = (
    Path(__file__).resolve().parents[3] / "assets" / "templates" / "mapparser" / "terrain"
)

# The fill of the tapped cell is a translucent overlay, so the map behind it changes its
# brightness much more than its color. The check compares the pixels in the (a, b) plane of
# Lab, with the median of the cell itself as the reference color.
FILL_COLOR_REACH = 12.0
# The angle and the length of the fill color in the (a, b) plane. The red cells of a move range
# are as even and as square as the mark, so the shape alone does not find it.
FILL_HUE = (205.0, 275.0)
FILL_CHROMA_MIN = 15.0
# In top view pixels: the grid line at the side of a cell, the ring around the cell, and the
# strips along both sides of an edge.
FILL_LINE = 3
FILL_RING = 24
FILL_STRIP = 12
# A strip leaves out the corners of the cell.
FILL_CORNER = 12
FILL_SHARE_MIN = 0.55
FILL_RING_MAX = 0.45
# The mean share of the length of the sides where the color stops at the side. Just after the
# tap, the mark flashes and its color glows past the sides. Then the triangle must confirm it.
FILL_SIDES_MIN = 0.5
FILL_SIDES_WITH_TRIANGLE = 0.15
# The HUD can cover a part of the cell. These are the smallest visible shares that count.
FILL_CELL_VISIBLE = 0.35
FILL_STRIP_VISIBLE = 0.4

# The terrain box and its triangle are screen UI. All positions are in frame pixels from the
# tip of the triangle, at the zoom of 'REFERENCE_EDGE'. The values come from the ruled frames
# map20261112-5 to -30 of the test phone R5CRC37JBYJ (2340x1080).
TRIANGLE = (33.0, 26.0)
# The tip is this far above the middle of the top edge of the marked cell.
TIP_ABOVE = 4.0
# In run 20261116-134032 the tip was up to 6 px off the projected top edge, in x and in y.
TIP_SEARCH = 8
BOX_GAP = 11.0
BOX_BOTTOM_HALF = 36.0
ICON_CENTER_Y = -62.0
ICON_PITCH = 63.0
ICON_SEARCH = 4
# The (width, height) of an icon template.
ICON_SIZE = (48, 34)
# The icon places of a box with one, two and three icons, in pitches from the tip. The middle
# icon of three is where a single icon is. Warning: when something covers both outer icons,
# the box reads as one icon.
ICON_LAYOUTS = ((0.0,), (-0.5, 0.5), (-1.0, 0.0, 1.0))
# The box is translucent, but its icons are not. So the HSV value separates an icon from a
# unit behind the box. The support count of that unit can cover a side of the box (run
# 20261201-123714, frames 1837 and 1861), so the sides of the box are not a part of the check.
ICON_VALUE = 160
# The yellow banner of the victory condition has a value of up to 178 behind the box, and most
# icon pixels are over 205 (run 20261224-041940, frames 424289 and 424379). Many icons of the
# ruled frames are too weak for a higher value, so this value is only for a second try.
BANNER_ICON_VALUE = 180
# The terrain box is 211 px wide for three icons, and its top is 92 px above the tip. So the
# box spans from 96 px to 4 px above the middle of the top edge of the marked cell. The
# ruled frame map20261112-25 has its top edge at row 99 and shows the whole box. The frames
# -13 and -30 have it at rows 34 and 40 and do not.
BOX_ABOVE = 96.0
BOX_BELOW = 4.0
BOX_HALF_WIDTH = 106.0
# The camera zoom and the perspective scale the box with the top edge of the marked cell: at
# top edges of 94, 129 and 277 px the box is 0.66 of the edge wide, and in the ruled frames
# the icons of a 123 px edge are 0.97 of the template size. The pixel values of this module
# are for a top edge of REFERENCE_EDGE px, the median top edge of the marked cells in the
# ruled frames map20261112-5 to -34.
REFERENCE_EDGE = 128.0
# The frame rectangles of the HUD that cover a terrain box but are no element of the screen
# model: '敵軍全滅' and the three buttons at the top right (run 20261130-193521, frames 1105,
# 1117 and 1119). The map cells under the text stay visible, so the cells alone do not show
# it.
FIXED_HUD: tuple[Rect, ...] = ((1080, 80, 1250, 130), (1730, 10, 2215, 92))
# In the frames of five runs on one space stage, where the HUD and the frame edge leave out
# no part of the cell above, 1352 of 1355 boxes are read. Their lowest score is 0.768, and
# the highest score at a place without an icon is 0.66.
ICON_OVERLAP_MIN = 0.75

SIDE_SAMPLES = 20
SIDE_SPAN = (0.12, 0.88)
# In frame pixels along the normal of a side.
SIDE_REACH = np.arange(-3, 4)
BOX_REACH = np.arange(-4, 5)
# An edge pixel has a gradient of at least EDGE_MIN across the side, and the gradient
# points across the side within the share EDGE_ALIGN of its length.
EDGE_MIN = 30.0
EDGE_ALIGN = 0.8
# The role icon and the chevrons above a unit also have the two slanted sides, so a
# triangle needs the bottom edge of the box above it. Only a box outside the frame
# lets a triangle count alone, with a higher score.
TRIANGLE_WITH_BOX = 0.55
BOX_BOTTOM_MIN = 0.85
TRIANGLE_ALONE = 0.85


@dataclass(frozen=True)
class _Segment:
    # The points are relative to the tip of the triangle.
    points: np.ndarray
    normal: np.ndarray


@dataclass(frozen=True)
class _Edges:
    gx: np.ndarray
    gy: np.ndarray
    magnitude: np.ndarray


def _segment(
    start: tuple[float, float], end: tuple[float, float], samples: int, span: tuple[float, float]
) -> _Segment:
    p, q = np.array(start), np.array(end)
    direction = (q - p) / np.linalg.norm(q - p)
    t = np.linspace(span[0], span[1], samples)
    return _Segment(p[None] + (q - p)[None] * t[:, None], np.array([-direction[1], direction[0]]))


@dataclass(frozen=True)
class _Mark:
    """The outline of the triangle and the bottom edge of the box at one scale."""

    sides: tuple[_Segment, ...]
    box_bottom: _Segment


@functools.cache
def _mark(scale: float) -> _Mark:
    width, height = TRIANGLE[0] * scale, TRIANGLE[1] * scale
    left, right, tip = (-width / 2, -height), (width / 2, -height), (0.0, 0.0)
    sides = tuple(
        _segment(start, end, SIDE_SAMPLES, SIDE_SPAN)
        for start, end in ((left, right), (right, tip), (tip, left))
    )
    half, y = BOX_BOTTOM_HALF * scale, -(TRIANGLE[1] + BOX_GAP) * scale
    return _Mark(sides, _segment((-half, y), (half, y), 24, (0, 1)))


def _edge_scale(top_left: tuple[float, float], top_right: tuple[float, float]) -> float:
    """Return the size of the terrain box over a cell with this top edge, as a share of its
    size over a top edge of 'REFERENCE_EDGE' px."""
    # Two decimals keep the cached shapes and templates few.
    return round(math.dist(top_left, top_right) / REFERENCE_EDGE, 2)


def _cell_scale(lattice: Lattice, cell: ViewCell) -> float:
    column, row = cell
    return _edge_scale(lattice.project(column, row), lattice.project(column + 1, row))


def read_tap_mark(
    image: np.ndarray,
    lattice: Lattice,
    region: Region,
    view: TopView,
    empty: frozenset[ViewCell],
    rects: tuple[Rect, ...],
) -> TapMarkReading | None:
    """Return the tapped cell by its fill, and its terrain by the icons above it.

    'empty' holds the lattice cells without a unit; only an empty cell takes the mark. The
    terrain box is over the cell above the mark. 'rects' is the HUD, and the terrain is None
    when 'box_hidden' holds for the box of the marked cell.
    """
    edges = _edges(image)
    colors = _colors(view.image)
    marked: list[tuple[ViewCell, np.ndarray | None]] = []
    for cell in sorted(region.lattice_cells & empty):
        sides = _filled_sides(view, colors, cell)
        if sides is None or sides < FILL_SIDES_WITH_TRIANGLE:
            continue
        tip = _tip(edges, lattice, cell)
        if tip is not None or sides >= FILL_SIDES_MIN:
            marked.append((cell, tip))
    if len(marked) != 1:
        return None
    cell, tip = marked[0]
    return TapMarkReading(region.to_view(cell), _read_terrain(image, lattice, cell, tip, rects))


def _read_terrain(
    image: np.ndarray,
    lattice: Lattice,
    cell: ViewCell,
    tip: np.ndarray | None,
    rects: tuple[Rect, ...],
) -> tuple[Terrain, ...] | None:
    column, row = cell
    top_left, top_right = lattice.project(column, row), lattice.project(column + 1, row)
    if box_hidden(terrain_box(top_left, top_right), rects, lattice.width, lattice.height):
        return None
    scale = _edge_scale(top_left, top_right)
    if tip is not None:
        return _terrain(image, tip, ICON_SEARCH, scale)
    # A unit on the cell above can hide the triangle (run 20261130-193521, frames 1213 and
    # 1261). Then the icons are near the expected tip.
    x, y = lattice.project(column + 0.5, row)
    expected = np.array([x, y - TIP_ABOVE * scale])
    return _terrain(image, expected, ICON_SEARCH + TIP_SEARCH, scale)


def terrain_box(top_left: tuple[float, float], top_right: tuple[float, float]) -> Rect:
    """Return the frame rectangle of the terrain box over a cell with this top edge."""
    middle = (top_left[0] + top_right[0]) / 2
    top = (top_left[1] + top_right[1]) / 2
    scale = _edge_scale(top_left, top_right)
    return (
        round(middle - BOX_HALF_WIDTH * scale),
        round(top - BOX_ABOVE * scale),
        round(middle + BOX_HALF_WIDTH * scale),
        round(top - BOX_BELOW * scale),
    )


def box_hidden(box: Rect, rects: tuple[Rect, ...], width: int, height: int) -> bool:
    """Return True when the frame edge, a HUD rectangle or 'FIXED_HUD' cuts the box."""
    left, top, right, bottom = box
    if left < 0 or top < 0 or right > width or bottom > height:
        return True
    return any(
        left < rect_right and rect_left < right and top < rect_bottom and rect_top < bottom
        for rect_left, rect_top, rect_right, rect_bottom in (*rects, *FIXED_HUD)
    )


def hidden_boxes(lattice: Lattice, region: Region, rects: tuple[Rect, ...]) -> frozenset[ViewCell]:
    """Return the readable cells whose terrain box 'box_hidden' holds for."""
    return frozenset(
        region.to_view((column, row))
        for column, row in region.lattice_cells
        if box_hidden(
            terrain_box(lattice.project(column, row), lattice.project(column + 1, row)),
            rects,
            lattice.width,
            lattice.height,
        )
    )


def find_tip(image: np.ndarray, lattice: Lattice, region: Region) -> np.ndarray | None:
    """Return the tip of the triangle of the tap mark in frame pixels."""
    edges = _edges(image)
    tips = [
        tip
        for cell in sorted(region.lattice_cells)
        if (tip := _tip(edges, lattice, cell)) is not None
    ]
    return tips[0] if len(tips) == 1 else None


def _colors(image: np.ndarray) -> np.ndarray:
    """Return the (a, b) plane of Lab, with a gray pixel at (0, 0)."""
    lab = cv2.cvtColor(cv2.GaussianBlur(image, (3, 3), 0), cv2.COLOR_BGR2Lab)
    return lab[..., 1:].astype(np.float32) - 128.0


def _filled_sides(view: TopView, colors: np.ndarray, cell: ViewCell) -> float | None:
    """Return the mean share of the sides where the fill stops, or None when the color of the
    mark does not fill the cell or also fills the ring around it."""
    left, top = view.origin(cell)
    window = (
        slice(top - FILL_RING, top + CELL + FILL_RING),
        slice(left - FILL_RING, left + CELL + FILL_RING),
    )
    visible, color = view.visible[window], colors[window]
    inside, ring = _cell_masks()
    shown = visible & inside
    if shown.sum() < FILL_CELL_VISIBLE * inside.sum():
        return None
    a, b = (float(value) for value in np.median(color[shown], axis=0))
    hue = math.degrees(math.atan2(b, a)) % 360
    if not FILL_HUE[0] <= hue <= FILL_HUE[1] or math.hypot(a, b) < FILL_CHROMA_MIN:
        return None
    filled = visible & (np.hypot(color[..., 0] - a, color[..., 1] - b) <= FILL_COLOR_REACH)
    if filled[shown].mean() < FILL_SHARE_MIN:
        return None
    around = visible & ring
    if around.any() and filled[around].mean() > FILL_RING_MAX:
        return None
    sides = [
        share
        for turn in range(4)
        if (share := _top_side(np.rot90(filled, turn), np.rot90(visible, turn))) is not None
    ]
    return float(np.mean(sides)) if sides else None


@functools.cache
def _cell_masks() -> tuple[np.ndarray, np.ndarray]:
    """Return the masks of the cell and of the ring around it, both without the grid line."""
    size = CELL + 2 * FILL_RING
    inside = np.zeros((size, size), bool)
    inside[
        FILL_RING + FILL_LINE : -FILL_RING - FILL_LINE,
        FILL_RING + FILL_LINE : -FILL_RING - FILL_LINE,
    ] = True
    ring = np.ones((size, size), bool)
    ring[
        FILL_RING - FILL_LINE : FILL_LINE - FILL_RING, FILL_RING - FILL_LINE : FILL_LINE - FILL_RING
    ] = False
    return inside, ring


def _top_side(filled: np.ndarray, visible: np.ndarray) -> float | None:
    """Return the share of the top side of the cell with the fill below it and not above it, or
    None when the side does not show."""
    along = slice(FILL_RING + FILL_CORNER, FILL_RING + CELL - FILL_CORNER)
    inner = (slice(FILL_RING + FILL_LINE, FILL_RING + FILL_LINE + FILL_STRIP), along)
    outer = (slice(FILL_RING - FILL_LINE - FILL_STRIP, FILL_RING - FILL_LINE), along)
    if min(visible[inner].mean(), visible[outer].mean()) < FILL_STRIP_VISIBLE:
        return None
    # A column of a strip counts as filled when most of its visible pixels are filled.
    below, above = (
        filled[strip].sum(axis=0) > visible[strip].sum(axis=0) / 2 for strip in (inner, outer)
    )
    shown = visible[inner].any(axis=0) & visible[outer].any(axis=0)
    return float((below & ~above)[shown].mean()) if shown.any() else None


def _tip(edges: _Edges, lattice: Lattice, cell: ViewCell) -> np.ndarray | None:
    """Return the tip of the triangle above the cell, or None."""
    scale = _cell_scale(lattice, cell)
    mark = _mark(scale)
    top = np.array(lattice.project(cell[0] + 0.5, cell[1]))
    search = round(TIP_SEARCH * scale)
    shifts = np.array(
        [(dx, dy) for dy in range(-search, search + 1) for dx in range(-search, search + 1)],
        float,
    )
    candidates = (top + np.array([0.0, -TIP_ABOVE * scale]) + shifts)[None]
    # The three sides share one shift along the normals and one sign of the gradient:
    # edges of a busy background match the slant of a side, but not one outline.
    scores = np.min(
        np.stack([_support(edges, candidates, side, SIDE_REACH) for side in mark.sides]), 0
    )
    triangle = scores.reshape(len(shifts), -1).max(axis=1)
    # A grid line next to the triangle can score higher at a shift without the box, so
    # each shift is tried from the best down.
    for index in np.argsort(-triangle, kind="stable"):
        score = float(triangle[index])
        if score < TRIANGLE_WITH_BOX:
            return None
        if _counts(edges, candidates[0, index], score, mark.box_bottom):
            return candidates[0, index]
    return None


def _counts(edges: _Edges, tip: np.ndarray, triangle: float, box_bottom: _Segment) -> bool:
    if not _inside(edges, tip, box_bottom, BOX_REACH):
        return triangle >= TRIANGLE_ALONE
    box = _support(edges, tip[None, None], box_bottom, BOX_REACH).max()
    return triangle >= TRIANGLE_WITH_BOX and box >= BOX_BOTTOM_MIN


def _edges(image: np.ndarray) -> _Edges:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1)
    return _Edges(gx, gy, np.hypot(gx, gy))


def _support(edges: _Edges, tips: np.ndarray, segment: _Segment, reach: np.ndarray) -> np.ndarray:
    """Return the share of the sample points on an edge, with the shape
    tips.shape[:-1] + (2, len(reach)): one share for each sign of the gradient and
    each shift of the segment along its normal."""
    height, width = edges.magnitude.shape
    points = (
        tips[..., None, None, :]
        + segment.points[:, None, :]
        + reach[None, :, None] * segment.normal[None, None, :]
    )
    xs = np.rint(points[..., 0]).astype(int)
    ys = np.rint(points[..., 1]).astype(int)
    inside = (xs >= 0) & (xs < width) & (ys >= 0) & (ys < height)
    xs, ys = np.clip(xs, 0, width - 1), np.clip(ys, 0, height - 1)
    across = edges.gx[ys, xs] * segment.normal[0] + edges.gy[ys, xs] * segment.normal[1]
    strong = (
        inside
        & (np.abs(across) >= EDGE_MIN)
        & (np.abs(across) >= EDGE_ALIGN * edges.magnitude[ys, xs])
    )
    rising = (strong & (across > 0)).mean(axis=-2)
    falling = (strong & (across < 0)).mean(axis=-2)
    return np.stack([rising, falling], axis=-2)


def _inside(edges: _Edges, tip: np.ndarray, segment: _Segment, reach: np.ndarray) -> bool:
    height, width = edges.magnitude.shape
    points = tip[None, None] + segment.points[:, None] + reach[None, :, None] * segment.normal
    return bool(
        (points[..., 0] >= 0).all()
        and (points[..., 0] < width).all()
        and (points[..., 1] >= 0).all()
        and (points[..., 1] < height).all()
    )


def _terrain(
    image: np.ndarray, tip: np.ndarray, search: int, scale: float
) -> tuple[Terrain, ...] | None:
    """Return the terrain of the icons above the tip, from left to right, or None.

    The places of the icons give their number. Icons that fit no layout, for example when
    something covers one of three icons, give no reading.
    """
    for value in (ICON_VALUE, BANNER_ICON_VALUE):
        found: dict[float, Terrain] = {}
        for slot in sorted({slot for layout in ICON_LAYOUTS for slot in layout}):
            center = tip + np.array([slot * ICON_PITCH, ICON_CENTER_Y]) * scale
            terrain = _icon(image, center, round(search * scale), scale, value)
            if terrain is not None:
                found[slot] = terrain
        layout = next((layout for layout in ICON_LAYOUTS if found.keys() == set(layout)), None)
        if layout is not None:
            return tuple(found[slot] for slot in layout)
    return None


def _icon(
    image: np.ndarray, center: np.ndarray, search: int, scale: float, value: int
) -> Terrain | None:
    """Return the terrain whose icon fits best within 'search' pixels of the center."""
    templates = _scaled_templates(scale)
    height, width = next(iter(templates.values())).shape
    left = int(round(center[0] - width / 2)) - search
    top = int(round(center[1] - height / 2)) - search
    right, bottom = left + width + 2 * search, top + height + 2 * search
    if left < 0 or top < 0 or right > image.shape[1] or bottom > image.shape[0]:
        return None
    bright = icon_pixels(image[top:bottom, left:right], value)
    scores = {
        terrain: float(icon_overlap(bright, template).max())
        for terrain, template in templates.items()
    }
    best = max(scores, key=lambda terrain: scores[terrain])
    return best if scores[best] >= ICON_OVERLAP_MIN else None


def icon_pixels(image: np.ndarray, value: int = ICON_VALUE) -> np.ndarray:
    """Return 1 on the pixels that are bright enough for an icon, and 0 on the others."""
    return (image.max(axis=2) >= value).astype(np.float32)


def icon_overlap(bright: np.ndarray, template: np.ndarray) -> np.ndarray:
    """Return the shared area of the template and the bright pixels over their joint area,
    for each position of the template."""
    shared = cv2.matchTemplate(bright, template, cv2.TM_CCORR)
    window = cv2.matchTemplate(bright, np.ones_like(template), cv2.TM_CCORR)
    return shared / np.maximum(window + template.sum() - shared, 1.0)


@functools.cache
def terrain_templates() -> dict[Terrain, np.ndarray]:
    templates: dict[Terrain, np.ndarray] = {}
    for terrain in Terrain:
        image = cv2.imread(str(TERRAIN_TEMPLATES / f"{terrain.value}.png"), cv2.IMREAD_GRAYSCALE)
        if image is None:
            raise FileNotFoundError(TERRAIN_TEMPLATES / f"{terrain.value}.png")
        templates[terrain] = (image > 127).astype(np.float32)
    return templates


@functools.cache
def _scaled_templates(scale: float) -> dict[Terrain, np.ndarray]:
    """Return the icon templates for a box of this '_edge_scale'."""
    if scale == 1.0:
        return terrain_templates()
    width, height = (max(1, round(side * scale)) for side in ICON_SIZE)
    return {
        terrain: (cv2.resize(template, (width, height)) >= 0.5).astype(np.float32)
        for terrain, template in terrain_templates().items()
    }
