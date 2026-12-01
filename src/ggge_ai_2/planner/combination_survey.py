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
from ggge_ai_2.planner.list_scroll import ListScroll, ScrollAction
from ggge_ai_2.planner.weapon_skill_survey import ListDone

TAG_SECTIONS = (CombinationSection.MECH_TAGS, CombinationSection.PILOT_TAGS)
SERIES_SECTIONS = (CombinationSection.MECH_SERIES, CombinationSection.PILOT_SERIES)
# The survey of '裝置一覽' reads the mech properties, so this survey does not need their header.
REQUIRED = (CombinationSection.MODIFIER_EFFECTS, *TAG_SECTIONS, *SERIES_SECTIONS)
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


@dataclass
class CombinationSurvey:
    """Survey the '組合資訊' tab of one unit, one frame of the tab at a time."""

    # The tops of one element in two frames differ by a few rows.
    SAME_ROWS: ClassVar[int] = 6

    _scroll: ListScroll = field(default_factory=ListScroll, init=False)
    _conflict: str | None = field(default=None, init=False)
    _headers: dict[CombinationSection, int] = field(
        default_factory=lambda: dict[CombinationSection, int](), init=False
    )
    _tags: list[CombinationTag] = field(
        default_factory=lambda: list[CombinationTag](), init=False
    )
    _series: list[CombinationSeries] = field(
        default_factory=lambda: list[CombinationSeries](), init=False
    )
    _effects: ModifierEffects | None = field(default=None, init=False)

    @property
    def finished(self) -> bool:
        return self._scroll.finished or self._conflict is not None

    @property
    def failure(self) -> str | None:
        """Why the tab is unread, or None while the tab is not unread."""
        failure = self._conflict or self._scroll.failure
        return self._missing() if failure is None and self._scroll.done else failure

    def observe(self, info: CombinationInfo, frame_seq: int) -> None:
        if self._conflict is not None:
            return
        at_top = any(h.section is CombinationSection.MODIFIER_EFFECTS for h in info.headers)
        if self._scroll.observe(info.view, at_top, frame_seq):
            self._keep(info)

    def next(self) -> ScrollAction:
        return ListDone() if self._conflict is not None else self._scroll.next()

    def result(self) -> SurveyedCombination | None:
        if not self.finished or self.failure is not None:
            return None
        assert self._effects is not None, "a tab without a failure has the modifier effects"
        mech_tags, pilot_tags = (self._section(self._tags, name) for name in TAG_SECTIONS)
        mech_series, pilot_series = (
            self._section(self._series, name) for name in SERIES_SECTIONS
        )
        return SurveyedCombination(self._effects, mech_tags, pilot_tags, mech_series, pilot_series)

    def _keep(self, info: CombinationInfo) -> None:
        offset = self._scroll.offset
        for header in info.headers:
            self._headers.setdefault(header.section, header.top + offset)
        if self._effects is None:
            self._effects = info.modifier_effects
        for seen in info.tags:
            tag = replace(seen, top=seen.top + offset)
            index = self._find(self._tags, tag)
            if index is None:
                self._tags.append(tag)
                continue
            known = self._tags[index]
            if known.applied_bonus is None:
                self._tags[index] = replace(known, applied_bonus=tag.applied_bonus)
            elif tag.applied_bonus not in (None, known.applied_bonus):
                self._conflict = "one tag reads in two ways"
        for seen in info.series:
            item = replace(seen, top=seen.top + offset)
            if self._find(self._series, item) is None:
                self._series.append(item)

    def _find[Item: (CombinationTag, CombinationSeries)](
        self, known: Sequence[Item], item: Item
    ) -> int | None:
        return next(
            (
                index
                for index, other in enumerate(known)
                if other.column == item.column and abs(other.top - item.top) <= self.SAME_ROWS
            ),
            None,
        )

    def _section[Item: (CombinationTag, CombinationSeries)](
        self, items: Sequence[Item], section: CombinationSection
    ) -> tuple[Item, ...]:
        """Return the items between the header of the section and the next header."""
        start = self._headers[section]
        end = min((top for top in self._headers.values() if top > start), default=None)
        inside = [item for item in items if start < item.top and (end is None or item.top < end)]
        return tuple(item for row in self._rows(inside) for item in row)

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
        for section in REQUIRED:
            if section not in self._headers:
                return f"no header of {section.value}"
        if self._effects is None:
            return "modifier_effects is unread"
        for section in TAG_SECTIONS:
            if not self._whole(self._section(self._tags, section), TAG_COLUMNS):
                return f"{section.value} misses an item"
        for section in SERIES_SECTIONS:
            if not self._whole(self._section(self._series, section), SERIES_COLUMNS):
                return f"{section.value} misses an item"
        return None

    def _whole[Item: (CombinationTag, CombinationSeries)](
        self, items: Sequence[Item], columns: int
    ) -> bool:
        """Return True when each row starts at the left without a gap, and only the last row
        can have fewer items than its columns."""
        rows = [[item.column for item in row] for row in self._rows(items)]
        return (
            bool(rows)
            and all(row == list(range(len(row))) for row in rows)
            and all(len(row) == columns for row in rows[:-1])
        )
