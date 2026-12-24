from __future__ import annotations

import functools
from dataclasses import dataclass

import cv2
import numpy as np

from ggge_ai_2.mapparser.contract import ViewCell
from ggge_ai_2.mapparser.lattice import Lattice
from ggge_ai_2.mapparser.topview import CELL, TopView

SIZES = (1, 2, 3)


@dataclass(frozen=True)
class RingColor:
    # Each hue range is (low, high) on the OpenCV scale of 0 to 179.
    hues: tuple[tuple[int, int], ...]
    saturation: tuple[int, int]
    value: int


RED = ((0, 8), (170, 179))
# The selection screens dim the units and their rings, so the value bounds are low.
# The dark blue of the space background has a hue below the blue range.
# The ring of an enemy is light red, and a deep red glow surrounds it. The two are
# separate colors, so that the glow next to the ring does not count against the ring.
# The yellow ring hue stays at 12..28; hues 30..35 match green-yellow grass medians
# on ground stages (UC HARD 2).
RING_COLORS = (
    RingColor(((107, 118),), (110, 255), 70),
    RingColor(((12, 29),), (120, 255), 40),
    RingColor(RED, (171, 255), 40),
    RingColor(RED, (90, 170), 40),
)
# In ring widths, measured from the left edge and up from the bottom edge of the ring.
RING_SPAN = (0.14, 0.86)
RING_SAMPLES = 21
# The ends of a ring that a body in front hides. They reach past RING_SPAN, because the
# body often hides all of the arc between them.
END_SPANS = ((0.1, 0.24), (0.76, 0.9))
END_SAMPLES = 9
RING_DEPTH = 0.09
RING_CURVE = 0.75
RING_THICKNESS = (-0.05, -0.025, 0.0, 0.025)
RING_BELOW = 0.18
RING_ABOVE = 0.2
RING_END = 0.22
RING_VISIBLE = 0.5
RING_ON = 0.6
END_ON = 0.4
RING_BELOW_OFF = 0.5
RING_ABOVE_OFF = 0.45
GAUGE_BELOW_OFF = 0.15
GAUGE_REST = 0.75

# Stage 2 matches a canonical-scale geometric arc template in TopView coordinates.
# The band lies between two parabolas in footprint widths across and back from the
# bottom edge of the footprint, fitted to 58 clear rings of width 1 in the ruled cases.
BAND_FRONT = (-0.023, -0.782)
BAND_BACK = (-0.162, -0.557)
BAND_ENDS = (0.125, 0.91)
TEMPLATE_TOP_PAD = 36
TEMPLATE_BOTTOM_PAD = 14
TEMPLATE_HEIGHT = TEMPLATE_TOP_PAD + TEMPLATE_BOTTOM_PAD
TEMPLATE_WIDTH = CELL
TEMPLATE_SEARCH_MARGIN = 6
TEMPLATE_SHIFTS_Y = range(-4, 5)
TEMPLATE_SHIFTS_X = (-2, 0, 2)
EDGE_DIRECTIONS = 4
EDGE_TOLERANCE = 2
DARK_GAUGE_SATURATION_MAX = 95
DARK_GAUGE_VALUE = (15, 135)

ARC_VISIBLE_MIN = 0.75
# The front (lower) arc edge sits against the map ground and stays sharp even when the
# unit sprite overlaps the back (upper) edge (run 20261130-202814, frames 52-86).
EDGE_FRONT_WEIGHT = 0.65
FULL_POS_MIN = 0.60
FULL_END_MIN = 0.45
FULL_CONTRAST_MIN = 0.30
# A real unit standing inside a matching-color move-range tint loses band contrast,
# yet keeps sharp directional edges on both sides of its HP bar (map20261112-2).
TINTED_FRONT_EDGE_MIN = 0.92
TINTED_BACK_EDGE_MIN = 0.85
FULL_FRONT_EDGE_MIN = 0.72
FULL_WEIGHTED_EDGE_MIN = 0.71
HIDDEN_POS_MIN = 0.48
HIDDEN_END_MIN = 0.20
HIDDEN_CONTRAST_MIN = 0.30
HIDDEN_FRONT_EDGE_MIN = 0.62
HIDDEN_WEIGHTED_EDGE_MIN = 0.64
NO_RING_POS_MIN = 0.40
NO_RING_EDGE_MIN = 0.50


