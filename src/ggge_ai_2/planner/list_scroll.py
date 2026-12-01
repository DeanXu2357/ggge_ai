from __future__ import annotations

from dataclasses import dataclass, field
from typing import ClassVar

import numpy as np

from ggge_ai_2.planner.weapon_skill_survey import ListDone, Scroll, list_shift


@dataclass(frozen=True)
class ScrollUp:
    pass


ScrollAction = Scroll | ScrollUp | ListDone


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
        if self._scrolled and self._moved is not None and abs(self._moved) <= self.STILL_ROWS:
            self.done = True
            return ListDone()
        if self._scrolls >= self.MAX_SCROLLS:
            self.failure = "the list end does not show"
            return ListDone()
        self._scrolls += 1
        self._scrolled = True
        return Scroll()
