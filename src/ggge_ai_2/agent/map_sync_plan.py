from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from typing import ClassVar

from ggge_ai_2.agent.contract import Step, UnreachableGoal
from ggge_ai_2.agent.map_steps import (
    SWIPE_DEADLINE,
    TAP_DEADLINE,
    map_tap,
    menu_of,
    swipe_step,
)
from ggge_ai_2.agent.trace import traced
from ggge_ai_2.agent.ui_steps import operation_step
from ggge_ai_2.belief.contract import Belief, MechPropertyRow, UnitDetailReading, ViewCell
from ggge_ai_2.mapgeom.contract import MapCell, MapJudgment
from ggge_ai_2.planner.ability_survey import SurveyedAbilities
from ggge_ai_2.planner.map_sync import (
    MapSyncPlanner,
    SurveyDone,
    SwipeMap,
    TapAlly,
    TapEmpty,
    TapEnemy,
    UiAction,
    Wait,
)
from ggge_ai_2.planner.weapon_skill_survey import SurveyedList
from ggge_ai_2.uisearch.contract import Unreachable
from ggge_ai_2.uisim.contract import UiSim

log = logging.getLogger(__name__)

WAIT = Step("map_sync_wait", None, (), 0.0, ())


@dataclass(frozen=True)
class MapSyncPlan:
    TAP_DEADLINE: ClassVar[float] = TAP_DEADLINE
    SWIPE_DEADLINE: ClassVar[float] = SWIPE_DEADLINE

    planner: MapSyncPlanner
    uisim: UiSim
    screen: tuple[int, int]

    @property
    def judgment(self) -> MapJudgment | None:
        return self.planner.judgment

    @property
    def details(self) -> Mapping[MapCell, tuple[UnitDetailReading, ...]]:
        return self.planner.details

    @property
    def controlled(self) -> Mapping[MapCell, UnitDetailReading | None]:
        return self.planner.controlled

    @property
    def lists(self) -> Mapping[MapCell, SurveyedList | None]:
        return self.planner.lists

    @property
    def abilities(self) -> Mapping[MapCell, SurveyedAbilities | None]:
        return self.planner.abilities

    @property
    def mech_properties(self) -> Mapping[MapCell, tuple[MechPropertyRow, ...] | None]:
        return self.planner.mech_properties

    def finished(self) -> bool:
        return self.planner.finished()

    def still_valid(self, belief: Belief) -> bool:
        return not self.planner.finished()

    @traced
    def next(self, belief: Belief) -> Step:
        match self.planner.decide(belief):
            case Wait() | SurveyDone():
                return WAIT
            case UiAction(operation, point, reverse):
                return operation_step(operation, belief, self.uisim, self.screen, point, reverse)
            case Unreachable(goal):
                raise UnreachableGoal(belief, goal)
            case TapEnemy(cell):
                return self._tap("map_sync_tap_enemy", cell, belief, belief)
            case TapAlly(cell):
                return self._tap("map_sync_tap_ally", cell, belief, menu_of(belief))
            case TapEmpty(cell):
                return self._tap("map_sync_tap_empty", cell, belief, belief)
            case SwipeMap() as swipe:
                return swipe_step("map_sync_swipe", swipe, belief, self.uisim, self.screen)

    def _tap(self, name: str, cell: ViewCell, belief: Belief, expected: Belief) -> Step:
        return map_tap(name, cell, belief, expected, self.uisim, self.screen, self.TAP_DEADLINE)
