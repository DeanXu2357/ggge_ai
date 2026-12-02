from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

import numpy as np


@dataclass(frozen=True)
class Scroll:
    pass


@dataclass(frozen=True)
class ScrollUp:
    pass


@dataclass(frozen=True)
class ListDone:
    pass


ScrollAction = Scroll | ScrollUp | ListDone

# Two views must share this many rows to give a shift.
LEAST_OVERLAP = 150
# The views downscale by this factor for the coarse search of the shift.
COARSE = 4
# The mean gray difference of the shared rows of two views of one list. A swipe that is
# still in motion gave up to 4.9 on the test phone.
MAX_RESIDUAL = 8.0
# A close of '武裝詳情' can leave the list a few rows off.
BACK_ROWS = 12


def list_shift(previous: np.ndarray, current: np.ndarray) -> int | None:
    """Return how many rows the content moved up from the previous view to the current
    view, or None when the two views share no rows of one list."""
    height = previous.shape[0]
    if current.shape != previous.shape:
        return None
    small_previous = _small(previous)
    small_current = _small(current)
    coarse = range(-BACK_ROWS // COARSE, (height - LEAST_OVERLAP) // COARSE)
    best = min(coarse, key=lambda shift: _residual(small_previous, small_current, shift))
    fine = range(best * COARSE - COARSE, best * COARSE + COARSE + 1)
    shift = min(fine, key=lambda rows: _residual(previous, current, rows))
    if _residual(previous, current, shift) > MAX_RESIDUAL:
        return None
    return shift


def _small(view: np.ndarray) -> np.ndarray:
    rows, columns = view.shape[0] // COARSE, view.shape[1] // COARSE
    cut = view[: rows * COARSE, : columns * COARSE].astype(np.float32)
    return cut.reshape(rows, COARSE, columns, COARSE).mean(axis=(1, 3))


def _residual(previous: np.ndarray, current: np.ndarray, shift: int) -> float:
    height = previous.shape[0]
    if shift >= 0:
        upper, lower = previous[shift:], current[: height - shift]
    else:
        upper, lower = previous[: height + shift], current[-shift:]
    if upper.shape[0] == 0:
        return float("inf")
    return float(np.abs(upper.astype(np.float32) - lower.astype(np.float32)).mean())


@dataclass
class ListScroll:
    """Scroll one list to its top, then to its end, and measure each scroll by its views."""

    MAX_SCROLLS: ClassVar[int] = 30
    # A scroll that moves the list this many rows or fewer is at the end of the list.
    STILL_ROWS: ClassVar[int] = 2

    # The scroll of the last view from the list top, in rows.
    offset: int = field(default=0, init=False)
    failure: str | None = field(default=None, init=False)
    done: bool = field(default=False, init=False)
    _view: np.ndarray | None = field(default=None, init=False)
    _last_frame: int | None = field(default=None, init=False)
    _rising: bool = field(default=False, init=False)
    _scrolled: bool = field(default=False, init=False)
    _scrolls: int = field(default=0, init=False)
    _moved: int | None = field(default=None, init=False)

    @property
    def finished(self) -> bool:
        return self.done or self.failure is not None

    @property
    def rising(self) -> bool:
        return self._rising

    @property
    def at_end(self) -> bool:
        return (
            not self._rising
            and self._scrolled
            and self._moved is not None
            and abs(self._moved) <= self.STILL_ROWS
        )

    def stay(self) -> None:
        """Mark that the caller took an action without scrolling, so a zero shift next frame
        does not end the list."""
        self._scrolled = False

    def observe(self, view: np.ndarray, at_top: bool, frame_seq: int) -> bool:
        """Return True when the caller must keep the elements of this frame at 'offset'.

        'at_top' tells if the frame shows the first header of the list. Only the first
        frame uses it.
        """
        if self._last_frame is not None and frame_seq <= self._last_frame:
            return False
        self._last_frame = frame_seq
        if self.finished:
            return False
        if self._view is None:
            self._view = view
            self._moved = None
            self._rising = not at_top
            return at_top
        if self._rising:
            # 'list_shift' finds a large shift only when the content moves up.
            back = list_shift(view, self._view)
            shift = None if back is None else -back
        else:
            shift = list_shift(self._view, view)
        if shift is None:
            self.failure = "a frame does not register with the frame before"
            return False
        self._view = view
        if self._rising:
            if abs(shift) > self.STILL_ROWS:
                return False
            self._rising = False
            self._scrolled = False
            return True
        self.offset += shift
        self._moved = shift
        return True

    def next(self) -> ScrollAction:
        if self.finished:
            return ListDone()
        if self._rising:
            if self._scrolls >= self.MAX_SCROLLS:
                self.failure = "the list top does not show"
                return ListDone()
            self._scrolls += 1
            return ScrollUp()
        if self.at_end:
            self.done = True
            return ListDone()
        if self._scrolls >= self.MAX_SCROLLS:
            self.failure = "the list end does not show"
            return ListDone()
        self._scrolls += 1
        self._scrolled = True
        return Scroll()
