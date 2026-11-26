from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import ClassVar

import numpy as np

from ggge_ai_2.belief.contract import (
    ListSection,
    SkillCard,
    WeaponCard,
    WeaponInfo,
    WeaponSkillList,
)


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


@dataclass(frozen=True)
class Scroll:
    pass


@dataclass(frozen=True)
class ListDone:
    pass


ListAction = TapCard | Scroll | ListDone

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
class ListSurvey:
    """Survey the '武裝、技能' list of one unit, one frame of the tab at a time.

    The survey reads only the frames that the list survey asks for: each frame after a tap,
    a close or a scroll. A card is one item by its list row, so two cards of one name stay two.
    """

    # The rows of one card in two frames can differ by the shadow edge.
    SAME_ROWS: ClassVar[int] = 6
    # A list longer than this many scrolls is not a list of one unit.
    MAX_SCROLLS: ClassVar[int] = 30

    _view: np.ndarray | None = field(default=None, init=False)
    _offset: int = field(default=0, init=False)
    _last_frame: int | None = field(default=None, init=False)
    _cards: dict[int, WeaponCard | SkillCard] = field(
        default_factory=lambda: dict[int, WeaponCard | SkillCard](), init=False
    )
    _headers: dict[int, ListSection] = field(
        default_factory=lambda: dict[int, ListSection](), init=False
    )
    _infos: dict[int, WeaponInfo | None] = field(
        default_factory=lambda: dict[int, WeaponInfo | None](), init=False
    )
    _pending: int | None = field(default=None, init=False)
    _scrolled: bool = field(default=False, init=False)
    _scrolls: int = field(default=0, init=False)
    _moved: int | None = field(default=None, init=False)
    _current: WeaponSkillList | None = field(default=None, init=False)
    _failed: bool = field(default=False, init=False)
    _done: bool = field(default=False, init=False)

    @property
    def finished(self) -> bool:
        return self._done or self._failed

    def observe(self, listing: WeaponSkillList, frame_seq: int) -> None:
        if self._last_frame is not None and frame_seq <= self._last_frame:
            return
        self._last_frame = frame_seq
        if self.finished:
            return
        if self._pending is not None:
            self._infos.setdefault(self._pending, None)
            self._pending = None
        if self._view is None:
            if not any(header.section is ListSection.WEAPONS for header in listing.headers):
                self._failed = True
                return
            self._moved = None
        else:
            shift = list_shift(self._view, listing.view)
            if shift is None:
                self._failed = True
                return
            self._offset += shift
            self._moved = shift
        self._view = listing.view
        self._current = listing
        for header in listing.headers:
            self._headers[self._find(self._headers, self._offset + header.top)] = header.section
        for card in (*listing.weapons, *listing.skills):
            position = self._find(self._cards, self._offset + card.top)
            known = self._cards.get(position)
            if known is not None and _values(known) != _values(card):
                self._failed = True
                return
            self._cards.setdefault(position, card)

    def observe_info(self, info: WeaponInfo) -> None:
        if self._pending is None:
            return
        card = self._cards.get(self._pending)
        matches = isinstance(card, WeaponCard) and (card.range, card.power, card.en) == (
            info.range,
            info.power,
            info.en,
        )
        self._infos[self._pending] = info if matches else None
        self._pending = None

    def next(self) -> ListAction:
        if self.finished:
            return ListDone()
        if self._scrolled and self._moved is not None and abs(self._moved) <= 2:
            self._done = True
            return ListDone()
        current = self._current
        if current is not None:
            for card in current.weapons:
                position = self._find(self._cards, self._offset + card.top)
                if position not in self._infos:
                    self._pending = position
                    self._scrolled = False
                    return TapCard((card.top + card.bottom) // 2)
        if self._scrolls >= self.MAX_SCROLLS:
            self._done = True
            return ListDone()
        self._scrolls += 1
        self._scrolled = True
        return Scroll()

    def result(self) -> SurveyedList | None:
        if self._failed:
            return None
        headers = sorted(self._headers.items())
        weapons: list[SurveyedWeapon] = []
        mech: list[SurveyedSkill] = []
        pilot: list[SurveyedSkill] = []
        for position, card in sorted(self._cards.items()):
            above = [section for top, section in headers if top < position]
            section = above[-1] if above else None
            if isinstance(card, WeaponCard):
                weapons.append(SurveyedWeapon(position, card, self._infos.get(position)))
            elif section is ListSection.MECH_SKILLS:
                mech.append(SurveyedSkill(position, card))
            elif section is ListSection.PILOT_SKILLS:
                pilot.append(SurveyedSkill(position, card))
        return SurveyedList(tuple(weapons), tuple(mech), tuple(pilot))

    def _find(self, known: Mapping[int, object], position: int) -> int:
        """Return the known position within SAME_ROWS of the position, or the position."""
        return next((seen for seen in known if abs(seen - position) <= self.SAME_ROWS), position)


def _values(card: WeaponCard | SkillCard) -> tuple[object, ...]:
    if isinstance(card, WeaponCard):
        return ("weapon", card.range, card.power, card.en)
    return ("skill", card.level, card.sp)
