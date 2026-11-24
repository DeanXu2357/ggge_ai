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
    ui: UiState | None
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
        return replace(
            self,
            ui=(
                None if sensed.screen is None else UiState(sensed.screen, sensed.auto, sensed.unit_list)
            ),
            ui_basis=UiBasis(
                UiSource.LOST if (
                    None if sensed.screen is None else UiState(sensed.screen, sensed.auto, sensed.unit_list)
                ) is None else UiSource.SEEN, sensed.still.frame_seq
            ),
            screen_lock=sensed.screen_lock,
            passing=sensed.passing,
            history=(*self.history, sensed),
        )
