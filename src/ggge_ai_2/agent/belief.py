from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol, Self

from ggge_ai_2.interpreter.contract import Phase
from ggge_ai_2.mapparser.contract import MapReading
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisim.contract import Outcome, UiAutoMode, UiScreen, UiState, UiUnitList


class DomainState(Protocol):
    def absorb(self, intent: object, outcome: Outcome | None) -> Self: ...


class ScreenLock(StrEnum):
    ICON = "icon"
    DIM = "dim"


class Passing(StrEnum):
    WAIT = "wait"
    TAP_TO_CONTINUE = "tap_to_continue"


class UiSource(StrEnum):
    ASSUMED = "assumed"
    SEEN = "seen"
    LOST = "lost"


@dataclass(frozen=True)
class UiBasis:
    source: UiSource
    frame_seq: int | None = None


@dataclass(frozen=True)
class Sensed:
    still: StillWindow
    # None on a lock, on a passing screen, and on a frame that the interpreter does not know.
    screen: UiScreen | None = None
    screen_lock: ScreenLock | None = None
    passing: Passing | None = None
    auto: UiAutoMode | None = None
    unit_list: UiUnitList | None = None
    phase: Phase | None = None
    turn: int | None = None
    map: MapReading | None = None


@dataclass(frozen=True)
class Belief:
    ui: UiState
    ui_basis: UiBasis
    domain: DomainState
    screen_lock: ScreenLock | None = None
    passing: Passing | None = None
    # Every sense of the run, in time order.
    history: tuple[Sensed, ...] = ()

    @property
    def current_still(self) -> StillWindow | None:
        """The still window of the current sense, or None before the first sense."""
        return self.history[-1].still if self.history else None

    def update(self, sensed: Sensed) -> Belief:
        history = (*self.history, sensed)
        if sensed.screen_lock is not None:
            return replace(self, screen_lock=sensed.screen_lock, passing=None, history=history)
        if sensed.passing is not None:
            return replace(self, passing=sensed.passing, history=history)

        ui, ui_basis = self.ui, self.ui_basis
        if sensed.screen is not None:
            ui = UiState(sensed.screen, sensed.auto, sensed.unit_list)
            ui_basis = UiBasis(UiSource.SEEN, sensed.still.frame_seq)
        elif self.ui_basis.source is not UiSource.LOST:
            ui_basis = UiBasis(UiSource.LOST, sensed.still.frame_seq)

        return replace(
            self,
            ui=ui,
            ui_basis=ui_basis,
            history=history,
            screen_lock=None,
            passing=None,
        )