@dataclass(frozen=True)
class Ring:
    # The anchor of the cells over the ring: the ring lies on the bottom row.
    pos: ViewCell
    width: int
    score: float
    # True when a body in front hides the middle of the ring and the two ends show.
    hidden_middle: bool
    # True when Stage 1 matched a two-color HP gauge with a dark lost-HP section.
    damaged: bool = False

    def cells(self) -> tuple[ViewCell, ...]:
        column, row = self.pos
        return tuple(
            (column + dx, row + dy) for dy in range(self.width) for dx in range(self.width)
        )


@dataclass(frozen=True)
class RingImage:
    masks: tuple[np.ndarray, ...]
    value: np.ndarray
    # False under the HUD.
    visible: np.ndarray

    @property
    def any_color(self) -> np.ndarray:
        return np.logical_or.reduce(self.masks)


@dataclass(frozen=True)
class _ArcTemplate:
    pos: np.ndarray
    pos_left: np.ndarray
    pos_right: np.ndarray
    pos_tips: np.ndarray
    pos_tip_left: np.ndarray
    pos_tip_right: np.ndarray
    neg: np.ndarray
    neg_tips: np.ndarray
    front_full: np.ndarray
    back_full: np.ndarray
    front_tips: np.ndarray
    back_tips: np.ndarray


@dataclass(frozen=True)
class _ArcScore:
    visible: float
    pos: float
    min_end: float
    max_end: float
    contrast: float
    front_edge: float
    back_edge: float
    both_edge: float


def ring_image(image: np.ndarray, visible: np.ndarray) -> RingImage:
    value = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)[..., 2]
    return RingImage(_ring_colors(image), value, visible)


def _ring_colors(image: np.ndarray) -> tuple[np.ndarray, ...]:
    """Return the mask of each ring color."""
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    hue, saturation, value = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    masks: list[np.ndarray] = []
    for color in RING_COLORS:
        mask = np.zeros(hue.shape, bool)
        for low, high in color.hues:
            mask |= (hue >= low) & (hue <= high)
        least, most = color.saturation
        masks.append(mask & (saturation >= least) & (saturation <= most) & (value > color.value))
    return tuple(masks)


def clear_red(rings: RingImage, region: np.ndarray) -> RingImage:
    """Return the ring image without the red ring colors inside the region."""
    masks = tuple(
        mask & ~region if color.hues == RED else mask
        for mask, color in zip(rings.masks, RING_COLORS, strict=True)
    )
    return RingImage(masks, rings.value, rings.visible)


def find_rings(
    rings: RingImage, lattice: Lattice, view: TopView, frame_cells: frozenset[ViewCell]
) -> list[Ring]:
    """Return the rings that do not overlap, best ring first."""
    columns = [column for column, _ in frame_cells]
    rows = [row for _, row in frame_cells]
    scored: list[Ring] = []
    for width in SIZES:
        grid = np.mgrid[
            min(rows) - width : max(rows) + 2, min(columns) - width : max(columns) + 2
        ].reshape(2, -1)
        scores, hidden, damaged = _scores(rings, lattice, grid[1], grid[0], width)
        scored.extend(
            Ring((int(column), int(row)), width, float(score), bool(middle), bool(is_damaged))
            for score, middle, is_damaged, column, row in zip(
                scores, hidden, damaged, grid[1], grid[0], strict=True
            )
            if score > 0
        )
    taken: set[ViewCell] = set()
    found: list[Ring] = []
    for ring in sorted(scored, key=lambda ring: -ring.score):
        if taken.isdisjoint(ring.cells()) and _matches_arc_template(view, ring):
            found.append(ring)
            taken.update(ring.cells())
    return found


