from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import ClassVar

from ggge_ai_2.belief.contract import (
    CombinationInfo,
    CombinationSection,
    CombinationSeries,
    CombinationTag,
    ModifierEffects,
)
from ggge_ai_2.planner.list_scroll import ScrollAction, SectionedScroll
from ggge_ai_2.screenmodel.contract import ModelScreen
from ggge_ai_2.screenmodel.screens import scroll_structure

CombinationItem = CombinationTag | CombinationSeries
TAG_SECTIONS = (CombinationSection.MECH_TAGS, CombinationSection.PILOT_TAGS)
SERIES_SECTIONS = (CombinationSection.MECH_SERIES, CombinationSection.PILOT_SERIES)
TAG_COLUMNS = 3
# The list area has room for four series cards in a row. No frame shows a full row.
SERIES_COLUMNS = 4


# The top of each element is a list row: the frame row plus the scroll of the list.
@dataclass(frozen=True)
class SurveyedCombination:
    modifier_effects: ModifierEffects
    mech_tags: tuple[CombinationTag, ...]
    pilot_tags: tuple[CombinationTag, ...]
    mech_series: tuple[CombinationSeries, ...]
    pilot_series: tuple[CombinationSeries, ...]


def _new_scroll() -> SectionedScroll[CombinationSection, CombinationItem]:
    return SectionedScroll(
        structure=scroll_structure(ModelScreen.UNIT_DETAIL_STATE),
        section_type=CombinationSection,
        same_rows=CombinationSurvey.SAME_ROWS,
        max_low_confidence=CombinationSurvey.MAX_LOW_CONFIDENCE,
        item_conflict="one tag reads in two ways",
        low_confidence_reason="low confidence combination info",
    )


@dataclass
class CombinationSurvey:
    """Survey the '組合資訊' tab of one unit, one frame of the tab at a time."""

    # The tops of one element in two frames differ by a few rows.
    SAME_ROWS: ClassVar[int] = 6
    # Stop after this many low-confidence frames in a row rather than scrolling forever.
    MAX_LOW_CONFIDENCE: ClassVar[int] = 3

    _scroll: SectionedScroll[CombinationSection, CombinationItem] = field(
        default_factory=_new_scroll, init=False
    )
    _effects: ModifierEffects | None = field(default=None, init=False)

    @property
    def finished(self) -> bool:
        return self._scroll.finished

    @property
    def failure(self) -> str | None:
        """Why the tab is unread, or None while the tab is not unread."""
        failure = self._scroll.failure
        return self._missing() if failure is None and self._scroll.done else failure

    def observe(self, info: CombinationInfo, frame_seq: int) -> None:
        if self._scroll.observe(
            info.slices,
            info.view,
            frame_seq,
            top_of=lambda item: item.top,
            key_of=lambda item: (type(item), item.column),
            shift_by=_shifted,
            resolve=_merge_item,
            low_confidence=info.low_confidence,
        ):
            if self._effects is None:
                self._effects = info.modifier_effects

    def next(self) -> ScrollAction:
        return self._scroll.next()

    def result(self) -> SurveyedCombination | None:
        if not self.finished or self.failure is not None:
            return None
        assert self._effects is not None, "a tab without a failure has the modifier effects"
        mech_tags, pilot_tags = (self._tags(section) for section in TAG_SECTIONS)
        mech_series, pilot_series = (self._series(section) for section in SERIES_SECTIONS)
        return SurveyedCombination(self._effects, mech_tags, pilot_tags, mech_series, pilot_series)

    def _tags(self, section: CombinationSection) -> tuple[CombinationTag, ...]:
        items = [
            item for item in self._scroll.items_in(section) if isinstance(item, CombinationTag)
        ]
        return tuple(item for row in self._rows(items) for item in row)

    def _series(self, section: CombinationSection) -> tuple[CombinationSeries, ...]:
        items = [
            item for item in self._scroll.items_in(section) if isinstance(item, CombinationSeries)
        ]
        return tuple(item for row in self._rows(items) for item in row)

    def _rows[Item: (CombinationTag, CombinationSeries)](
        self, items: Sequence[Item]
    ) -> list[list[Item]]:
        rows: list[list[Item]] = []
        for item in sorted(items, key=lambda item: item.top):
            if rows and item.top - rows[-1][0].top <= self.SAME_ROWS:
                rows[-1].append(item)
            else:
                rows.append([item])
        return [sorted(row, key=lambda item: item.column) for row in rows]

    def _missing(self) -> str | None:
        missing = self._scroll.missing_required_header()
        if missing is not None:
            return missing
        order_error = self._scroll.header_order_error()
        if order_error is not None:
            return order_error
        if self._effects is None:
            return "modifier_effects is unread"
        for section in TAG_SECTIONS:
            if not self._whole(self._tags(section), TAG_COLUMNS):
                return f"{section.value} misses an item"
        for section in SERIES_SECTIONS:
            if not self._whole(self._series(section), SERIES_COLUMNS):
                return f"{section.value} misses an item"
        return None

    def _whole[Item: (CombinationTag, CombinationSeries)](
        self, items: Sequence[Item], columns: int
    ) -> bool:
        """Return True when each row starts at the left without a gap, and only the last row
        can have fewer items than its columns."""
        rows = [[item.column for item in row] for row in self._rows(items)]
        return all(row == list(range(len(row))) for row in rows) and all(
            len(row) == columns for row in rows[:-1]
        )


def _shifted(item: CombinationItem, offset: int) -> CombinationItem:
    return replace(item, top=item.top + offset)


def _merge_item(known: CombinationItem, seen: CombinationItem) -> CombinationItem | None:
    if isinstance(known, CombinationTag) and isinstance(seen, CombinationTag):
        return _merge_tag(known, seen)
    if isinstance(known, CombinationSeries) and isinstance(seen, CombinationSeries):
        return known
    return None


def _merge_tag(known: CombinationTag, seen: CombinationTag) -> CombinationTag | None:
    if seen.applied_bonus is None or seen.applied_bonus == known.applied_bonus:
        return known
    if known.applied_bonus is None:
        return replace(known, applied_bonus=seen.applied_bonus)
    return None
