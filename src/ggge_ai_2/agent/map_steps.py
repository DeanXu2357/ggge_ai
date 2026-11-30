"""Turn the map actions of the planners into steps."""

from __future__ import annotations

import logging
from dataclasses import replace

from ggge_ai_2.actuator.contract import Swipe, Tap
from ggge_ai_2.agent.contract import Step
from ggge_ai_2.agent.ui_steps import danger_rects
from ggge_ai_2.belief.contract import Belief, ViewCell
from ggge_ai_2.planner.map_moves import SwipeMap
from ggge_ai_2.uisim.contract import UiScreen, UiSim, UiState

log = logging.getLogger(__name__)

# The deadline of 'player_phase_overview__map_enemy_unit' and of the tap on an ally unit in
# 'stages.json'. The transitions have no rect, so the uisim does not offer them.
TAP_DEADLINE = 4.6
SWIPE_DEADLINE = 1.5


def map_tap(
    name: str,
    cell: ViewCell,
    belief: Belief,
    expected: Belief,
    uisim: UiSim,
    screen: tuple[int, int],
    deadline: float,
) -> Step:
    reading = belief.history[-1].map if belief.history else None
    place = None if reading is None else reading.places.get(cell)
    if place is None:
        log.info("cell not tappable", extra={"step": name, "cell": cell})
        return Step(name, None, (), 0.0, ())
    band = danger_rects(uisim, belief, screen)
    return Step(name, Tap(place.center), band, deadline, (expected,))


def swipe_step(
    name: str, swipe: SwipeMap, belief: Belief, uisim: UiSim, screen: tuple[int, int]
) -> Step:
    band = danger_rects(uisim, belief, screen)
    gesture = Swipe(swipe.start, swipe.end, swipe.duration)
    return Step(name, gesture, band, SWIPE_DEADLINE, (belief,))


def menu_of(belief: Belief) -> Belief:
    """Return the belief after a tap on a unit that the player controls."""
    assert belief.ui is not None, "the planner taps a unit only on a known screen"
    return replace(belief, ui=UiState(UiScreen.SELECT_ACTION_IN_BATTLE, belief.ui.auto))