def hidden_arc_matches(view: TopView, pos: ViewCell) -> bool:
    """Return True when the outer ends of the cell match the arc template."""
    score = _evaluate_arc_template(view, pos, width=1, hidden_middle=True, damaged=False)
    if score is None:
        return False
    return (
        score.pos >= NO_RING_POS_MIN
        and score.max_end >= NO_RING_POS_MIN
        and score.both_edge >= NO_RING_EDGE_MIN
    )


def _matches_arc_template(view: TopView, ring: Ring) -> bool:
    score = _evaluate_arc_template(
        view, ring.pos, ring.width, ring.hidden_middle, damaged=ring.damaged
    )
    if score is None:
        return False
    weighted_edge = (
        EDGE_FRONT_WEIGHT * score.front_edge + (1.0 - EDGE_FRONT_WEIGHT) * score.back_edge
    )
    if ring.hidden_middle:
        return (
            score.pos >= HIDDEN_POS_MIN
            and score.min_end >= HIDDEN_END_MIN
            and score.contrast >= HIDDEN_CONTRAST_MIN
            and score.front_edge >= HIDDEN_FRONT_EDGE_MIN
            and weighted_edge >= HIDDEN_WEIGHTED_EDGE_MIN
        )
    has_contrast = (
        ring.damaged
        or score.contrast >= FULL_CONTRAST_MIN
        or (score.front_edge >= TINTED_FRONT_EDGE_MIN and score.back_edge >= TINTED_BACK_EDGE_MIN)
    )
    return (
        score.pos >= FULL_POS_MIN
        and score.min_end >= FULL_END_MIN
        and has_contrast
        and score.front_edge >= FULL_FRONT_EDGE_MIN
        and weighted_edge >= FULL_WEIGHTED_EDGE_MIN
    )


