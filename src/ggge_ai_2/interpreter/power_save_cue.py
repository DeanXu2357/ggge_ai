from __future__ import annotations

import functools
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from ggge_ai_2.interpreter.contract import Interpreter, Screen, Situation
from ggge_ai_2.stream.contract import Frame

LOCK_ICON_TEMPLATE = (
    Path(__file__).resolve().parents[3] / "assets" / "templates" / "elements" / "game_lock_icon.png"
)
LOCK_ICON_REGION = (1040, 320, 260, 230)
LOCK_ICON_THRESHOLD = 0.75
LOCK_MAX_MEAN = 40.0
DIM_MAX_MEAN = 20.0
# Dark loading screens have low mean gray while white text stays bright, whereas a dimmed
# screen scales the whole frame down uniformly.
DIM_LOW_QUANTILE = 0.05
DIM_HIGH_QUANTILE = 0.999
DIM_MAX_HIGHLIGHT = 80
DIM_MIN_SPAN = 8
DIM_MACRO_GRID = (32, 18)
# Tile averaging suppresses per-pixel noise while preserving screen layout contrast.
DIM_MIN_MACRO_STD = 0.5
# Contrast stretching before Canny catches dimmed UI edges while rejecting smooth gradients.
DIM_MIN_EDGE_SHARE = 0.002


@dataclass(frozen=True)
class DimMetrics:
    mean: float
    highlight: int
    span: int
    macro_std: float
    edge_share: float


@functools.cache
def _lock_icon() -> np.ndarray:
    template = cv2.imread(str(LOCK_ICON_TEMPLATE))
    if template is None:
        raise FileNotFoundError(LOCK_ICON_TEMPLATE)
    return np.asarray(template)


def lock_icon_score(image: np.ndarray) -> float:
    x, y, w, h = LOCK_ICON_REGION
    patch = image[y : y + h, x : x + w]
    _, best, _, _ = cv2.minMaxLoc(cv2.matchTemplate(patch, _lock_icon(), cv2.TM_CCOEFF_NORMED))
    return best


def _quantiles(gray: np.ndarray) -> tuple[int, int]:
    counts = cv2.calcHist([gray], [0], None, [256], [0, 256]).ravel().astype(np.int64)
    cdf = np.cumsum(counts)
    low = int(np.searchsorted(cdf, int(DIM_LOW_QUANTILE * gray.size)))
    high = int(np.searchsorted(cdf, int(DIM_HIGH_QUANTILE * gray.size)))
    return low, high


def _macro_std(gray: np.ndarray) -> float:
    blocks = cv2.resize(gray.astype(np.float32), DIM_MACRO_GRID, interpolation=cv2.INTER_AREA)
    return float(blocks.std())


def _stretched_edge_share(gray: np.ndarray, low: int, high: int) -> float:
    if high <= low:
        return 0.0
    lut = np.clip((np.arange(256, dtype=np.float32) - low) * (255.0 / (high - low)), 0, 255).astype(
        np.uint8
    )
    stretched = cv2.LUT(gray, lut)
    edges = cv2.Canny(cv2.GaussianBlur(stretched, (5, 5), 0), 40, 120)
    return cv2.countNonZero(edges) / edges.size


def dim_metrics(image: np.ndarray) -> DimMetrics:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    low, high = _quantiles(gray)
    return DimMetrics(
        mean=float(gray.mean()),
        highlight=high,
        span=high - low,
        macro_std=_macro_std(gray),
        edge_share=_stretched_edge_share(gray, low, high),
    )


def power_save_screen(image: np.ndarray) -> Screen | None:
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    mean = float(gray.mean())
    if mean <= LOCK_MAX_MEAN and lock_icon_score(image) >= LOCK_ICON_THRESHOLD:
        return Screen.POWER_SAVE_LOCK
    if mean >= DIM_MAX_MEAN:
        return None
    low, high = _quantiles(gray)
    if high >= DIM_MAX_HIGHLIGHT or high - low < DIM_MIN_SPAN:
        return None
    if _macro_std(gray) < DIM_MIN_MACRO_STD:
        return None
    if _stretched_edge_share(gray, low, high) < DIM_MIN_EDGE_SHARE:
        return None
    return Screen.POWER_SAVE_DIM


@dataclass(frozen=True)
class PowerSaveCueInterpreter:
    inner: Interpreter

    def interpret(self, frame: Frame, candidates: frozenset[Screen]) -> Situation | None:
        screen = power_save_screen(frame.image)
        if screen is not None:
            return Situation(frame.seq, screen, None)
        return self.inner.interpret(frame, candidates)
