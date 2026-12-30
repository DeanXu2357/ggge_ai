"""The options in the scroll area of the series list.

Each series is found by its own logo. The distance to another one is never used, so a new series
or a changed layout moves no result.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from functools import cache

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.region import TEMPLATES
from ggge_ai_2.screenmodel.contract import Rect
from ggge_ai_2.screenmodel.scroll_order import Series

# The logos are matched in a smaller image, because a masked match is slow.
LOGO_SCALE = 3
# An own logo gives 0.88 or more. A wrong one gives 0.73 or less, except among the 'SEED' logos.
LOGO_SCORE = 0.77
# The logo of 'SEED' gives 0.90 on the tile of a sequel and 0.97 on its own tile.
SEED_SCORE = 0.93
# The rows of the logos in each of the three rows of tiles.
LOGO_ROWS: Mapping[int, tuple[int, int]] = {0: (172, 300), 1: (468, 596), 2: (767, 895)}
LOGO_ROW: Mapping[Series, int] = {
    Series.GUNDAM: 1,
    Series.ZETA: 1,
    Series.SEED: 0,
    Series.SEED_RECOLLECTION: 0,
    Series.SEED_DESTINY: 0,
    Series.ZZ: 1,
    Series.WING: 2,
    Series.ENDLESS_WALTZ: 2,
    Series.X: 0,
    Series.WITCH: 2,
    Series.ORPHANS: 0,
    Series.G_GUNDAM: 2,
    Series.DOUBLE_O: 2,
    Series.CHARS_COUNTERATTACK: 1,
    Series.UNICORN: 1,
    Series.HATHAWAY: 0,
    Series.AGE: 2,
    Series.NARRATIVE: 1,
    Series.F91: 1,
    Series.VICTORY: 1,
}


def series_cards(image: np.ndarray) -> Iterator[tuple[Series, Rect]]:
    """Return each series whose whole logo shows, with the box of the logo."""
    rows = {row: _shrink(image[top:bottom]) for row, (top, bottom) in LOGO_ROWS.items()}
    found = [_best_logo(rows[row], series, row) for series, row in LOGO_ROW.items()]
    # The logo of 'SEED' is a part of the logos of its sequels, so the better logo wins a place.
    for score, series, box in found:
        rivals = (s for s, _, other in found if _same_place(box, other))
        limit = SEED_SCORE if series is Series.SEED else LOGO_SCORE
        if score >= limit and score == max(rivals):
            yield series, box


def _best_logo(row_image: np.ndarray, series: Series, row: int) -> tuple[float, Series, Rect]:
    logo, mask = _logo(series)
    found = cv2.matchTemplate(row_image, logo, cv2.TM_CCOEFF_NORMED, mask=mask)
    # A flat patch of the image has no variance and gives no number.
    _, score, _, (x, y) = cv2.minMaxLoc(np.where(np.isfinite(found), found, 0.0))
    left, top = x * LOGO_SCALE, LOGO_ROWS[row][0] + y * LOGO_SCALE
    height, width = logo.shape[:2]
    return score, series, (left, top, left + width * LOGO_SCALE, top + height * LOGO_SCALE)


def _same_place(a: Rect, b: Rect) -> bool:
    height, width = a[3] - a[1], a[2] - a[0]
    return abs(a[0] - b[0]) < width // 2 and abs(a[1] - b[1]) < height


def _shrink(image: np.ndarray) -> np.ndarray:
    height, width = image.shape[0] // LOGO_SCALE, image.shape[1] // LOGO_SCALE
    return cv2.resize(image, (width, height), interpolation=cv2.INTER_AREA).astype(np.float32)


@cache
def _logo(series: Series) -> tuple[np.ndarray, np.ndarray]:
    """Return the logo and the mask of its fixed pixels. The mech behind it moves."""
    path = TEMPLATES / f"logo_{series.value}.png"
    picture = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if picture is None:
        raise FileNotFoundError(path)
    mask = (picture[..., 3:] > 0).astype(np.float32)
    return picture[..., :3].astype(np.float32), np.repeat(mask, 3, axis=2)
