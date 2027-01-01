"""The options in the scroll areas of the series list and the story stage list.

Each option is found by its own picture: a series by its logo, a stage by its number. The
distance to another option is never used, so a new series or a changed layout moves no result.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from functools import cache

import cv2
import numpy as np

from ggge_ai_2.interpreter.elements.region import TEMPLATES, template
from ggge_ai_2.screenmodel.contract import Rect
from ggge_ai_2.screenmodel.scroll_order import Difficulty, Series, Stage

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
    Series.G_RECONGUISTA: 1,
}

# The stage strip ends where the information panel starts.
STRIP_RIGHT = 1330
# The platforms stand at two heights in turn. These are the tops of the numbers.
NUMBER_TOPS = (640, 700)
NUMBER_HEIGHT = 55
NUMBER_SLACK = 3
# The background gives up to 0.81 for a "1". The digits of 61 stage lists give 0.91 or more.
DIGIT_SCORE = 0.86
DIGIT_PADDING = 4
DIGIT_GAP = 20
# A number nearer to the edge of the strip can miss a digit: "12" then reads as "1".
NUMBER_MARGIN = 40
# From the top of the number: the label 'HARD' above it and the platform below it.
LABEL_ROWS = (-66, -8)
LABEL_HALF_WIDTH = 76
LABEL_SLACK = (6, 4)
HARD_HUES = (169, 5)
HARD_SATURATION = 100
# The label 'HARD' gives 0.91 or more, and 0.77 or more under a padlock. Everything else gives
# 0.26 or less.
LABEL_SCORE = 0.6
RING_ROWS = (112, 222)
RING_HALF_WIDTH = 125
RING_LOW = (16, 61, 131)
RING_HIGH = (35, 255, 255)
# The ring pulses. The selected stage gives 0.69 or more, the others give 0.08 or less.
RING_SCORE = 0.4


# From the top of the number: the padlock, the stars and the badge below it.
PADLOCK_ROWS = (125, 200)
PADLOCK_SCORE = 0.85
LOCKED_NUMBER_HALF_WIDTH = 45
# The picture behind a locked stage moves and can be brighter than its texts, but the texts have
# constant colors.
LOCKED_NUMBER_COLOR = (88, 89, 89)
LOCKED_HARD_COLOR = (21, 12, 89)
LOCKED_COLOR_TOLERANCE = 6
# A JPEG image moves some pixels out of the tolerance.
LOCKED_DIGIT_SCORE = 0.7
STAR_ROWS = (62, 98)
STAR_HALF_WIDTH = 75
STAR_LOW = (14, 91, 151)
STAR_HIGH = (34, 255, 255)
STAR_WIDTH = 10
STAR_COLUMN = 5
BADGE_ROWS = (190, 235)
BADGE_HALF_WIDTH = 90
BADGE_SCORE = 0.8


class StageState(StrEnum):
    LOCKED = "locked"
    OPEN = "open"
    CLEAR = "clear"
    COMPLETE = "complete"


@dataclass(frozen=True)
class StageNode:
    stage: Stage
    selected: bool
    box: Rect
    # None when the edge of the strip cuts the stars and the badge.
    state: StageState | None
    # The gold stars only. A 'HARD' stage has a fourth star of another color. None also for a
    # complete stage without stars, which is a guest battle.
    stars: int | None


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


def stage_nodes(image: np.ndarray) -> list[StageNode]:
    """Return each stage whose number shows, from left to right."""
    strip = image[:, :STRIP_RIGHT]
    found: list[StageNode] = []
    for top in NUMBER_TOPS:
        locks = list(_padlocks(strip, top))
        for centre in locks:
            number = _locked_number(strip, centre, top)
            if number is not None:
                found.append(_node(strip, number, centre, top, locked=True))
        for number, left, right in _numbers(strip, top):
            centre = (left + right) // 2
            if all(abs(centre - lock) > LOCKED_NUMBER_HALF_WIDTH for lock in locks):
                found.append(_node(strip, number, centre, top, locked=False))
    return sorted(found, key=lambda node: node.box[0])


def _node(strip: np.ndarray, number: int, centre: int, top: int, *, locked: bool) -> StageNode:
    hard = (_has_locked_hard_label if locked else _has_hard_label)(strip, centre, top)
    difficulty = Difficulty.HARD if hard else Difficulty.NORMAL
    box = (
        max(0, centre - RING_HALF_WIDTH),
        top + LABEL_ROWS[0],
        min(STRIP_RIGHT, centre + RING_HALF_WIDTH),
        top + RING_ROWS[1],
    )
    whole = BADGE_HALF_WIDTH <= centre <= STRIP_RIGHT - BADGE_HALF_WIDTH
    state, stars = None, None
    if locked:
        state, stars = StageState.LOCKED, 0
    elif whole:
        state, stars = _state(strip, centre, top), _stars(strip, centre, top)
        if state is StageState.COMPLETE and stars == 0:
            stars = None
    return StageNode(Stage(difficulty, number), _has_ring(strip, centre, top), box, state, stars)


def _padlocks(strip: np.ndarray, top: int) -> Iterator[int]:
    """Return the center of each padlock in one row."""
    shape = template("stage_padlock")
    rows = strip[top + PADLOCK_ROWS[0] : top + PADLOCK_ROWS[1]].min(axis=2)
    found = cv2.matchTemplate(rows, shape, cv2.TM_CCOEFF_NORMED)
    scores = np.asarray(found.max(axis=0), dtype=np.float32)
    width = shape.shape[1]
    while float(scores.max()) >= PADLOCK_SCORE:
        x = int(np.argmax(scores))
        yield x + width // 2
        scores[max(0, x - width) : x + width] = 0


def _locked_number(strip: np.ndarray, centre: int, top: int) -> int | None:
    rows = strip[top - NUMBER_SLACK : top + NUMBER_HEIGHT + NUMBER_SLACK]
    half = LOCKED_NUMBER_HALF_WIDTH
    area = _cut(rows, centre - half, centre + half)
    digits = _digits(_of_color(area, LOCKED_NUMBER_COLOR), LOCKED_DIGIT_SCORE)
    return int("".join(digit for *_, digit in digits)) if digits else None


def _has_locked_hard_label(strip: np.ndarray, centre: int, top: int) -> bool:
    letters = _of_color(_label_area(strip, centre, top), LOCKED_HARD_COLOR)
    return _label_score(letters) >= LABEL_SCORE


def _of_color(area: np.ndarray, color: tuple[int, int, int]) -> np.ndarray:
    """Return white where the image has this color and black elsewhere."""
    away = np.abs(area.astype(np.int16) - np.array(color)).max(axis=2)
    return np.where(away <= LOCKED_COLOR_TOLERANCE, 255, 0).astype(np.uint8)


def _state(strip: np.ndarray, centre: int, top: int) -> StageState:
    rows = strip[top + BADGE_ROWS[0] : top + BADGE_ROWS[1]].min(axis=2)
    area = rows[:, centre - BADGE_HALF_WIDTH : centre + BADGE_HALF_WIDTH]
    for state in (StageState.COMPLETE, StageState.CLEAR):
        shape = template(f"stage_badge_{state.value}")
        _, best, _, _ = cv2.minMaxLoc(cv2.matchTemplate(area, shape, cv2.TM_CCOEFF_NORMED))
        if best >= BADGE_SCORE:
            return state
    return StageState.OPEN


def _stars(strip: np.ndarray, centre: int, top: int) -> int:
    rows = strip[top + STAR_ROWS[0] : top + STAR_ROWS[1]]
    area = rows[:, centre - STAR_HALF_WIDTH : centre + STAR_HALF_WIDTH]
    gold = cv2.inRange(cv2.cvtColor(area, cv2.COLOR_BGR2HSV), STAR_LOW, STAR_HIGH) > 0
    columns = "".join("#" if count >= STAR_COLUMN else " " for count in gold.sum(axis=0))
    return sum(len(run) >= STAR_WIDTH for run in columns.split())


def _numbers(strip: np.ndarray, top: int) -> Iterator[tuple[int, int, int]]:
    """Return each number in one row with its left and right edge."""
    rows = strip[top - NUMBER_SLACK : top + NUMBER_HEIGHT + NUMBER_SLACK].min(axis=2)
    groups: list[list[tuple[int, int, str]]] = []
    for item in _digits(rows, DIGIT_SCORE):
        if groups and item[0] - groups[-1][-1][1] < DIGIT_GAP:
            groups[-1].append(item)
        else:
            groups.append([item])
    for group in groups:
        left, right = group[0][0], group[-1][1]
        if left >= NUMBER_MARGIN and right <= strip.shape[1] - NUMBER_MARGIN:
            yield int("".join(digit for *_, digit in group)), left, right


def _digits(rows: np.ndarray, limit: float) -> list[tuple[int, int, str]]:
    """Return each digit with its left and right edge, from left to right."""
    seen: list[tuple[float, int, int, str]] = []
    for digit in "0123456789":
        shape = template(f"stage_digit_{digit}")
        found = cv2.matchTemplate(rows, shape, cv2.TM_CCOEFF_NORMED)
        scores = np.asarray(found.max(axis=0), dtype=np.float32)
        width = shape.shape[1] - 2 * DIGIT_PADDING
        while (score := float(scores.max())) >= limit:
            x = int(scores.argmax())
            seen.append((score, x + DIGIT_PADDING, x + DIGIT_PADDING + width, digit))
            scores[max(0, x - width // 2) : x + width // 2 + 1] = 0
    digits: list[tuple[int, int, str]] = []
    for _, left, right, digit in sorted(seen, reverse=True):
        if all(right <= a + DIGIT_PADDING or left >= b - DIGIT_PADDING for a, b, _ in digits):
            digits.append((left, right, digit))
    return sorted(digits)


def _has_hard_label(strip: np.ndarray, centre: int, top: int) -> bool:
    hue, saturation, value = cv2.split(
        cv2.cvtColor(_label_area(strip, centre, top), cv2.COLOR_BGR2HSV)
    )
    low, high = HARD_HUES
    red = ((hue >= low) | (hue <= high)) & (saturation > HARD_SATURATION)
    return _label_score(np.where(red, value, 0).astype(np.uint8)) >= LABEL_SCORE


def _label_area(strip: np.ndarray, centre: int, top: int) -> np.ndarray:
    dx, dy = LABEL_SLACK
    half = LABEL_HALF_WIDTH + dx
    rows = strip[top + LABEL_ROWS[0] - dy : top + LABEL_ROWS[1] + dy]
    return _cut(rows, centre - half, centre + half)


def _label_score(letters: np.ndarray) -> float:
    found = cv2.matchTemplate(letters, template("stage_label_hard"), cv2.TM_CCOEFF_NORMED)
    _, best, _, _ = cv2.minMaxLoc(np.where(np.isfinite(found), found, 0.0))
    return float(best)


def _has_ring(strip: np.ndarray, centre: int, top: int) -> bool:
    rows = strip[top + RING_ROWS[0] : top + RING_ROWS[1]]
    area = _cut(rows, centre - RING_HALF_WIDTH, centre + RING_HALF_WIDTH)
    yellow = cv2.inRange(cv2.cvtColor(area, cv2.COLOR_BGR2HSV), RING_LOW, RING_HIGH) > 0
    ring = template("mask_stage_ring") > 0
    return float(yellow[ring].mean()) >= RING_SCORE


def _cut(rows: np.ndarray, left: int, right: int) -> np.ndarray:
    """Return the columns from left to right, with black outside the image."""
    before, after = max(0, -left), max(0, right - rows.shape[1])
    inside = rows[:, max(0, left) : right]
    return cv2.copyMakeBorder(inside, 0, 0, before, after, cv2.BORDER_CONSTANT)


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
