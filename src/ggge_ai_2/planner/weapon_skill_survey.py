from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import ClassVar

from ggge_ai_2.belief.contract import (
    ListSection,
    SkillCard,
    WeaponCard,
    WeaponInfo,
    WeaponSkillList,
    slice_by_headers,
)
from ggge_ai_2.planner.list_scroll import ListDone, ScrollAction, SectionedScroll
from ggge_ai_2.screenmodel.contract import ModelScreen
from ggge_ai_2.screenmodel.screens import scroll_structure


@dataclass(frozen=True)
class SurveyedWeapon:
    # The list row of the top of the card: the frame row plus the scroll of the list.
    position: int
    card: WeaponCard
    # None when no '武裝詳情' page showed for the card, or when its page differs from the card.
    info: WeaponInfo | None


@dataclass(frozen=True)
class SurveyedSkill:
    position: int
    card: SkillCard


@dataclass(frozen=True)
class SurveyedList:
    weapons: tuple[SurveyedWeapon, ...]
    mech_skills: tuple[SurveyedSkill, ...]
    pilot_skills: tuple[SurveyedSkill, ...]


@dataclass(frozen=True)
class TapCard:
    # The frame row of the middle of the card.
    row: int


ListAction = TapCard | ScrollAction


def _new_scroll() -> SectionedScroll[ListSection, WeaponCard | SkillCard]:
    return SectionedScroll(
        structure=scroll_structure(ModelScreen.UNIT_DETAIL_ACTION),
        section_type=ListSection,
        same_rows=ListSurvey.SAME_ROWS,
        header_conflict="one header reads in two ways",
        item_conflict="one card reads in two ways",
    )


@dataclass
class ListSurvey:
    """Survey the '武裝、技能' list of one unit, one frame of the tab at a time.

    The survey reads only the frames that the list survey asks for: each frame after a tap,
    a close or a scroll. A card is one item by its list row, so two cards of one name stay two.
    """

    # The rows of one card in two frames can differ by the shadow edge.
    SAME_ROWS: ClassVar[int] = 6

    _scroll: SectionedScroll[ListSection, WeaponCard | SkillCard] = field(
        default_factory=_new_scroll, init=False
    )
    _infos: dict[int, WeaponInfo | None] = field(
        default_factory=lambda: dict[int, WeaponInfo | None](), init=False
    )
    _pending: int | None = field(default=None, init=False)
    _current: WeaponSkillList | None = field(default=None, init=False)

    @property
    def finished(self) -> bool:
        return self._scroll.finished

    @property
    def failure(self) -> str | None:
        """Why the list is unread, or None while the list is not unread."""
        failure = self._scroll.failure
        if failure is None and self._scroll.done:
            return self._section_failure()
        return failure

    def observe(self, listing: WeaponSkillList, frame_seq: int) -> None:
        if self.finished:
            return
        # Until the planner reads the list by the rules of the screen model, the survey keeps
        # its old input: the whole cards, grouped under the whole headers of the frame.
        slices = slice_by_headers(
            [
                (header.section, header.top)
                for header in listing.headers
                if header.section is not None and header.cut is None
            ],
            sorted(
                (card for card in (*listing.weapons, *listing.skills) if card.cut is None),
                key=lambda card: card.top,
            ),
            lambda card: card.top,
        )
        if not self._scroll.observe(
            slices,
            listing.view,
            frame_seq,
            top_of=lambda card: card.top,
            key_of=lambda _card: None,
            shift_by=lambda card, _offset: card,
            resolve=_merged,
        ):
            return
        if self._pending is not None:
            self._infos.setdefault(self._pending, None)
            self._pending = None
        self._current = listing

    def observe_info(self, info: WeaponInfo) -> None:
        """Keep the info for the tapped card. 'result' checks it against the card."""
        if self._pending is None:
            return
        self._infos[self._pending] = info
        self._pending = None

    def next(self) -> ListAction:
        if self.finished:
            return ListDone()
        if self._scroll.rising or self._scroll.at_end:
            return self._scroll.next()
        current = self._current
        if current is not None:
            for card in (card for card in current.weapons if card.cut is None):
                position = self._scroll.find_position(None, card.top)
                if position not in self._infos:
                    self._pending = position
                    self._scroll.stay()
                    return TapCard((card.top + card.bottom) // 2)
        return self._scroll.next()

    def result(self) -> SurveyedList | None:
        if self.failure is not None or self._section_failure() is not None:
            return None
        weapons: list[SurveyedWeapon] = []
        mech: list[SurveyedSkill] = []
        pilot: list[SurveyedSkill] = []
        for section, position, card in self._scroll.records():
            if isinstance(card, WeaponCard):
                info = self._infos.get(position)
                matches = info is not None and (card.range, card.power, card.en) == (
                    info.range,
                    info.power,
                    info.en,
                )
                weapons.append(SurveyedWeapon(position, card, info if matches else None))
            elif section is ListSection.MECH_SKILLS:
                mech.append(SurveyedSkill(position, card))
            elif section is ListSection.PILOT_SKILLS:
                pilot.append(SurveyedSkill(position, card))
        return SurveyedList(tuple(weapons), tuple(mech), tuple(pilot))

    def _section_failure(self) -> str | None:
        order_error = self._scroll.header_order_error()
        if order_error is not None:
            return order_error
        for section, _, card in self._scroll.records():
            if section is None:
                return "a card shows no header above it"
            if isinstance(card, WeaponCard) and section is not ListSection.WEAPONS:
                return "a weapon card is outside the weapons section"
            if isinstance(card, SkillCard) and section is ListSection.WEAPONS:
                return "a skill card is in the weapons section"
        return None


def _merged(
    known: WeaponCard | SkillCard, seen: WeaponCard | SkillCard
) -> WeaponCard | SkillCard | None:
    """Return the card with the values of both readings, or None when they disagree.

    A frame can leave a value unread, for example the press effect of a tap over a value, so
    an unread value takes the value of the other reading.
    """
    if type(known) is not type(seen):
        return None
    names = ("range", "power", "en") if isinstance(known, WeaponCard) else ("level", "sp")
    values: dict[str, object] = {}
    for name in names:
        first, second = getattr(known, name), getattr(seen, name)
        if first is not None and second is not None and first != second:
            return None
        values[name] = first if first is not None else second
    return replace(known, **values)