def _evaluate_arc_template(
    view: TopView, pos: ViewCell, width: int, hidden_middle: bool, damaged: bool
) -> _ArcScore | None:
    """Evaluate the dual-feature arc template (directional edges + band mask) on TopView.

    Returns None when HUD or frame boundaries hide too much of the arc band to judge.
    """
    template = _arc_template()
    bgr, visible = _canonical_crop(view, pos, width)
    pos_mask = template.pos_tips if hidden_middle else template.pos
    margin = TEMPLATE_SEARCH_MARGIN
    nominal_vis = visible[
        margin : margin + TEMPLATE_HEIGHT, margin : margin + TEMPLATE_WIDTH
    ]
    arc_visible = float((pos_mask & nominal_vis).sum()) / max(int(pos_mask.sum()), 1)
    if arc_visible < ARC_VISIBLE_MIN:
        return None

    color_masks = _ring_colors(bgr)
    any_color = np.logical_or.reduce(color_masks)
    gauge = (any_color | _dark_gauge_mask(bgr)) if damaged else any_color
    edge_labels = _direction_edges(bgr)
    edge_bands = tuple(_edge_near(edge_labels, direction) for direction in range(1, EDGE_DIRECTIONS + 1))

    left_mask = template.pos_tip_left if hidden_middle else template.pos_left
    right_mask = template.pos_tip_right if hidden_middle else template.pos_right
    neg_mask = template.neg_tips if hidden_middle else template.neg
    front_dir = template.front_tips if hidden_middle else template.front_full
    back_dir = template.back_tips if hidden_middle else template.back_full

    best: tuple[float, _ArcScore] | None = None
    for dy in TEMPLATE_SHIFTS_Y:
        for dx in TEMPLATE_SHIFTS_X:
            sy = slice(margin + dy, margin + dy + TEMPLATE_HEIGHT)
            sx = slice(margin + dx, margin + dx + TEMPLATE_WIDTH)
            vis = visible[sy, sx]
            gauge_win = gauge[sy, sx]
            color_win = any_color[sy, sx]

            pos_vis = pos_mask & vis
            pos_total = int(pos_vis.sum())
            if pos_total == 0:
                continue
            pos_share = float((gauge_win & pos_vis).sum()) / pos_total

            left_vis = left_mask & vis
            right_vis = right_mask & vis
            left_share = float((gauge_win & left_vis).sum()) / int(left_vis.sum()) if left_vis.any() else 0.0
            right_share = float((gauge_win & right_vis).sum()) / int(right_vis.sum()) if right_vis.any() else 0.0

            neg_vis = neg_mask & vis
            neg_total = int(neg_vis.sum())
            # Ignore HUD-occluded pixels outside the band so readable units above the HUD pass.
            neg_share = float((color_win & neg_vis).sum()) / neg_total if neg_total >= 10 else 0.0

            best_contrast = -1.0
            for mask in color_masks:
                win = mask[sy, sx]
                pos_one = float((win & pos_vis).sum()) / pos_total
                neg_one = float((win & neg_vis).sum()) / neg_total if neg_total >= 10 else 0.0
                best_contrast = max(best_contrast, pos_one - neg_one)

            front_hits = front_total = back_hits = back_total = 0
            for direction in range(1, EDGE_DIRECTIONS + 1):
                near = edge_bands[direction - 1][sy, sx]
                front_pts = (front_dir == direction) & vis
                front_total += int(front_pts.sum())
                front_hits += int((front_pts & near).sum())
                back_pts = (back_dir == direction) & vis
                back_total += int(back_pts.sum())
                back_hits += int((back_pts & near).sum())

            front_edge = front_hits / front_total if front_total else 0.0
            back_edge = back_hits / back_total if back_total else 0.0
            both_edge = (
                (front_hits + back_hits) / (front_total + back_total)
                if (front_total + back_total)
                else 0.0
            )
            rank = both_edge + pos_share - 0.5 * neg_share
            if best is None or rank > best[0]:
                best = (
                    rank,
                    _ArcScore(
                        visible=arc_visible,
                        pos=pos_share,
                        min_end=min(left_share, right_share),
                        max_end=max(left_share, right_share),
                        contrast=best_contrast,
                        front_edge=front_edge,
                        back_edge=back_edge,
                        both_edge=both_edge,
                    ),
                )
    return None if best is None else best[1]


def _canonical_crop(view: TopView, pos: ViewCell, width: int) -> tuple[np.ndarray, np.ndarray]:
    """Return the BGR crop and visibility mask around the candidate arc at canonical width."""
    origin_x, origin_y = view.origin((pos[0], pos[1] + width))
    canon_w = TEMPLATE_WIDTH + 2 * TEMPLATE_SEARCH_MARGIN
    canon_h = TEMPLATE_HEIGHT + 2 * TEMPLATE_SEARCH_MARGIN
    crop_w = canon_w * width
    crop_h = canon_h * width
    x0 = origin_x - TEMPLATE_SEARCH_MARGIN * width
    y0 = origin_y - (TEMPLATE_TOP_PAD + TEMPLATE_SEARCH_MARGIN) * width
    x1, y1 = x0 + crop_w, y0 + crop_h
    height, image_w = view.image.shape[:2]

    raw_bgr = np.zeros((crop_h, crop_w, 3), np.uint8)
    raw_vis = np.zeros((crop_h, crop_w), bool)
    sy0, sy1 = max(0, y0), min(height, y1)
    sx0, sx1 = max(0, x0), min(image_w, x1)
    if sy0 < sy1 and sx0 < sx1:
        dy0, dx0 = sy0 - y0, sx0 - x0
        raw_bgr[dy0 : dy0 + sy1 - sy0, dx0 : dx0 + sx1 - sx0] = view.image[sy0:sy1, sx0:sx1]
        raw_vis[dy0 : dy0 + sy1 - sy0, dx0 : dx0 + sx1 - sx0] = view.visible[sy0:sy1, sx0:sx1]
    if width == 1:
        return raw_bgr, raw_vis
    bgr = cv2.resize(raw_bgr, (canon_w, canon_h), interpolation=cv2.INTER_AREA)
    vis = cv2.resize(raw_vis.astype(np.uint8), (canon_w, canon_h), interpolation=cv2.INTER_NEAREST) > 0
    return bgr, vis


