from __future__ import annotations

import numpy as np

from ggge_ai_2.interpreter.elements.region import Region, template
from ggge_ai_2.interpreter.elements.shape import SHAPE_DIRECTIONS, direction_edges, edge_near

WIDTH, HEIGHT = 2340, 1080
OVERLAY_FRAME_LEFT, OVERLAY_FRAME_RIGHT = 200, 2160
# The frame spans the whole height, so the shape can move only sideways.
OVERLAY_FRAME_REGION: Region = (OVERLAY_FRAME_LEFT / WIDTH, 0.0, OVERLAY_FRAME_RIGHT / WIDTH, 1.0)
# The frame lines lie in four strips along the sides of the overlay, in frame pixels. The
# strips reach past the shape by more than the margin. The edges of the whole overlay take
# 40 ms, and the edges of the strips take a third of that.
OVERLAY_FRAME_STRIPS = (
    (0, 0, WIDTH, 64),
    (0, 996, WIDTH, HEIGHT),
    (140, 64, 360, 996),
    (1992, 64, 2228, 996),
)
# Each strip is cut with this many more pixels on every side, so the edges at the cut are the
# same as the edges in the whole frame.
OVERLAY_FRAME_PAD = 4
# Display cutout insets shift centered modals horizontally between landscape orientations.
OVERLAY_FRAME_MARGIN = 48
OVERLAY_FRAME_SCORE = 0.85


def overlay_frame_edges(image: np.ndarray) -> np.ndarray:
    """Return the direction edges of the frame strips, and 0 elsewhere."""
    height, width = image.shape[:2]
    pad = OVERLAY_FRAME_PAD
    labels = np.zeros((height, width), np.uint8)
    for left, top, right, bottom in OVERLAY_FRAME_STRIPS:
        cut_left, cut_top = max(0, left - pad), max(0, top - pad)
        edges = direction_edges(image[cut_top : bottom + pad, cut_left : right + pad])
        labels[top:bottom, left:right] = edges[
            top - cut_top : bottom - cut_top, left - cut_left : right - cut_left
        ]
    return labels


def overlay_frame_score(image: np.ndarray) -> float:
    """Return the largest share of the template edges that lie on a frame edge of the same direction.

    The template is mostly empty, so the score reads only the template edges. A dense match of
    the whole template takes 60 ms.
    """
    labels = overlay_frame_edges(image)
    shape = template("overlay_frame")
    shifts = range(-OVERLAY_FRAME_MARGIN, OVERLAY_FRAME_MARGIN + 1)
    hits = np.zeros(len(shifts))
    for direction in range(1, SHAPE_DIRECTIONS + 1):
        rows, columns = np.nonzero(shape == direction)
        near = edge_near(labels, direction)
        for index, shift in enumerate(shifts):
            hits[index] += np.count_nonzero(near[rows, columns + OVERLAY_FRAME_LEFT + shift])
    return float(hits.max() / np.count_nonzero(shape))


def has_overlay_frame(image: np.ndarray) -> bool:
    return overlay_frame_score(image) >= OVERLAY_FRAME_SCORE
