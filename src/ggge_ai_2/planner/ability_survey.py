from __future__ import annotations

from collections.abc import Callable, Hashable
from dataclasses import dataclass, field, replace
from typing import ClassVar, TypeVar

import numpy as np

from ggge_ai_2.planner.ability_cards import ability_cards
from ggge_ai_2.belief.contract import (
    AbilityCard,
    AbilityHeader,
    AbilityIcon,
    AbilityList,
    AbilityPanel,
    AbilitySection,
    AbilityTitle,
)
from ggge_ai_2.planner.weapon_skill_survey import ListDone, Scroll, list_shift


@dataclass(frozen=True)
class ScrollUp:
    pass


AbilityAction = Scroll | ScrollUp | ListDone


# The rows of each card are list rows: the frame row plus the scroll of the list.
@dataclass(frozen=True)
class SurveyedAbilities:
    mech_abilities: tuple[AbilityCard, ...]
    pilot_abilities: tuple[AbilityCard, ...]
    optional_parts: tuple[AbilityCard, ...]


_Element = TypeVar("_Element", AbilityHeader, AbilityTitle, AbilityPanel, AbilityIcon)


@dataclass
class AbilitySurvey:
    """Survey the '能力、OP' list of one unit, one frame of the tab at a time.

    An element is one item by its list row. The survey keeps the first reading of each element.
    """

    SAME_ROWS: ClassVar[int] = 6
    MAX_SCROLLS: ClassVar[int] = 30
    # A scroll that moves the list this many rows or fewer is at the end of the list.
    STILL_ROWS: ClassVar[int] = 2

    _view: np.ndarray | None = field(default=None, init=False)
    _offset: int = field(default=0, init=False)
    _last_frame: int | None = field(default=None, init=False)
    _headers: dict[int, AbilityHeader] = field(
        default_factory=lambda: dict[int, AbilityHeader](), init=False
    )
    _titles: dict[int, AbilityTitle] = field(
        default_factory=lambda: dict[int, AbilityTitle](), init=False
    )
    _panels: dict[int, AbilityPanel] = field(
        default_factory=lambda: dict[int, AbilityPanel](), init=False
    )
    _icons: dict[int, AbilityIcon] = field(
        default_factory=lambda: dict[int, AbilityIcon](), init=False
    )
    _none: set[AbilitySection] = field(default_factory=lambda: set[AbilitySection](), init=False)
    # True while the survey scrolls up to the list top.
    _rising: bool = field(default=False, init=False)
    _scrolled: bool = field(default=False, init=False)
    _scrolls: int = field(default=0, init=False)
    _moved: int | None = field(default=None, init=False)
    _failure: str | None = field(default=None, init=False)
    _done: bool = field(default=False, init=False)

    @property
    def finished(self) -> bool:
        return self._done or self._failure is not None

    @property
    def failure(self) -> str | None:
        """Why the list is unread, or None while the list is not unread."""
        if self._failure is None and self._done and None in self._cards():
            return "a card shows no header above it"
        return self._failure

    def observe(self, listing: AbilityList, frame_seq: int) -> None:
        if self._last_frame is not None and frame_seq <= self._last_frame:
            return
        self._last_frame = frame_seq
        if self.finished:
            return
        if self._view is None:
            self._view = listing.view
            self._moved = None
            if not any(h.section is AbilitySection.MECH_ABILITIES for h in listing.headers):
                self._rising = True
                return
            self._keep(listing)
            return
        if self._rising:
            # 'list_shift' finds a large shift only when the content moves up.
            back = list_shift(listing.view, self._view)
            shift = None if back is None else -back
        else:
            shift = list_shift(self._view, listing.view)
        if shift is None:
            self._failure = "a frame does not register with the frame before"
            return
        self._view = listing.view
        if self._rising:
            if abs(shift) <= self.STILL_ROWS:
                self._rising = False
                self._scrolled = False
                self._keep(listing)
            return
        self._offset += shift
        self._moved = shift
        self._keep(listing)

    def next(self) -> AbilityAction:
        if self.finished:
            return ListDone()
        if self._rising:
            if self._scrolls >= self.MAX_SCROLLS:
                self._failure = "the list top does not show"
                return ListDone()
            self._scrolls += 1
            return ScrollUp()
        if self._scrolled and self._moved is not None and abs(self._moved) <= self.STILL_ROWS:
            self._done = True
            return ListDone()
        if self._scrolls >= self.MAX_SCROLLS:
            self._done = True
            return ListDone()
        self._scrolls += 1
        self._scrolled = True
        return Scroll()

    def result(self) -> SurveyedAbilities | None:
        if self.failure is not None:
            return None
        cards = self._cards()
        return SurveyedAbilities(
            cards.get(AbilitySection.MECH_ABILITIES, ()),
            cards.get(AbilitySection.PILOT_ABILITIES, ()),
            cards.get(AbilitySection.OPTIONAL_PARTS, ()),
        )

    def _cards(self) -> dict[AbilitySection | None, tuple[AbilityCard, ...]]:
        def rows[T](known: dict[int, T]) -> list[T]:
            return [element for _, element in sorted(known.items())]

        return ability_cards(
            rows(self._headers),
            sorted(self._none),
            rows(self._titles),
            rows(self._panels),
            rows(self._icons),
        )

    def _keep(self, listing: AbilityList) -> None:
        self._none.update(listing.none)
        kept = (
            self._merge(self._headers, listing.headers, _same(lambda header: header.section))
            and self._merge(self._titles, listing.titles, _merged_title)
            and self._merge(self._panels, listing.panels, _same(_chip_kind))
            and self._merge(self._icons, listing.icons, _same(lambda icon: None))
        )
        if not kept:
            self._failure = "one element reads in two ways"

    def _merge(
        self,
        known: dict[int, _Element],
        seen: tuple[_Element, ...],
        merged: Callable[[_Element, _Element], _Element | None],
    ) -> bool:
        """Keep each element by its list row. Return False when two readings disagree."""
        for element in seen:
            position = self._offset + element.top
            match = next((top for top in known if abs(top - position) <= self.SAME_ROWS), None)
            if match is None:
                known[position] = _shifted(element, self._offset)
                continue
            both = merged(known[match], element)
            if both is None:
                return False
            known[match] = both
        return True


def _same(
    values: Callable[[_Element], Hashable],
) -> Callable[[_Element, _Element], _Element | None]:
    return lambda known, seen: known if values(known) == values(seen) else None


def _merged_title(known: AbilityTitle, seen: AbilityTitle) -> AbilityTitle | None:
    """A level that one frame leaves unread takes the level of the other frame."""
    if known.group != seen.group:
        return None
    if known.level is not None and seen.level is not None and known.level != seen.level:
        return None
    return known if known.level is not None else replace(known, level=seen.level)


def _chip_kind(panel: AbilityPanel) -> Hashable:
    return None if panel.chip is None else (panel.chip.kind,)


def _shifted(element: _Element, offset: int) -> _Element:
    if isinstance(element, AbilityHeader):
        return replace(element, top=element.top + offset)
    return replace(element, top=element.top + offset, bottom=element.bottom + offset)
