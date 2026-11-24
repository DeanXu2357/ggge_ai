from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from ggge_ai_2.actuator.contract import Swipe
from ggge_ai_2.agent.contract import MapTap, Step, UnreachableGoal
from ggge_ai_2.agent.trace import traced
from ggge_ai_2.agent.ui_steps import danger_rects, operation_step
from ggge_ai_2.belief.contract import Belief
from ggge_ai_2.mapgeom.contract import MapJudgment
from ggge_ai_2.planner.map_sync import (
    MapSyncPlanner,
    SurveyDone,
    SwipeMap,
    TapEmpty,
    TapEnemy,
    UiAction,
    Wait,
)
from ggge_ai_2.uisearch.contract import Unreachable
from ggge_ai_2.uisim.contract import UiSim

WAIT = Step("map_sync_wait", None, (), 0.0, ())


@dataclass(frozen=True)
class MapSyncPlan:
    # The deadline of 'player_phase_overview__map_enemy_unit' in 'stages.json'. The
    # transition has no rect, so the uisim does not offer it.
    TAP_DEADLINE: ClassVar[float] = 4.6
    SWIPE_DEADLINE: ClassVar[float] = 1.5

    planner: MapSyncPlanner
    uisim: UiSim
    screen: tuple[int, int]

    @property
    def judgment(self) -> MapJudgment | None:
        return self.planner.judgment

    def finished(self) -> bool:
        return self.planner.finished()

    def still_valid(self, belief: Belief) -> bool:
        return not self.planner.finished()

    @traced
    def next(self, belief: Belief) -> Step:
        match self.planner.decide(belief):
            case Wait() | SurveyDone():
                return WAIT
            case UiAction(operation):
                return operation_step(operation, belief, self.uisim, self.screen)
            case Unreachable(goal):
                raise UnreachableGoal(belief, goal)
            case TapEnemy(cell):
                band = danger_rects(self.uisim, belief, self.screen)
                return Step("map_sync_tap_enemy", MapTap(cell), band, self.TAP_DEADLINE, (belief,))
            case TapEmpty(cell):
                band = danger_rects(self.uisim, belief, self.screen)
                return Step("map_sync_tap_empty", MapTap(cell), band, self.TAP_DEADLINE, (belief,))
            case SwipeMap(start, end, duration):
                band = danger_rects(self.uisim, belief, self.screen)
                swipe = Swipe(start, end, duration)
                return Step("map_sync_swipe", swipe, band, self.SWIPE_DEADLINE, (belief,))
