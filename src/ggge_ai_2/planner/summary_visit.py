from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import ClassVar

from ggge_ai_2.belief.contract import Belief, UnitDetailReading, screen_history
from ggge_ai_2.mapgeom.contract import MapCell
from ggge_ai_2.planner.map_moves import (
    DETAIL_PAGES,
    OVERVIEW,
    SUMMARY,
    UiAction,
    Wait,
    in_detail,
    open_detail,
    way_back,
)
from ggge_ai_2.uisearch.contract import Allowed, AlreadyAtGoal, UiMove, UiSearch, Unreachable
from ggge_ai_2.uisim.contract import UiOperation, UiScreen

log = logging.getLogger(__name__)

MENU = UiScreen.SELECT_ACTION_IN_BATTLE


@dataclass(frozen=True)
class VisitDone:
    # None when the visit did not read the summary page.
    reading: UnitDetailReading | None


@dataclass(frozen=True)
class VisitMissed:
    """The tap or the press that starts the visit opened nothing."""


VisitAction = UiAction | Wait | Unreachable | VisitDone | VisitMissed


# Warning: the command menu can move the unit and end its action. In the menu this visit uses
# only the brief panel and '返回'. Do not add another operation there.
@dataclass
class SummaryVisit:
    """Read the summary page of one unit, then return to the overview.

    The planner makes the visit when it sends the tap that opens the command menu of a unit
    that the player controls, or the press on the panel of another unit.
    """

    MAX_PRESSES: ClassVar[int] = 2
    # The time to wait for a whole reading. This value is a hypothesis.
    READ_WAIT: ClassVar[float] = 3.0

    anchor: MapCell
    search: UiSearch
    # The frame number when the first action was chosen. The visit reads only later frames.
    start: int
    # The first action missed when the screen does not change by this time.
    deadline: float
    _left: bool = field(default=False, init=False)
    _presses: int = field(default=0, init=False)
    _press_deadline: float = field(default=0.0, init=False)
    _first_read: float | None = field(default=None, init=False)
    _reading: UnitDetailReading | None = field(default=None, init=False)
    _closing: bool = field(default=False, init=False)

    def next(self, belief: Belief) -> VisitAction:
        still = belief.current_still
        if belief.ui is None or still is None or still.frame_seq <= self.start:
            return Wait()
        screen = belief.ui.screen
        if screen is OVERVIEW:
            if self._left:
                return VisitDone(self._reading)
            return VisitMissed() if still.since > self.deadline else Wait()
        self._left = True
        if screen in DETAIL_PAGES and not self._closing:
            if screen is not SUMMARY:
                return self._move(belief, SUMMARY, in_detail)
            if not self._read(belief):
                return Wait()
            self._closing = True
        if screen is MENU and not self._closing:
            if self._presses and still.since <= self._press_deadline:
                return Wait()
            if self._presses < self.MAX_PRESSES:
                press = open_detail(UiOperation.SELECT_ACTION_ALLY_PANEL_TAP)
                action = self._move(belief, SUMMARY, press)
                if isinstance(action, UiAction):
                    self._presses += 1
                    self._press_deadline = still.until + action.operation.deadline
                return action
            log.warning("summary page did not open", extra={"anchor": self.anchor})
        self._closing = True
        return self._move(belief, OVERVIEW, way_back)

    def _read(self, belief: Belief) -> bool:
        """Return True when the visit can leave the summary page."""
        still = belief.current_still
        assert still is not None
        sensed = belief.history[-1] if belief.history else None
        detail = None if sensed is None or sensed.still != still else sensed.detail
        if self._first_read is None:
            self._first_read = still.since
        if detail is not None and detail.terrain_adaptability is not None:
            self._reading = detail
            if detail.terrain_adaptability.current is not None and detail.faction_label is not None:
                return True
        return still.since - self._first_read >= self.READ_WAIT

    def _move(self, belief: Belief, goal: UiScreen, allowed: Allowed) -> UiAction | Unreachable:
        assert belief.ui is not None
        match self.search.first_move(belief.ui, screen_history(belief), goal, allowed):
            case UiMove(operation):
                return UiAction(operation)
            case Unreachable() | AlreadyAtGoal():
                return Unreachable(goal)
