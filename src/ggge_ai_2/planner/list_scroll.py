from __future__ import annotations

from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import ClassVar

import numpy as np

from ggge_ai_2.belief.contract import SectionSlice
from ggge_ai_2.screenmodel.contract import ScrollStructure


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
# Downscale only horizontally for the coarse search so vertical alignment stays exact to 1 row.
COARSE_COLUMNS = 8
# Full-resolution window checked around a header-derived shift anchor.
ANCHOR_WINDOW = 4
# The mean gray difference of the shared rows of two views of one list. A swipe that is
# still in motion gave up to 4.9 on the test phone.
MAX_RESIDUAL = 8.0
# A close of '武裝詳情' can leave the list a few rows off.
BACK_ROWS = 12


def list_shift(
    previous: np.ndarray,
    current: np.ndarray,
    *,
    anchor: int | None = None,
) -> int | None:
    """Return how many rows the content moved up from the previous view to the current
    view, or None when the two views share no rows of one list."""
    height = previous.shape[0]
    if current.shape != previous.shape:
        return None
    max_shift = height - LEAST_OVERLAP
    if max_shift < -BACK_ROWS:
        return None
    if anchor is not None:
        lo = max(-BACK_ROWS, anchor - ANCHOR_WINDOW)
        hi = min(max_shift, anchor + ANCHOR_WINDOW)
        if lo <= hi:
            anchored = min(
                range(lo, hi + 1),
                key=lambda rows: (_residual(previous, current, rows), abs(rows - anchor)),
            )
            if _residual(previous, current, anchored) <= MAX_RESIDUAL:
                return anchored
    strip_previous = _horizontal_strip(previous)
    strip_current = _horizontal_strip(current)
    shifts = range(-BACK_ROWS, max_shift + 1)
    scores = [_residual(strip_previous, strip_current, shift) for shift in shifts]
    candidates = _local_minima(shifts, scores, MAX_RESIDUAL * 2)
    if not candidates:
        return None
    shift = min(candidates, key=lambda rows: (_residual(previous, current, rows), abs(rows)))
    if _residual(previous, current, shift) > MAX_RESIDUAL:
        return None
    return shift


