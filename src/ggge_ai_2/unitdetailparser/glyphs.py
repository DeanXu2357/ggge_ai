from __future__ import annotations

import functools
from pathlib import Path

import cv2
import numpy as np

TEMPLATES = Path(__file__).resolve().parents[3] / "assets" / "templates" / "unitdetailparser"
Box = tuple[int, int, int, int]

GLYPH_HEIGHT = 32
GLYPH_WIDTH = 28
# The panel behind the numbers is a light gray with a little blue: (215, 199, 193) in BGR.
# Dark text is darker than the panel, and blue text is bluer than the panel.
PANEL_BLUE_LEAD = 22
PANEL_VALUE = 215
# White text has all three channels high. The panel has a low red channel (193), and the
# gradient bars behind the power have a low red or green channel.
WHITE_FLOOR = 205
# A number that fades in or out keeps its shape but loses contrast. So the mask cuts at a
# share of the strongest ink in the box, not at a fixed level.
INK_SHARE = 0.45
MIN_INK = 8
# Commas and dots are lower than half of a digit, so they drop out.
GLYPH_MIN_HEIGHT = 0.5
GLYPH_MIN_AREA = 12
# Two parts that share this share of the narrower width are one glyph, for example the two
# triangles of the raise mark.
SAME_GLYPH_OVERLAP = 0.5
# A digit is about 0.6 times as wide as it is tall. Only full-height shapes are split.
DIGIT_ASPECT = 0.62
GLYPH_TALL = 0.8
GLYPH_SCORE = 0.5
# Two digits of one font score up to 0.93 against each other, so a digit without a template
# reads as another digit, not as an unmatched glyph. The ruled frames show only some digits of these
# fonts, so they take all ten digits from a font that has them. The ruled frames read the
# same with these digits.
DIGITS_FROM = {"card": "column", "mp": "column", "damage": "power"}
# These fonts keep their own digits and take only the missing digits from another font.
# The ruled frames show only some digits of these fonts, and their own digits score higher.
# The SP cost uses the condensed 'column' digits (sp_5/sp_7 score >0.93 against 'column').
DIGITS_FILL = {"skill": "weapon", "sp": "column", "info": "weapon"}


def crop(image: np.ndarray, box: Box) -> np.ndarray:
    left, top, right, bottom = box
    return image[top:bottom, left:right]


def ink_score(area: np.ndarray) -> np.ndarray:
    """Score dark text and blue text on the light panel."""
    pixels = area.astype(np.int32)
    blue_lead = pixels[:, :, 0] - pixels[:, :, 2] - PANEL_BLUE_LEAD
    darkness = PANEL_VALUE - pixels.max(axis=2)
    return np.clip(blue_lead, 0, None) + np.clip(darkness, 0, None)


def contrast_score(area: np.ndarray) -> np.ndarray:
    """Score each pixel by how far its luminance is from the background of the box.

    The median is the background, because the text covers a minority of the box.
    """
    # The score uses the luminance only. A video stream keeps the luminance at full size and
    # the color at half size, so the color blurs the gap of a '6' and the center of an '8'.
    luminance = cv2.cvtColor(np.ascontiguousarray(area), cv2.COLOR_BGR2GRAY).astype(np.int32)
    return np.abs(luminance - int(np.median(luminance)))


def white_score(area: np.ndarray) -> np.ndarray:
    return np.clip(area.min(axis=2).astype(np.int32) - WHITE_FLOOR, 0, None)


def ink_mask(score: np.ndarray) -> np.ndarray | None:
    """Return None when the box holds no ink."""
    peak = int(score.max())
    if peak < MIN_INK:
        return None
    return ((score >= INK_SHARE * peak) * 255).astype(np.uint8)


def glyph_boxes(mask: np.ndarray, split: bool = True) -> list[Box]:
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    parts = sorted(
        (int(x), int(y), int(x + w), int(y + h))
        for x, y, w, h, area in stats[1:count]
        if area >= GLYPH_MIN_AREA
    )
    tallest_part = max((bottom - top for _, top, _, bottom in parts), default=0)
    merged: list[Box] = []
    for part in parts:
        if merged and _same_glyph(merged[-1], part, tallest_part):
            last = merged.pop()
            part = (
                min(last[0], part[0]),
                min(last[1], part[1]),
                max(last[2], part[2]),
                max(last[3], part[3]),
            )
        merged.append(part)
    tallest = max((bottom - top for _, top, _, bottom in merged), default=0)
    return [
        piece
        for box in merged
        if box[3] - box[1] >= GLYPH_MIN_HEIGHT * tallest
        for piece in (_split(box, tallest) if split else [box])
    ]


