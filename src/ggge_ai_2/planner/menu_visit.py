from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import ClassVar

from ggge_ai_2.belief.contract import Belief, Sensed, UnitPanel, screen_history
from ggge_ai_2.planner.map_moves import (
    DETAIL_PAGES,
    OVERVIEW,
    SUMMARY,
    UiAction,
    Wait,
    open_detail,
    way_back,
)
from ggge_ai_2.planner.summary_visit import MENU, VisitMissed
from ggge_ai_2.planner.unit_visit import UnitVisit
from ggge_ai_2.uisearch.contract import Allowed, AlreadyAtGoal, UiMove, Unreachable
from ggge_ai_2.uisim.contract import UiOperation, UiScreen

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class MenuVisitDone:
    """The visit is back on the overview. 'UnitVisit.opened' tells if it read a page."""


MenuVisitAction = UiAction | Wait | Unreachable | MenuVisitDone | VisitMissed


# Warning: the command menu can move the unit and end its action. In the menu this visit uses
# only the brief panel and '返回'. Do not add another operation there.
@dataclass
class MenuVisit:
    """Read each page of a unit that the player controls, from its command menu.

    The planner makes the visit when it sends the tap that opens the menu. It gives each later
    sense to 'observe'.
    """

    MAX_PRESSES: ClassVar[int] = 2
    # The time to wait for a whole panel. This value is a hypothesis.
    PANEL_WAIT: ClassVar[float] = 3.0

    unit: UnitVisit
    # The first whole panel, or the last panel when no panel was whole.
    panel: UnitPanel | None = field(default=None, init=False)
    _left: bool = field(default=False, init=False)
    _menu_since: float | None = field(default=None, init=False)
    _presses: int = field(default=0, init=False)
    _press_deadline: float = field(default=0.0, init=False)

    def observe(self, sensed: Sensed) -> None:
        if sensed.still.frame_seq <= self.unit.start:
            return
        if sensed.detail is not None:
            self.unit.readings.append(sensed)
        if sensed.screen is MENU and sensed.map is not None and sensed.map.panel is not None:
            if self.panel is None or not _whole(self.panel):
                self.panel = sensed.map.panel

    def next(self, belief: Belief) -> MenuVisitAction:
        still = belief.current_still
        if belief.ui is None or still is None or still.frame_seq <= self.unit.start:
            return Wait()
        screen = belief.ui.screen
        if screen is OVERVIEW:
            if self._left:
                return MenuVisitDone()
            return VisitMissed() if still.since > self.unit.deadline else Wait()
        self._left = True
        if screen in DETAIL_PAGES:
            self.unit.opened = True
            return self.unit.next(belief)
        if screen is MENU and not self.unit.opened:
            if self._menu_since is None:
                self._menu_since = still.since
            waited = still.since - self._menu_since >= self.PANEL_WAIT
            if (self.panel is None or not _whole(self.panel)) and not waited:
                return Wait()
            if self._presses and still.since <= self._press_deadline:
                return Wait()
            if self._presses < self.MAX_PRESSES:
                press = open_detail(UiOperation.SELECT_ACTION_ALLY_PANEL_TAP)
                action = self._move(belief, SUMMARY, press)
                if isinstance(action, UiAction):
                    self._presses += 1
                    self._press_deadline = still.until + action.operation.deadline
                return action
            log.warning("unit detail did not open", extra={"anchor": self.unit.anchor})
        return self._move(belief, OVERVIEW, way_back)

    def _move(self, belief: Belief, goal: UiScreen, allowed: Allowed) -> UiAction | Unreachable:
        assert belief.ui is not None
        match self.unit.search.first_move(belief.ui, screen_history(belief), goal, allowed):
            case UiMove(operation):
                return UiAction(operation)
            case Unreachable() | AlreadyAtGoal():
                return Unreachable(goal)


def _whole(panel: UnitPanel) -> bool:
    mech, pilot = panel.mech, panel.pilot
    values = (
        mech.icon,
        mech.name,
        mech.hp,
        mech.en,
        pilot.icon,
        pilot.name,
        pilot.mp,
        pilot.mp_max,
        pilot.state,
    )
    return all(value is not None for value in values)
