from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Protocol, Self

from ggge_ai_2.interpreter.contract import Phase
from ggge_ai_2.mapparser.contract import MapReading
from ggge_ai_2.stream.contract import StillWindow
from ggge_ai_2.uisim.contract import Outcome, UiScreen, UiState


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
class SeenScreen:
    screen: UiScreen
    frame_seq: int


@dataclass(frozen=True)
class MapReadingRecord:
    still: StillWindow
    reading: MapReading
    # The phase and the turn that the interpreter read on the same frame. Each is None when
    # the screen does not give it.
    phase: Phase | None
    turn: int | None


@dataclass(frozen=True)
class Sensed:
    still: StillWindow
    observed: UiState | None
    reading: MapReading | None
    screen_lock: ScreenLock | None = None
    passing: Passing | None = None
    phase: Phase | None = None
    turn: int | None = None


@dataclass(frozen=True)
class Belief:
    ui: UiState
    ui_basis: UiBasis
    domain: DomainState
    as_of: StillWindow | None
    screen_lock: ScreenLock | None = None
    passing: Passing | None = None
    seen: tuple[SeenScreen, ...] = ()
    map_readings: tuple[MapReadingRecord, ...] = ()

    def update(self, sensed: Sensed) -> Belief:
        map_readings = self.map_readings
        if sensed.reading is not None:
            record = MapReadingRecord(sensed.still, sensed.reading, sensed.phase, sensed.turn)
            map_readings = (*map_readings, record)
        if sensed.screen_lock is not None:
            return replace(
                self,
                screen_lock=sensed.screen_lock,
                passing=None,
                as_of=sensed.still,
                map_readings=map_readings,
            )
        if sensed.passing is not None:
            return replace(
                self, passing=sensed.passing, as_of=sensed.still, map_readings=map_readings
            )

        ui, ui_basis, seen = self.ui, self.ui_basis, self.seen
        if sensed.observed is not None:
            ui = sensed.observed
            ui_basis = UiBasis(UiSource.SEEN, sensed.still.frame_seq)
            if not seen or seen[-1].screen is not sensed.observed.screen:
                seen = (*seen, SeenScreen(sensed.observed.screen, sensed.still.frame_seq))
        elif self.ui_basis.source is not UiSource.LOST:
            ui_basis = UiBasis(UiSource.LOST, sensed.still.frame_seq)

        return replace(
            self,
            ui=ui,
            ui_basis=ui_basis,
            as_of=sensed.still,
            seen=seen,
            map_readings=map_readings,
            screen_lock=None,
            passing=None,
        )