def _same_glyph(a: Box, b: Box, tallest: int) -> bool:
    """Two full-height glyphs can touch, so they must share most of their width. A short
    part that reaches over another part belongs to it, like the circles of '%'."""
    shared = min(a[2], b[2]) - max(a[0], b[0])
    if shared >= SAME_GLYPH_OVERLAP * max(1, min(a[2] - a[0], b[2] - b[0])):
        return True
    short = min(a[3] - a[1], b[3] - b[1]) < GLYPH_TALL * tallest
    return shared > 0 and short


def _split(box: Box, tallest: int) -> list[Box]:
    """Split a box of touching digits into digit-wide parts."""
    left, top, right, bottom = box
    height, width = bottom - top, right - left
    if height < GLYPH_TALL * tallest:
        return [box]
    parts = max(1, round(width / (DIGIT_ASPECT * height)))
    edges = [left + round(width * k / parts) for k in range(parts + 1)]
    return [(edges[k], top, edges[k + 1], bottom) for k in range(parts)]


def glyph_image(mask: np.ndarray, box: Box) -> np.ndarray:
    """Scale a glyph to the glyph height and center it in the glyph width, so that a narrow
    glyph such as '1' stays narrow."""
    left, top, right, bottom = box
    glyph = mask[top:bottom, left:right]
    width = max(1, min(GLYPH_WIDTH, round(glyph.shape[1] * GLYPH_HEIGHT / glyph.shape[0])))
    scaled = cv2.resize(glyph, (width, GLYPH_HEIGHT), interpolation=cv2.INTER_AREA)
    out = np.zeros((GLYPH_HEIGHT, GLYPH_WIDTH), np.uint8)
    start = (GLYPH_WIDTH - width) // 2
    out[:, start : start + width] = scaled
    return out


@functools.cache
def templates(font: str) -> dict[str, np.ndarray]:
    found: dict[str, np.ndarray] = {}
    for path in sorted(TEMPLATES.glob(f"{font}_*.png")):
        image = cv2.imread(str(path), cv2.IMREAD_GRAYSCALE)
        assert image is not None, path
        found[path.stem.removeprefix(f"{font}_")] = image
    if font in DIGITS_FROM:
        digits = templates(DIGITS_FROM[font])
        found.update({label: image for label, image in digits.items() if label.isdigit()})
    if font in DIGITS_FILL:
        digits = templates(DIGITS_FILL[font])
        found.update(
            {
                label: image
                for label, image in digits.items()
                if label.isdigit() and label not in found
            }
        )
    return found


def similarity(a: np.ndarray, b: np.ndarray) -> float:
    _, best, _, _ = cv2.minMaxLoc(cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED))
    return float(best)


def best_match(a: np.ndarray, b: np.ndarray) -> tuple[float, int]:
    """Return the similarity of 'b' in 'a' and the row of 'a' where 'b' matches best."""
    _, best, _, (_, row) = cv2.minMaxLoc(cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED))
    return float(best), int(row)


def read_glyphs(mask: np.ndarray, font: str, split: bool = True) -> list[str] | None:
    """Return the label of each glyph, or None when a glyph matches no template."""
    labels: list[str] = []
    for box in glyph_boxes(mask, split):
        glyph = glyph_image(mask, box)
        label, score = max(
            ((label, similarity(glyph, template)) for label, template in templates(font).items()),
            key=lambda item: item[1],
        )
        if score < GLYPH_SCORE:
            return None
        labels.append(label)
    return labels


# The ink of a '無' area is one glyph: an area with more ink is text.
NONE_SIZE = 1.5
# A thin or a long part of the ink is a rule of the page, not a glyph.
RULE_HEIGHT = 4
RULE_WIDTH = 120
# The two labeled '無' score 0.74 against each other, and the other sections at most 0.18.
NONE_SCORE = 0.6


def shows_none(area: np.ndarray) -> bool:
    """True when the only text of the area is one '無'."""
    template = templates("none").get("無")
    word = text_ink(area)
    if template is None or word is None:
        return False
    height, width = template.shape
    if word.shape[0] > NONE_SIZE * height or word.shape[1] > NONE_SIZE * width:
        return False
    resized = cv2.resize(word, (width, height), interpolation=cv2.INTER_AREA)
    return similarity(resized, template) >= NONE_SCORE


def text_ink(area: np.ndarray) -> np.ndarray | None:
    """Return the ink mask cut to the box around the text, without the rules of the page."""
    mask = ink_mask(ink_score(area))
    if mask is None:
        return None
    count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    kept = np.zeros_like(mask)
    for index in range(1, count):
        width, height = stats[index, cv2.CC_STAT_WIDTH], stats[index, cv2.CC_STAT_HEIGHT]
        if height >= RULE_HEIGHT and width <= RULE_WIDTH:
            kept[labels == index] = 255
    rows, columns = np.nonzero(kept)
    if rows.size == 0:
        return None
    return kept[rows.min() : rows.max() + 1, columns.min() : columns.max() + 1]