def _dark_gauge_mask(image: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    low, high = DARK_GAUGE_VALUE
    return (hsv[..., 1] <= DARK_GAUGE_SATURATION_MAX) & (hsv[..., 2] >= low) & (hsv[..., 2] <= high)


def _direction_edges(image: np.ndarray) -> np.ndarray:
    gray = cv2.GaussianBlur(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY), (3, 3), 0)
    edges = cv2.Canny(gray, 30, 90) > 0
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    step = 180.0 / EDGE_DIRECTIONS
    angle = np.degrees(np.arctan2(gy, gx)) % 180.0
    direction = ((angle + step / 2.0) // step).astype(np.uint8) % EDGE_DIRECTIONS + 1
    return np.where(edges, direction, 0).astype(np.uint8)


def _edge_near(labels: np.ndarray, direction: int) -> np.ndarray:
    size = 2 * EDGE_TOLERANCE + 1
    return cv2.dilate((labels == direction).astype(np.uint8), np.ones((size, size), np.uint8)) > 0


@functools.cache
def _arc_template() -> _ArcTemplate:
    xs = (np.arange(TEMPLATE_WIDTH) + 0.5) / TEMPLATE_WIDTH
    ys = (np.arange(TEMPLATE_HEIGHT) + 0.5 - TEMPLATE_TOP_PAD) / TEMPLATE_WIDTH
    across, back = np.meshgrid(xs, ys)
    middle = across - 0.5

    v_front = BAND_FRONT[0] + BAND_FRONT[1] * middle**2
    v_back = BAND_BACK[0] + BAND_BACK[1] * middle**2

    in_span = (across >= BAND_ENDS[0]) & (across <= BAND_ENDS[1])
    left_full = in_span & (across <= 0.35)
    right_full = in_span & (across >= 0.65)
    left_tip = (across >= 0.11) & (across <= 0.25)
    right_tip = (across >= 0.75) & (across <= 0.89)
    tips = left_tip | right_tip

    pos = in_span & (back >= v_back + 0.015) & (back <= v_front - 0.015)
    pos_tips = tips & (back >= v_back + 0.01) & (back <= v_front - 0.01)

    gap = 0.05
    neg_thick = 0.075
    neg_below = in_span & (back >= v_front + gap) & (back <= v_front + gap + neg_thick)
    neg_above_ends = (
        (left_full | right_full) & (back <= v_back - gap) & (back >= v_back - gap - neg_thick)
    )
    neg_tips = tips & (
        ((back >= v_front + gap) & (back <= v_front + gap + neg_thick))
        | ((back <= v_back - gap) & (back >= v_back - gap - neg_thick))
    )

    front_dir = np.zeros((TEMPLATE_HEIGHT, TEMPLATE_WIDTH), np.uint8)
    back_dir = np.zeros((TEMPLATE_HEIGHT, TEMPLATE_WIDTH), np.uint8)
    step_deg = 180.0 / EDGE_DIRECTIONS
    start_x = int(round(0.11 * TEMPLATE_WIDTH))
    end_x = int(round(0.89 * TEMPLATE_WIDTH))
    for px in range(start_x, end_x + 1):
        u = (px + 0.5) / TEMPLATE_WIDTH
        m = u - 0.5
        vf = BAND_FRONT[0] + BAND_FRONT[1] * m**2
        dvf = 2.0 * BAND_FRONT[1] * m
        pyf = int(round(vf * TEMPLATE_WIDTH + TEMPLATE_TOP_PAD))
        if 0 <= pyf < TEMPLATE_HEIGHT:
            ang = float(np.degrees(np.arctan2(1.0, -dvf)) % 180.0)
            front_dir[pyf, px] = int(((ang + step_deg / 2.0) // step_deg) % EDGE_DIRECTIONS) + 1
        vb = BAND_BACK[0] + BAND_BACK[1] * m**2
        dvb = 2.0 * BAND_BACK[1] * m
        pyb = int(round(vb * TEMPLATE_WIDTH + TEMPLATE_TOP_PAD))
        if 0 <= pyb < TEMPLATE_HEIGHT:
            ang = float(np.degrees(np.arctan2(1.0, -dvb)) % 180.0)
            back_dir[pyb, px] = int(((ang + step_deg / 2.0) // step_deg) % EDGE_DIRECTIONS) + 1

    full_x = (across >= BAND_ENDS[0] + 0.02) & (across <= BAND_ENDS[1] - 0.02)
    return _ArcTemplate(
        pos=pos,
        pos_left=pos & left_full,
        pos_right=pos & right_full,
        pos_tips=pos_tips,
        pos_tip_left=pos_tips & left_tip,
        pos_tip_right=pos_tips & right_tip,
        neg=neg_below | neg_above_ends,
        neg_tips=neg_tips,
        front_full=np.where(full_x, front_dir, 0),
        back_full=np.where(full_x, back_dir, 0),
        front_tips=np.where(tips, front_dir, 0),
        back_tips=np.where(tips, back_dir, 0),
    )


def sample(
    mask: np.ndarray, visible: np.ndarray, xs: np.ndarray, ys: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Return the mask value and the visibility at each point."""
    height, width = mask.shape
    columns = np.floor(xs).astype(int)
    rows = np.floor(ys).astype(int)
    inside = (columns >= 0) & (columns < width) & (rows >= 0) & (rows < height)
    columns, rows = np.clip(columns, 0, width - 1), np.clip(rows, 0, height - 1)
    shown = inside & visible[rows, columns]
    return mask[rows, columns] & shown, shown


@dataclass(frozen=True)
class _Arc:
    lattice: Lattice
    visible: np.ndarray
    us: np.ndarray
    bottoms: np.ndarray
    rise: np.ndarray
    width: int

    def points(self, shift: float) -> tuple[np.ndarray, np.ndarray]:
        return self.lattice.project_many(self.us, self.bottoms - self.width * (self.rise + shift))

    def band(self, mask: np.ndarray, shift: float) -> tuple[np.ndarray, np.ndarray]:
        hits = np.zeros(self.us.shape, bool)
        shown = np.zeros(self.us.shape, bool)
        for offset in RING_THICKNESS:
            hit, seen = sample(mask, self.visible, *self.points(offset + shift))
            hits |= hit
            shown |= seen
        return hits, shown


def _arc(
    lattice: Lattice,
    visible: np.ndarray,
    columns: np.ndarray,
    rows: np.ndarray,
    width: int,
    across: np.ndarray,
) -> _Arc:
    return _Arc(
        lattice,
        visible,
        columns[:, None] + width * across[None, :],
        (rows + width)[:, None],
        (RING_DEPTH + RING_CURVE * (across - 0.5) ** 2)[None, :],
        width,
    )


def _scores(
    rings: RingImage, lattice: Lattice, columns: np.ndarray, rows: np.ndarray, width: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return the ring score, hidden-middle flag, and damaged-gauge flag of each anchor.

    The score is the share of arc points on the ring colors, less the share next to the
    arc. It is 0 when too little of the arc is visible or no color passes. A ring is a
    thin arc. A range effect fills the whole cell, so its color also shows below the arc
    and above the two ends of the arc, where the sprite seldom is.
    """
    across = np.linspace(*RING_SPAN, RING_SAMPLES)
    arc = _arc(lattice, rings.visible, columns, rows, width, across)
    ends = [
        _arc(lattice, rings.visible, columns, rows, width, np.linspace(*span, END_SAMPLES))
        for span in END_SPANS
    ]
    outer = np.abs(across - 0.5) >= RING_END
    bands = [arc.band(mask, 0.0) for mask in rings.masks]
    shown = bands[0][1]
    enough = shown.sum(axis=1) >= RING_VISIBLE * len(across)

    def share(mask: np.ndarray, on: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        sides = np.stack([_shares(*end.band(mask, 0.0)) for end in ends])
        whole = _shares(on, shown)
        hidden = (sides.min(axis=0) >= END_ON) & (whole < RING_ON)
        return np.where(hidden, np.maximum(whole, sides.mean(axis=0)), whole), hidden

    best = np.zeros(len(columns))
    hidden_middle = np.zeros(len(columns), bool)
    for mask, (on, _) in zip(rings.masks, bands, strict=True):
        on_arc, hidden = share(mask, on)
        below = _shares(arc.band(mask, -RING_BELOW)[0], shown)
        above = _shares(arc.band(mask, RING_ABOVE)[0][:, outer], shown[:, outer])
        passed = (
            enough & (on_arc >= RING_ON) & (below <= RING_BELOW_OFF) & (above <= RING_ABOVE_OFF)
        )
        score = on_arc - np.maximum(below, above)
        better = passed & (score > best)
        best = np.where(better, score, best)
        hidden_middle = np.where(better, hidden, hidden_middle)
    gauge = _gauge(rings, arc, np.stack([on for on, _ in bands]), shown, enough)
    better = gauge > best
    return np.where(better, gauge, best), hidden_middle & ~better, better


def _gauge(
    rings: RingImage, arc: _Arc, hits: np.ndarray, shown: np.ndarray, enough: np.ndarray
) -> np.ndarray:
    """Return the score of each anchor as a gauge of two colors.

    The ring is an HP gauge. One color fills it to the HP share and a darker color fills
    the rest. The sprite of the unit often has the color of the gauge above the arc
    ends, so only the clear ground below the arc separates the gauge from a range effect.
    """
    second = _second_run(hits)
    third = _second_run(np.where(second[None], hits, False))
    first = hits.any(axis=0) & ~second
    level = _values(rings.value, *arc.points(0.0))
    fill = (level * first).sum(axis=1) / np.maximum(first.sum(axis=1), 1)
    rest = (level * second).sum(axis=1) / np.maximum(second.sum(axis=1), 1)
    on_arc = _shares(hits.any(axis=0), shown)
    below = _shares(arc.band(rings.any_color, -RING_BELOW)[0], shown)
    passed = (
        enough
        & (on_arc >= RING_ON)
        & (below <= GAUGE_BELOW_OFF)
        & second.any(axis=1)
        & ~third.any(axis=1)
        & (rest <= GAUGE_REST * fill)
    )
    return np.where(passed, on_arc - below, 0.0)


def _second_run(hits: np.ndarray) -> np.ndarray:
    """Return the arc points after the first change of ring color, for each anchor."""
    labels = np.where(hits.any(axis=0), hits.argmax(axis=0), -1)
    on = labels >= 0
    steps: np.ndarray = np.indices(labels.shape)[1]
    last = np.maximum.accumulate(np.where(on, steps, 0), axis=1)
    filled = np.take_along_axis(labels, last, axis=1)
    started = np.logical_or.accumulate(on, axis=1)
    changes = np.zeros(on.shape, bool)
    changes[:, 1:] = (filled[:, 1:] != filled[:, :-1]) & on[:, 1:] & started[:, :-1]
    return np.logical_or.accumulate(changes, axis=1) & on


def _values(channel: np.ndarray, xs: np.ndarray, ys: np.ndarray) -> np.ndarray:
    height, width = channel.shape
    columns = np.clip(np.floor(xs).astype(int), 0, width - 1)
    rows = np.clip(np.floor(ys).astype(int), 0, height - 1)
    return channel[rows, columns].astype(np.float64)


def _shares(hits: np.ndarray, shown: np.ndarray) -> np.ndarray:
    """Return the share of the shown points that are hits, for each row."""
    return hits.sum(axis=1) / np.maximum(shown.sum(axis=1), 1)
