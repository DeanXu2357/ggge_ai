from __future__ import annotations

from collections.abc import Hashable
from dataclasses import dataclass, field, replace
from typing import ClassVar

from ggge_ai_2.belief.contract import (
    AbilityCard,
    AbilityHeader,
    AbilityIcon,
    AbilityList,
    AbilityPanel,
    AbilitySection,
    AbilityTitle,
)
from ggge_ai_2.planner.ability_cards import ability_cards
from ggge_ai_2.planner.list_scroll import ScrollAction, SectionedScroll
from ggge_ai_2.screenmodel.contract import ModelScreen
from ggge_ai_2.screenmodel.screens import scroll_structure

AbilityElement = AbilityTitle | AbilityPanel | AbilityIcon


# The rows of each card are list rows: the frame row plus the scroll of the list.
@dataclass(frozen=True)
class SurveyedAbilities:
    mech_abilities: tuple[AbilityCard, ...]
    pilot_abilities: tuple[AbilityCard, ...]
    optional_parts: tuple[AbilityCard, ...]


def _new_scroll() -> SectionedScroll[AbilitySection, AbilityElement]:
    return SectionedScroll(
        structure=scroll_structure(ModelScreen.UNIT_DETAIL_ABILITY),
        section_type=AbilitySection,
        same_rows=AbilitySurvey.SAME_ROWS,
        header_conflict="one element reads in two ways",
        item_conflict="one element reads in two ways",
    )


@dataclass
class AbilitySurvey:
    """Survey the '能力、OP' list of one unit, one frame of the tab at a time.

    An element is one item by its list row. The survey keeps the first reading of each element.
    """

    SAME_ROWS: ClassVar[int] = 6

    _scroll: SectionedScroll[AbilitySection, AbilityElement] = field(
        default_factory=_new_scroll, init=False
    )
    _none: set[AbilitySection] = field(default_factory=lambda: set[AbilitySection](), init=False)

    @property
    def finished(self) -> bool:
        return self._scroll.finished

    @property
    def failure(self) -> str | None:
        """Why the list is unread, or None while the list is not unread."""
        failure = self._scroll.failure
        if failure is None and self._scroll.done and None in self._cards():
            return "a card shows no header above it"
        return failure

    def observe(self, listing: AbilityList, frame_seq: int) -> None:
        if self._scroll.observe(
            listing.slices,
            listing.view,
            frame_seq,
            top_of=lambda element: element.top,
            key_of=type,
            shift_by=_shifted,
            resolve=_merge_element,
        ):
            self._none.update(listing.none)

    def next(self) -> ScrollAction:
        return self._scroll.next()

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
        headers = [AbilityHeader(section, top) for top, section in self._scroll.headers()]
        titles: list[AbilityTitle] = []
        panels: list[AbilityPanel] = []
        icons: list[AbilityIcon] = []
        for _, _, element in self._scroll.records():
            if isinstance(element, AbilityTitle):
                titles.append(element)
            elif isinstance(element, AbilityPanel):
                panels.append(element)
            else:
                icons.append(element)
        return ability_cards(headers, sorted(self._none), titles, panels, icons)


def _merge_element(known: AbilityElement, seen: AbilityElement) -> AbilityElement | None:
    if isinstance(known, AbilityTitle) and isinstance(seen, AbilityTitle):
        return _merged_title(known, seen)
    if isinstance(known, AbilityPanel) and isinstance(seen, AbilityPanel):
        return known if _chip_kind(known) == _chip_kind(seen) else None
    if isinstance(known, AbilityIcon) and isinstance(seen, AbilityIcon):
        return known
    return None


def _merged_title(known: AbilityTitle, seen: AbilityTitle) -> AbilityTitle | None:
    """A level that one frame leaves unread takes the level of the other frame."""
    if known.group != seen.group:
        return None
    if known.level is not None and seen.level is not None and known.level != seen.level:
        return None
    return known if known.level is not None else replace(known, level=seen.level)


def _chip_kind(panel: AbilityPanel) -> Hashable:
    return None if panel.chip is None else (panel.chip.kind,)


def _shifted(element: AbilityElement, offset: int) -> AbilityElement:
    return replace(element, top=element.top + offset, bottom=element.bottom + offset)
