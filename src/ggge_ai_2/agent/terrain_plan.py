from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ggge_ai_2.agent.contract import Step, UnreachableGoal
from ggge_ai_2.agent.map_steps import TAP_DEADLINE, map_tap, menu_of, swipe_step
from ggge_ai_2.agent.stage_survey import UnitAbilities, UnitLists
from ggge_ai_2.agent.ui_steps import operation_step
from ggge_ai_2.belief.contract import Belief, UnitDetailReading
from ggge_ai_2.mapgeom.contract import MapCell
from ggge_ai_2.planner.map_moves import SwipeMap, TapAlly, TapEmpty, TapEnemy, UiAction, Wait
from ggge_ai_2.planner.terrain_survey import TerrainDone, TerrainSurvey
from ggge_ai_2.uisearch.contract import Unreachable
from ggge_ai_2.uisim.contract import UiSim

WAIT = Step("terrain_wait", None, (), 0.0, ())


# What the survey read before the terrain phase. The store takes it together with the terrain.
@dataclass(frozen=True)
class SurveyedUnits:
    details: Mapping[MapCell, Sequence[UnitDetailReading]]
    lists: Mapping[MapCell, UnitLists | None]
    abilities: Mapping[MapCell, UnitAbilities]


@dataclass(frozen=True)
class TerrainPlan:
    planner: TerrainSurvey
    units: SurveyedUnits
    uisim: UiSim
    screen: tuple[int, int]

    def finished(self) -> bool:
        return self.planner.finished()

    def still_valid(self, belief: Belief) -> bool:
        return not self.planner.finished()

    def next(self, belief: Belief) -> Step:
        match self.planner.decide(belief):
            case Wait() | TerrainDone():
                return WAIT
            case UiAction(operation, point, reverse):
                return operation_step(operation, belief, self.uisim, self.screen, point, reverse)
            case Unreachable(goal):
                raise UnreachableGoal(belief, goal)
            case TapAlly(cell):
                return self._tap("terrain_tap_ally", cell, belief, menu_of(belief))
            case TapEnemy(cell):
                return self._tap("terrain_tap_unit", cell, belief, belief)
            case TapEmpty(cell):
                return self._tap("terrain_tap_empty", cell, belief, belief)
            case SwipeMap() as swipe:
                return swipe_step("terrain_swipe", swipe, belief, self.uisim, self.screen)

    def _tap(self, name: str, cell: MapCell, belief: Belief, expected: Belief) -> Step:
        return map_tap(name, cell, belief, expected, self.uisim, self.screen, TAP_DEADLINE)