def _horizontal_strip(view: np.ndarray) -> np.ndarray:
    """Average columns into COARSE_COLUMNS vertical strips while keeping every row intact."""
    if view.ndim != 2 or view.shape[1] == 0:
        return view.astype(np.float32)
    cols = min(COARSE_COLUMNS, view.shape[1])
    width = (view.shape[1] // cols) * cols
    cut = view[:, :width].astype(np.float32)
    return cut.reshape(view.shape[0], cols, width // cols).mean(axis=2)


def _local_minima(shifts: Sequence[int], scores: Sequence[float], ceiling: float) -> list[int]:
    """Return candidate shifts at local minima whose coarse score is at most 'ceiling'."""
    candidates: list[int] = []
    index = 0
    count = len(scores)
    while index < count:
        end = index + 1
        while end < count and scores[end] == scores[index]:
            end += 1
        left_ok = index == 0 or scores[index] < scores[index - 1]
        right_ok = end == count or scores[index] < scores[end]
        if left_ok and right_ok and scores[index] <= ceiling:
            plateau = shifts[index:end]
            center = min(plateau, key=abs)
            candidates.append(center)
            if plateau[0] != center:
                candidates.append(plateau[0])
            if plateau[-1] != center:
                candidates.append(plateau[-1])
        index = end
    return candidates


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

    def observe(
        self,
        view: np.ndarray,
        at_top: bool,
        frame_seq: int,
        *,
        anchor: int | None = None,
    ) -> bool:
        """Return True when the caller must keep the elements of this frame at 'offset'.

        'at_top' tells if the frame shows the first header of the list. Only the first
        frame uses it. 'anchor' is an optional UI-derived shift hint (positive = content up).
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
            back = list_shift(view, self._view, anchor=None if anchor is None else -anchor)
            shift = None if back is None else -back
        else:
            shift = list_shift(self._view, view, anchor=anchor)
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


@dataclass
class _ItemRecord[Item]:
    position: int
    key: Hashable
    item: Item


@dataclass
class SectionedScroll[Section: StrEnum, Item]:
    """Scroll a sectioned list declared in screenmodel and stitch complete items across frames."""

    structure: ScrollStructure
    section_type: type[Section]
    same_rows: int = 6
    max_low_confidence: int = 3
    header_conflict: str = "one header reads in two ways"
    item_conflict: str = "one element reads in two ways"
    low_confidence_reason: str = "low confidence list reading"

    _scroll: ListScroll = field(default_factory=ListScroll, init=False)
    _order: tuple[Section, ...] = field(init=False)
    _required: tuple[Section, ...] = field(init=False)
    _last_frame: int | None = field(default=None, init=False)
    _low_confidence: int = field(default=0, init=False)
    _failure: str | None = field(default=None, init=False)
    _prev_headers: dict[Section, int] = field(init=False)
    _headers: dict[int, Section] = field(init=False)
    _items: list[_ItemRecord[Item]] = field(init=False)

    def __post_init__(self) -> None:
        self._order = tuple(self.section_type(section.name) for section in self.structure.sections)
        self._required = tuple(self.section_type(name) for name in self.structure.required)
        self._prev_headers = {}
        self._headers = {}
        self._items = []

    @property
    def offset(self) -> int:
        return self._scroll.offset

    @property
    def rising(self) -> bool:
        return self._scroll.rising

    @property
    def at_end(self) -> bool:
        return self._scroll.at_end

    @property
    def done(self) -> bool:
        return self._scroll.done and self._failure is None

    @property
    def finished(self) -> bool:
        return self._scroll.finished or self._failure is not None

    @property
    def failure(self) -> str | None:
        return self._failure or self._scroll.failure

    def stay(self) -> None:
        self._scroll.stay()

    def next(self) -> ScrollAction:
        return ListDone() if self._failure is not None else self._scroll.next()

    def observe(
        self,
        slices: Sequence[SectionSlice[Section, Item]],
        view: np.ndarray,
        frame_seq: int,
        *,
        top_of: Callable[[Item], int],
        key_of: Callable[[Item], Hashable],
        shift_by: Callable[[Item, int], Item],
        resolve: Callable[[Item, Item], Item | None],
        low_confidence: bool = False,
    ) -> bool:
        """Register one frame and merge its visible section slices into list-row coordinates."""
        if self.finished:
            return False
        if self._last_frame is not None and frame_seq <= self._last_frame:
            return False
        self._last_frame = frame_seq
        if low_confidence:
            self._low_confidence += 1
            if self._low_confidence >= self.max_low_confidence:
                self._failure = self.low_confidence_reason
            return False
        self._low_confidence = 0
        curr_headers = {
            s.section: s.header_top
            for s in slices
            if s.section is not None and s.header_top is not None
        }
        anchor = _header_anchor(self._prev_headers, curr_headers, self.same_rows)
        at_top = self._order[0] in curr_headers
        keep = self._scroll.observe(view, at_top, frame_seq, anchor=anchor)
        if self._scroll.failure is None:
            self._prev_headers = curr_headers
        if not keep:
            return False
        offset = self._scroll.offset
        for s in slices:
            if s.section is None or s.header_top is None:
                continue
            position = _find_position(self._headers, offset + s.header_top, self.same_rows)
            known_header = self._headers.get(position)
            if known_header is not None and known_header is not s.section:
                self._failure = self.header_conflict
                return False
            self._headers[position] = s.section
        for s in slices:
            for raw in s.items:
                position = offset + top_of(raw)
                key = key_of(raw)
                shifted = shift_by(raw, offset)
                record = next(
                    (
                        entry
                        for entry in self._items
                        if entry.key == key and abs(entry.position - position) <= self.same_rows
                    ),
                    None,
                )
                if record is None:
                    self._items.append(_ItemRecord(position, key, shifted))
                    continue
                merged = resolve(record.item, shifted)
                if merged is None:
                    self._failure = self.item_conflict
                    return False
                record.item = merged
        return True

    def headers(self) -> tuple[tuple[int, Section], ...]:
        """Return recorded (list_row, section) pairs in ascending row order."""
        return tuple(sorted(self._headers.items()))

    def find_position(self, key: Hashable, frame_top: int) -> int:
        """Return the canonical list row of an item at 'frame_top' in the current frame."""
        position = self._scroll.offset + frame_top
        return next(
            (
                entry.position
                for entry in self._items
                if entry.key == key and abs(entry.position - position) <= self.same_rows
            ),
            position,
        )

    def section_of(self, position: int) -> Section | None:
        """Return the nearest recorded section header strictly above 'position', or None."""
        above = [(top, section) for top, section in self._headers.items() if top < position]
        return max(above, key=lambda pair: pair[0])[1] if above else None

    def records(self) -> tuple[tuple[Section | None, int, Item], ...]:
        """Return all merged items as (section, position, item) sorted by list row."""
        return tuple(
            (self.section_of(entry.position), entry.position, entry.item)
            for entry in sorted(self._items, key=lambda entry: entry.position)
        )

    def items_in(self, section: Section | None) -> tuple[Item, ...]:
        """Return all merged items belonging to 'section', sorted by list row."""
        return tuple(item for owner, _, item in self.records() if owner is section)

    def header_order_error(self) -> str | None:
        """Return an error when recorded section headers are duplicated or out of declared order."""
        ranks = [self._order.index(section) for _, section in self.headers()]
        if ranks != sorted(ranks) or len(ranks) != len(set(ranks)):
            return "section headers are out of order"
        return None

    def missing_required_header(self) -> str | None:
        """Return an error naming the first declared required section whose header was not seen."""
        seen = set(self._headers.values())
        for section in self._required:
            if section not in seen:
                return f"no header of {section.value}"
        return None


def _header_anchor[Section: StrEnum](
    previous: Mapping[Section, int],
    current: Mapping[Section, int],
    tolerance: int,
) -> int | None:
    """Estimate vertical shift from headers visible in both frames when they agree."""
    deltas = [previous[section] - top for section, top in current.items() if section in previous]
    if not deltas or max(deltas) - min(deltas) > tolerance:
        return None
    return round(sum(deltas) / len(deltas))


def _find_position(known: Mapping[int, object], position: int, tolerance: int) -> int:
    return next((seen for seen in known if abs(seen - position) <= tolerance), position)
